"""设备管理与后台任务线程：连接监视、安装/日志下载、后台执行器。"""
import os
import shlex
import shutil
import subprocess
import tempfile
import time
from datetime import datetime

from PySide6.QtCore import QObject, QThread, Signal

from winutil import ADB, CREATE_NO_WINDOW, _desktop_dir, adb_cmd


class _MainThreadCaller(QObject):
    """把后台线程中的回调安全地投递回主线程执行。"""
    call = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.call.connect(self._run)

    def _run(self, fn):
        try:
            fn()
        except Exception:
            pass


class DeviceMonitor(QThread):
    """低频检测设备连接状态，连接时自动拉起/恢复 scrcpy 预览"""
    status = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = True
        self._connected = False
        # 在此时刻之前忽略“断开”（用于 adb root 重启 adbd 的空窗期，避免误停预览）
        self.ignore_disconnect_until = 0.0

    def stop(self):
        self._running = False

    def run(self):
        while self._running:
            state = adb_cmd("get-state", timeout=8).strip()
            connected = (state == "device")
            if connected != self._connected:
                if (not connected) and time.time() < getattr(self, "ignore_disconnect_until", 0.0):
                    pass
                else:
                    self._connected = connected
                    self.status.emit(connected)
            time.sleep(2)


class DeviceManager:
    """设备操作：安装/下载日志/上传/下载"""
    @staticmethod
    def connected():
        return adb_cmd("get-state", timeout=8).strip() == "device"

    @classmethod
    def upload(cls, local_path, dev_dir):
        dev_dir = (dev_dir or "/sdcard/Download/").rstrip("/") + "/"
        dev_file = dev_dir + os.path.basename(local_path)
        r = subprocess.run([ADB, "push", local_path, dev_file],
                           capture_output=True, timeout=120,
                           creationflags=CREATE_NO_WINDOW)
        return r.returncode == 0

    @classmethod
    def download(cls, dev_path, local_dir):
        os.makedirs(local_dir, exist_ok=True)
        r = subprocess.run([ADB, "pull", dev_path, local_dir],
                           capture_output=True, timeout=120,
                           creationflags=CREATE_NO_WINDOW)
        return r.returncode == 0

    @classmethod
    def install(cls, apk_path):
        """一键安装：adb install -r <apk路径>。成功返回成功说明；失败抛异常以带出原因"""
        if not apk_path or not os.path.exists(apk_path):
            raise RuntimeError("所选 APK 文件不存在")
        if not apk_path.lower().endswith(".apk"):
            raise RuntimeError("请选择 .apk 安装包文件")
        r = subprocess.run([ADB, "install", "-r", apk_path],
                           capture_output=True, timeout=300,
                           creationflags=CREATE_NO_WINDOW)
        out = (r.stdout + r.stderr).decode("utf-8", errors="replace")
        if r.returncode == 0 and ("Success" in out or "success" in out):
            return "安装成功"
        reason = out.strip().splitlines()[-1] if out.strip() else "安装失败"
        raise RuntimeError("安装失败：%s" % reason)

    @staticmethod
    def _try_adb_root():
        """尝试 adb root（userdebug/eng 版本可用），成功后等待设备重新就绪"""
        try:
            r = subprocess.run([ADB, "root"], capture_output=True, timeout=20,
                               creationflags=CREATE_NO_WINDOW)
            out = (r.stdout + r.stderr).decode("utf-8", errors="replace").lower()
            if ("already running as root" in out) or ("restarting adbd as root" in out):
                subprocess.run([ADB, "wait-for-device"], capture_output=True, timeout=30,
                               creationflags=CREATE_NO_WINDOW)
                time.sleep(1.5)
                return True
            return False
        except Exception:
            return False

    @classmethod
    def download_today_logs(cls,
                            dev_dir="/storage/emulated/0/Android/data/com.hikvision.hikmicromultiaSonar/files/logs/",
                            local_name="微影鱼探app日志"):
        """一键下载：拉取设备当天日志到桌面指定文件夹，返回 (ok, 提示)"""
        if not dev_dir.endswith("/"):
            dev_dir += "/"
        desktop = _desktop_dir()
        local_dir = os.path.join(desktop, local_name)
        os.makedirs(local_dir, exist_ok=True)
        # 当天日期（设备日志文件名通常带日期，这里统配当天前缀）
        today = datetime.now().strftime("%Y%m%d")

        def _list_today():
            listing = adb_cmd("shell", "ls " + shlex.quote(dev_dir), timeout=15)
            res = []
            for line in listing.splitlines():
                name = line.strip()
                if name and today in name:
                    res.append(name)
            return res

        matched = _list_today()
        if not matched:
            # Android 11+ 对 /Android/data 限制访问：尝试 adb root 后重试
            if cls._try_adb_root():
                matched = _list_today()
        if not matched:
            return False, (f"设备日志目录下未找到今天的日志(日期 {today})\n"
                           f"若为 /Android/data 路径，可能需要在 userdebug 版本上 adb root")
        pulled = 0
        for name in matched:
            # 注意：adb 递归 pull 目录到含中文的 Windows 目标路径会失败/建出截断名，
            # 因此统一先拉到一个 ASCII 临时目录，再移动到中文目标目录。
            staging = tempfile.mkdtemp(prefix="devconsole_dl_")
            try:
                r = subprocess.run([ADB, "pull", dev_dir + name, staging],
                                   capture_output=True, timeout=120,
                                   creationflags=CREATE_NO_WINDOW)
                if r.returncode == 0:
                    src = os.path.join(staging, name)
                    if not os.path.exists(src):
                        cand = os.listdir(staging)
                        src = os.path.join(staging, cand[0]) if cand else ""
                    if src and os.path.exists(src):
                        dst = os.path.join(local_dir, name)
                        try:
                            if os.path.isdir(dst):
                                shutil.rmtree(dst, ignore_errors=True)
                            elif os.path.exists(dst):
                                os.remove(dst)
                        except Exception:
                            pass
                        shutil.move(src, dst)
                        pulled += 1
            except Exception:
                pass
            finally:
                shutil.rmtree(staging, ignore_errors=True)
        if pulled:
            return True, f"已下载 {pulled} 个当天日志到\n{local_dir}"
        return False, "日志下载失败"


class TaskRunner(QThread):
    """后台执行耗时的 adb 操作，避免阻塞主线程导致界面重绘异常"""
    success = Signal(object)   # (kind, result)
    failed = Signal(str, str)  # (kind, message)

    def __init__(self, kind, target, parent=None):
        super().__init__(parent)
        self._kind = kind
        self._target = target

    def run(self):
        try:
            result = self._target()
            if result is False or result is None:
                self.failed.emit(self._kind, "操作失败")
            else:
                self.success.emit((self._kind, result))
        except Exception as e:
            self.failed.emit(self._kind, str(e))
