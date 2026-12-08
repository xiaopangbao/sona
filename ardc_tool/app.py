import os
import sys
import time
import re
import shlex
import ctypes
import ctypes.wintypes
import subprocess
import ipaddress
from datetime import datetime

try:
    import serial
    HAS_SERIAL = True
except Exception:
    HAS_SERIAL = False

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def run_quiet(cmd, timeout=30, binary=False):
    """运行命令且不弹出控制台窗口；binary=True 返回原始字节，否则返回文本"""
    try:
        r = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return r.stdout if binary else r.stdout.decode("utf-8", errors="replace")
    except Exception:
        return (b"" if binary else "")

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QPixmap, QImage, QIcon, QFont, QColor, QPalette, QKeyEvent, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFileDialog, QLineEdit, QMessageBox,
    QFrame, QStatusBar, QProgressBar, QDialog, QListWidget,
    QListWidgetItem, QStackedWidget, QTextEdit, QPlainTextEdit,
    QCheckBox, QComboBox, QGridLayout, QSizePolicy,
)

_user32 = ctypes.windll.user32

GWL_STYLE = -16
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_POPUP = 0x80000000


def _make_child(hwnd):
    """把窗口样式改为 WS_CHILD 并返回新样式"""
    style = _user32.GetWindowLongW(hwnd, GWL_STYLE)
    new_style = (style & ~WS_POPUP) | WS_CHILD | WS_VISIBLE
    _user32.SetWindowLongW(hwnd, GWL_STYLE, ctypes.c_long(new_style).value)
    return new_style


def _find_adb():
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(sys._MEIPASS, "platform-tools", "adb.exe"))
        candidates.append(os.path.join(os.path.dirname(sys.executable), "platform-tools", "adb.exe"))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "platform-tools", "adb.exe"))
    candidates.append("D:\\Software\\platform-tools\\adb.exe")
    for c in candidates:
        if os.path.exists(c):
            return c
    return "adb"


def _find_scrcpy():
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(sys._MEIPASS, "scrcpy", "scrcpy.exe"))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "scrcpy", "scrcpy.exe"))
    candidates.append(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scrcpy-win64-v4.1", "scrcpy.exe"))
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


ADB = _find_adb()
SCRCPY = _find_scrcpy()
DEV_UPLOAD_DIR = "/sdcard/Download/"

# ---------- 深色主题 ----------
DARK_STYLE = """
QMainWindow, QWidget#Root { background-color: #1e1e2e; color: #cdd6f4; }
QLabel#Title { color: #94e2d5; font-size: 18px; font-weight: bold; }
QLabel#SubTitle { color: #a6adc8; font-size: 11px; }
QLabel#StatusText { color: #a6e3a1; font-size: 12px; }
QLabel#StatusText.off { color: #f38ba8; }
QLabel#PreviewBg { background-color: #11111b; border: 1px solid #313244; border-radius: 10px; }
QLabel#Preview { background-color: #11111b; }
QFrame#Card { background-color: #181825; border: 1px solid #313244; border-radius: 12px; }
QPushButton { background-color: #313244; border: 1px solid #45475a; border-radius: 8px;
              color: #cdd6f4; padding: 10px 18px; font-size: 13px; font-weight: bold; }
QPushButton:hover { background-color: #45475a; }
QPushButton:pressed { background-color: #585b70; }
QPushButton#NavBtn { background-color:#313244; border:1px solid #45475a; border-radius:8px;
                    color:#a6adc8; padding:8px 18px; font-size:13px; font-weight:bold; }
QPushButton#NavBtn:hover { background-color:#45475a; color:#cdd6f4; }
QPushButton#NavBtn[active="true"] { background-color:#89b4fa; border:1px solid #89b4fa; border-radius:8px;
                    color:#1e1e2e; padding:8px 18px; font-size:13px; font-weight:bold; }
QPushButton#BtnInstall { background-color: #a6e3a1; color: #1e1e2e; }
QPushButton#BtnInstall:hover { background-color: #c8f0c4; }
QPushButton#BtnDlLogs { background-color: #89b4fa; color: #1e1e2e; }
QPushButton#BtnDlLogs:hover { background-color: #b4d0fb; }
QPushButton#BtnUp { background-color: #f9e2af; color: #1e1e2e; }
QPushButton#BtnUp:hover { background-color: #fbeecc; }
QPushButton#BtnDown { background-color: #f38ba8; color: #1e1e2e; }
QPushButton#BtnDown:hover { background-color: #f9b7c7; }
QPushButton:disabled { background-color: #313244; color: #6c7086; border-color: #313244; }
QLineEdit { background-color: #11111b; border: 1px solid #45475a; border-radius: 6px;
            color: #ffffff; selection-background-color: #89b4fa; selection-color: #11111b;
            padding: 6px 8px; font-size: 12px; }
QLineEdit:focus { border-color: #89b4fa; background-color: #1a1a2e; }
QLabel { color: #cdd6f4; }
QLabel#DevLabel { color: #f5f5f5; font-weight: bold; }
QCheckBox { color: #ffffff; font-size: 12px; spacing: 6px; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #89b4fa; border-radius: 3px; background: #11111b; }
QCheckBox::indicator:checked { background: #89b4fa; }
QStatusBar { background-color: #181825; color: #a6adc8; }
QProgressBar { background-color: #11111b; border: none; border-radius: 6px; height: 10px; text-align: center; }
QProgressBar::chunk { background-color: #89b4fa; border-radius: 6px; }
/* ---- 弹窗（QMessageBox / QDialog）：浅色背景 + 深色文字，柔和美观 ---- */
QMessageBox { background-color: #f5f6fa; color: #2c3e50; }
QMessageBox QLabel { color: #2c3e50; font-size: 13px; }
QMessageBox QPushButton { background-color: #eef0f6; color: #2c3e50; border: 1px solid #c8cdd8;
                          border-radius: 6px; padding: 6px 16px; font-size: 13px; min-width: 60px; }
QMessageBox QPushButton:hover { background-color: #e0e4ee; }
QMessageBox QPushButton:pressed { background-color: #d0d5e2; }
QDialog { background-color: #f5f6fa; color: #2c3e50; }
QDialog QLabel { color: #2c3e50; font-size: 13px; }
QDialog QLineEdit { background-color: #ffffff; color: #1f2328; border: 1px solid #c8cdd8;
                    border-radius: 4px; padding: 5px 8px; font-size: 13px;
                    selection-background-color: #89b4fa; }
QDialog QLineEdit:focus { border-color: #5b8def; }
QDialog QPushButton { background-color: #eef0f6; color: #2c3e50; border: 1px solid #c8cdd8;
                      border-radius: 6px; padding: 6px 16px; font-size: 13px; min-width: 60px; }
QDialog QPushButton:hover { background-color: #e0e4ee; }
QDialog QPushButton:pressed { background-color: #d0d5e2; }
"""


def adb_cmd(*args, timeout=30):
    return run_quiet([ADB, *args], timeout=timeout)


def kill_scrcpy_tree():
    """杀掉所有 scrcpy.exe 及其全部子进程（含孤儿异进程），确保其不脱离软件独立运行"""
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", "scrcpy.exe", "/T"],
            capture_output=True, timeout=10,
            creationflags=CREATE_NO_WINDOW)
    except Exception:
        pass


def _assign_job_kill_on_close(proc):
    """把进程挂到『父进程退出即杀』的 Windows Job（Job Object）：
    即使程序异常崩溃/被强杀，只要宿主进程结束，Windows 也会自动终止该进程，
    杜绝 scrcpy 变成孤儿独立弹前台的窗口。返回 job 句柄或 None。"""
    try:
        import ctypes.wintypes as wt
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
        job = ctypes.windll.kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = ctypes.c_ubyte(); info._fields_ = None
        # 构造 JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [("ReadOperationCount", ctypes.c_ulonglong),
                        ("WriteOperationCount", ctypes.c_ulonglong),
                        ("OtherOperationCount", ctypes.c_ulonglong),
                        ("ReadTransferCount", ctypes.c_ulonglong),
                        ("WriteTransferCount", ctypes.c_ulonglong),
                        ("OtherTransferCount", ctypes.c_ulonglong)]
        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                        ("PerJobUserTimeLimit", ctypes.c_longlong),
                        ("LimitFlags", ctypes.c_ulong),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", ctypes.c_ulong),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", ctypes.c_ulong),
                        ("SchedulingClass", ctypes.c_ulong)]
        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                        ("IoInfo", IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]
        ext = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        ext.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        kernel32 = ctypes.windll.kernel32
        size = ctypes.sizeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION)
        kernel32.SetInformationJobObject(job, 9, ctypes.byref(ext), size)
        kernel32.AssignProcessToJobObject(job, ctypes.c_void_p(proc._handle if hasattr(proc, "_handle") else int(proc.pid)))
        return job
    except Exception:
        return None


class DeviceMonitor(QThread):
    """低频检测设备连接状态，连接时自动拉起/恢复 scrcpy 预览"""
    status = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = True
        self._connected = False

    def stop(self):
        self._running = False

    def run(self):
        while self._running:
            state = adb_cmd("get-state", timeout=8).strip()
            connected = (state == "device")
            if connected != self._connected:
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

    @classmethod
    def download_today_logs(cls):
        """一键下载：拉取设备当天日志到桌面"微影鱼探app日志"文件夹，返回 (ok, 提示)"""
        dev_dir = "/storage/emulated/0/Android/data/com.hikvision.hikmicromultiaSonar/files/logs/"
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        local_dir = os.path.join(desktop, "微影鱼探app日志")
        os.makedirs(local_dir, exist_ok=True)
        # 当天日期（设备日志文件名通常带日期，这里统配当天前缀）
        today = datetime.now().strftime("%Y%m%d")
        # 列出设备日志目录中的文件
        listing = adb_cmd("shell", "ls " + shlex.quote(dev_dir), timeout=15)
        matched = []
        for line in listing.splitlines():
            name = line.strip()
            if not name:
                continue
            # 匹配当天日志：文件名包含当天的 yyyyMMdd
            if today in name:
                matched.append(name)
        if not matched:
            return False, f"设备日志目录下未找到今天的日志(日期 {today})"
        pulled = 0
        for name in matched:
            r = subprocess.run([ADB, "pull", dev_dir + name, local_dir],
                               capture_output=True, timeout=120,
                               creationflags=CREATE_NO_WINDOW)
            if r.returncode == 0:
                pulled += 1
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


class TerminalWidget(QPlainTextEdit):
    """命令行风格串口终端：
    - 接收设备回显，动态渲染最后一行（支持退格删除、回车覆盖、ANSI 过滤）
    - 键盘输入以 raw 模式透传给串口，由设备回显驱动屏幕"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self._send_cb = None      # 回调：向串口发送 bytes
        self._echo = False        # 本地回显（无回显设备时开启）
        self._history = []        # 历史命令
        self._hist_i = -1
        # 当前"编辑末行"的起始块位置，用于退格删除时的定位
        self._row_start = -1      # 当前编辑行首个可视字符的块索引
        self._col = 0             # 当前编辑行已可视字符数
        self._ansi_buf = ""
        # 本地回显去重：记录本地回显过但设备可能马上回显的字符
        self._echo_pending = ""
        # 标记本地回车已换行，设备回显 \r\n 时不再重复换行
        self._expect_echo_newline = False
        self.setCursorWidth(0)    # 隐藏光标（回显驱动）
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.document().setMaximumBlockCount(20000)

    def set_send_cb(self, cb):
        self._send_cb = cb

    def set_echo(self, on):
        self._echo = on

    def clear_terminal(self):
        self.clear()
        self._history = []
        self._hist_i = -1
        self._row_start = -1
        self._col = 0
        self._echo_pending = ""
        self._expect_echo_newline = False

    # ---------- 显示驱动 ----------
    def feed(self, text):
        """喂入一段解码后的文本，动态渲染到屏幕"""
        i = 0
        n = len(text)
        while i < n:
            ch = text[i]
            if self._ansi_buf is not None and self._ansi_buf:
                if ch.isascii() and (ch.isalpha() or ch == "~"):
                    self._ansi_buf = ""
                i += 1
                continue
            if ch == "\x1b":
                self._ansi_buf = "\x1b"
                i += 1
                continue
            if self._ansi_buf == "\x1b":
                if ch == "[":
                    self._ansi_buf = "\x1b["
                    i += 1
                    continue
                else:
                    self._ansi_buf = ""
            if ch == "\b":
                self._backspace_visible()
                i += 1
                continue
            if ch == "\r":
                # \r\n -> 换行；孤立 \r -> 也视为换行（避免误删已显示内容）
                if self._expect_echo_newline:
                    # 本地回车已换行，跳过设备回显的这个换行，避免产生空行
                    self._expect_echo_newline = False
                else:
                    self._newline()
                self._echo_pending = ""
                if i + 1 < n and text[i + 1] == "\n":
                    i += 1
                i += 1
                continue
            if ch == "\n":
                if self._expect_echo_newline:
                    self._expect_echo_newline = False
                else:
                    self._newline()
                self._echo_pending = ""
                i += 1
                continue
            if ord(ch) < 0x20 or ord(ch) == 0x7f:
                i += 1
                continue
            # 本地回显去重：若设备回显的正是本地刚回显过的字符，则跳过，避免重复显示
            if self._echo_pending and self._echo_pending[0] == ch:
                self._echo_pending = self._echo_pending[1:]
                i += 1
                continue
            self._append_char(ch)
            i += 1

    def _append_char(self, ch):
        """在当前编辑行末追加一个可视字符"""
        tc = self.textCursor()
        tc.movePosition(QTextCursor.End)
        tc.insertText(ch)
        self.setTextCursor(tc)
        self._col += 1
        if self._row_start < 0:
            self._row_start = tc.blockNumber()

    def _backspace_visible(self):
        """从当前编辑行删除最后一个可视字符"""
        if self._col <= 0:
            return
        tc = self.textCursor()
        tc.movePosition(QTextCursor.End)
        tc.deletePreviousChar()
        self.setTextCursor(tc)
        self._col -= 1
        # 滚到底
        sb = self.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _reset_current_line(self):
        """回车覆盖：删除整行可视内容并回到行首"""
        if self._col > 0:
            tc = self.textCursor()
            tc.movePosition(QTextCursor.End)
            for _ in range(self._col):
                tc.deletePreviousChar()
            self.setTextCursor(tc)
            self._col = 0
        self._row_start = self.textCursor().blockNumber()

    def _newline(self):
        """换行：结束当前行，开始新行"""
        tc = self.textCursor()
        tc.insertText("\n")
        tc.movePosition(QTextCursor.End)
        self.setTextCursor(tc)
        self._col = 0
        self._row_start = -1
        sb = self.verticalScrollBar()
        sb.setValue(sb.maximum())

    # ---------- 键盘 raw 透传 ----------
    def keyPressEvent(self, e):
        key = e.key()
        send = self._send_cb
        # 修饰键单独按下不发送
        if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta):
            return
        # Ctrl 组合：粘贴/复制 + shell 控制字符
        if e.modifiers() & Qt.ControlModifier:
            # Ctrl+V / Ctrl+Shift+V：粘贴到串口
            if key == Qt.Key_V:
                self._paste_from_clipboard()
                return
            # Ctrl+Shift+C：复制选中内容到剪贴板（终端习惯）
            if key == Qt.Key_C and (e.modifiers() & Qt.ShiftModifier):
                self.copy()
                return
            ctrl_map = {
                Qt.Key_C: 0x03, Qt.Key_D: 0x04, Qt.Key_Z: 0x1a,
                Qt.Key_A: 0x01, Qt.Key_U: 0x15, Qt.Key_W: 0x17,
                Qt.Key_E: 0x05, Qt.Key_K: 0x0b, Qt.Key_L: 0x0c,
                Qt.Key_X: 0x18, Qt.Key_B: 0x02, Qt.Key_F: 0x06,
            }
            if key in ctrl_map:
                self._tx(send, bytes([ctrl_map[key]]))
                if key == Qt.Key_L and self._echo:
                    self.clear()
                return
            if key == Qt.Key_Slash:
                return
        if key == Qt.Key_Backspace:
            self._tx(send, b"\x08")
            return
        if key == Qt.Key_Enter or key == Qt.Key_Return:
            self._tx(send, b"\r")
            if self._echo:
                # 本地回显换行；并标记已本地换过，避免设备回显 \r\n 时再加一个空行
                self._newline()
                self._expect_echo_newline = True
            return
        if key == Qt.Key_Tab:
            self._tx(send, b"\t")
            if self._echo:
                self._append_char("\t")
            return
        if key == Qt.Key_Up:
            if self._echo:
                self._hist_nav(+1)
            else:
                self._tx(send, b"\x1b[A")
            return
        if key == Qt.Key_Down:
            if self._echo:
                self._hist_nav(-1)
            else:
                self._tx(send, b"\x1b[B")
            return
        if key == Qt.Key_Left:
            self._tx(send, b"\x1b[D")
            return
        if key == Qt.Key_Right:
            self._tx(send, b"\x1b[C")
            return
        # Shift+Insert / Ctrl+Insert：粘贴 / 复制
        if key == Qt.Key_Insert and e.modifiers() & Qt.ShiftModifier:
            self._paste_from_clipboard()
            return
        if key == Qt.Key_Insert and e.modifiers() & Qt.ControlModifier:
            self.copy()
            return
        text = e.text()
        if text and ord(text[0]) >= 0x20 and ord(text[0]) != 0x7f:
            self._tx(send, text.encode("utf-8", errors="replace"))
            if self._echo:
                self._append_char(text[0])
                # 记录本地回显的字符，供设备回显去重
                self._echo_pending += text[0]
            return
        # 其他键忽略

    def _tx(self, send, data):
        if send:
            send(data)

    def contextMenuEvent(self, event):
        """右键菜单：提供 复制 / 粘贴 到串口"""
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        act_copy = menu.addAction("复制")
        act_copy.setEnabled(bool(self.textCursor().selectedText()))
        act_paste = menu.addAction("粘贴到串口")
        act_sel = menu.addAction("全选")
        chosen = menu.exec(event.globalPos())
        if chosen == act_copy:
            self.copy()
        elif chosen == act_paste:
            self._paste_from_clipboard()
        elif chosen == act_sel:
            self.selectAll()

    def _paste_from_clipboard(self):
        """从剪贴板读取文本并发送到串口（支持多行，逐行带回车）"""
        send = self._send_cb
        try:
            text = QApplication.clipboard().text()
        except Exception:
            return
        if not text:
            return
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if "\n" in text:
            # 多行：逐行发送，每行带回车
            for line in text.split("\n"):
                if line:
                    self._tx(send, line.encode("utf-8", errors="replace") + b"\r")
                else:
                    self._tx(send, b"\r")
                if self._echo:
                    self._row_for_echo(line)
        else:
            # 单行：直接发送（不带回车，便于继续编辑）
            self._tx(send, text.encode("utf-8", errors="replace"))
            if self._echo:
                for ch in text:
                    self._append_char(ch)

    def _row_for_echo(self, line):
        """本地回显模式下，把粘贴的一行动态显示"""
        for ch in line:
            self._append_char(ch)
        self._newline()

    def _hist_nav(self, step):
        """本地历史命令导航（仅本地回显模式下有意义）"""
        if not self._history or not self._echo:
            return
        self._hist_i += step
        if self._hist_i >= len(self._history):
            self._hist_i = len(self._history) - 1
        if self._hist_i < -1:
            self._hist_i = -1
        cur = self._history[self._hist_i] if self._hist_i >= 0 else ""
        # 覆盖当前命令行
        self._reset_current_line()
        for c in cur:
            self._append_char(c)
            self._tx(self._send_cb, c.encode("utf-8", errors="replace"))

    def record_command(self, text):
        """记录一条已发送命令（用于历史）"""
        if text and (not self._history or self._history[-1] != text):
            self._history.append(text)


class SerialReader(QThread):
    """后台读取串口数据，通过信号回传主线程"""
    data = Signal(bytes)          # 收到的一批原始字节
    opened = Signal(bool, str)    # (成功与否, 说明)

    def __init__(self, port, baud, parent=None):
        super().__init__(parent)
        self._port = port
        self._baud = baud
        self._ser = None
        self._running = False

    def open_port(self):
        try:
            self._ser = serial.Serial(
                self._port, self._baud, parity=serial.PARITY_NONE,
                bytesize=serial.EIGHTBITS, stopbits=serial.STOPBITS_ONE,
                timeout=0.1)
            self._running = True
            self.opened.emit(True, "已连接")
            self.start()
            return True
        except Exception as e:
            self.opened.emit(False, str(e))
            return False

    def write(self, data):
        if self._ser and self._ser.is_open:
            try:
                self._ser.write(data)
            except Exception:
                pass

    def close_port(self):
        self._running = False
        try:
            self._ser.close()
        except Exception:
            pass

    def run(self):
        # 读最多 4096 字节；串口已设 timeout=0.1，空闲时 read 阻塞到超时即返回,
        # 数据到达时立即返回，无需 in_waiting 忙轮询，显著降低空闲 CPU。
        while self._running and self._ser and self._ser.is_open:
            try:
                read = self._ser.read(4096)
                if read:
                    self.data.emit(read)
            except Exception:
                time.sleep(0.05)


class UbootSender(QThread):
    """进入 uboot 模式：先发 reboot，再持续发 Ctrl+U(0x15) 直到检测到目标关键字"""
    finished_msg = Signal(str)   # 结束提示信息

    CTRL_U = b"\x15"
    TARGET = b"HKVS"

    def __init__(self, write_fn, check_buf_fn, parent=None):
        super().__init__(parent)
        self._write = write_fn
        self._check_buf = check_buf_fn
        self._running = True

    def stop(self):
        self._running = False

    def run(self):
        # 1. 先发送 reboot
        self._write(b"reboot\r\n")
        time.sleep(0.2)
        # 2. 持续发 Ctrl+U，直到检测到 TARGET 或超时(90s)
        deadline = time.time() + 90
        count = 0
        time.sleep(1.0)  # 给设备开始重启的缓冲
        while self._running and time.time() < deadline:
            self._write(self.CTRL_U)
            count += 1
            if self._check_buf():
                self.finished_msg.emit("检测到 %s，已进入 uboot 模式" % self.TARGET.decode("latin1"))
                return
            time.sleep(0.05)
        if self._running:
            self.finished_msg.emit("90 秒内未检测到 %s，已停止发送 Ctrl+U" % self.TARGET.decode("latin1"))
        else:
            self.finished_msg.emit("已手动停止进入 uboot 模式")


class ScrcpyEmbed:
    """启动 scrcpy 并将它的窗口嵌入到指定的 Qt 控件内，实现 30fps 实时预览"""
    WINDOW_TITLE = "AIOT_EMBED_VIEW"

    def __init__(self):
        self.proc = None
        self.hwnd = None
        self.found = False
        self._lookup_i = 0
        self._last_w = 0
        self._last_h = 0
        self._job = None
        # 残留 scrcpy 清理已由 main() 在最前端统一处理，此处不再重复 taskkill

    def start(self):
        if not SCRCPY:
            return False, "未找到 scrcpy.exe"
        if self.proc and self.proc.poll() is None:
            return True, "already running"
        try:
            env = dict(os.environ)
            env["SDL_RENDER_SCALE_QUALITY"] = "best"   # 高质量显示缩放插值
            self.proc = subprocess.Popen(
                [SCRCPY, "--no-audio", "--window-borderless",
                 "--window-title", self.WINDOW_TITLE,
                 "--video-bit-rate", "50M",
                 "--video-encoder", "c2.rk.avc.encoder"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=env,
                creationflags=CREATE_NO_WINDOW)
            # 关键：把 scrcpy 挂进『宿主退出即杀』的 Job，
            # 即使本程序崩溃/被强杀，scrcpy 也不会成为孤儿独立弹前台
            self._job = _assign_job_kill_on_close(self.proc)
        except Exception as e:
            return False, str(e)
        self.found = False
        return True, "started"

    def find_window(self):
        """查找 scrcpy 窗口句柄（标题匹配）"""
        hwnd = _user32.FindWindowW(None, self.WINDOW_TITLE)
        if hwnd:
            self.hwnd = hwnd
            self.found = True
        else:
            self._lookup_i += 1
        return hwnd

    def embed_into(self, parent_widget):
        """把 scrcpy 窗口 SetParent 进 parent, 并铺满其客户区"""
        if not self.hwnd:
            return
        parent_hwnd = int(parent_widget.winId())
        _make_child(self.hwnd)
        _user32.SetParent(ctypes.c_void_p(self.hwnd), ctypes.c_void_p(parent_hwnd))
        self.resize_to(parent_widget)
        _user32.ShowWindow(ctypes.c_void_p(self.hwnd), 5)  # SW_SHOW

    def resize_to(self, parent_widget):
        """把 scrcpy 窗口铺满预览容器客户区（最大化预览，尽量不留黑边）"""
        if not self.hwnd:
            return None
        parent_hwnd = int(parent_widget.winId())
        r = ctypes.wintypes.RECT()
        _user32.GetClientRect(ctypes.c_void_p(parent_hwnd), ctypes.byref(r))
        cw = r.right - r.left
        ch = r.bottom - r.top
        if cw <= 0 or ch <= 0:
            return (cw, ch)
        # 铺满容器
        x = 0
        y = 0
        w = cw
        h = ch
        if (w, h) != (self._last_w, self._last_h):
            _user32.MoveWindow(ctypes.c_void_p(self.hwnd), x, y, w, h, True)
            self._last_w = w
            self._last_h = h
        return (w, h)

    def is_alive(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        # 强制终止 scrcpy 及其全部子进程，并等待退出，
        # 否则 scrcpy 会占用 PyInstaller 临时解压目录导致删除失败，
        # 或成为孤儿进程脱离软件独立运行
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=3)
            except Exception:
                pass
        # 兜底：杀掉所有残留 scrcpy 及其子进程（含孤儿）
        kill_scrcpy_tree()
        # 关闭 Job 句柄（连同其上的 KILL_ON_CLOSE 保护一并释放）
        if self._job:
            try:
                ctypes.windll.kernel32.CloseHandle(self._job)
            except Exception:
                pass
            self._job = None
        # 再等文件句柄释放
        time.sleep(1.0)
        self.proc = None
        self.hwnd = None
        self.found = False


class DevicePathDialog(QDialog):
    """浏览设备文件系统，选择目录或文件路径"""
    def __init__(self, mode="dir", start="/sdcard", parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择设备路径")
        self.resize(520, 380)
        self._mode = mode      # "dir" 仅目录；"file" 目录+文件
        self._cwd = self._normalize(start)
        self._build_ui()
        self._refresh()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setSpacing(8)

        # 当前路径
        head = QHBoxLayout()
        nl = QLabel("当前路径:")
        self.cur_label = QLabel("")
        self.cur_label.setStyleSheet("color:#a6adc8;")
        head.addWidget(nl)
        head.addWidget(self.cur_label, stretch=1)
        root.addLayout(head)

        # 目录/文件列表
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self._on_open)
        root.addWidget(self.list, stretch=1)

        # 底部按钮
        btns = QHBoxLayout()
        self.btn_ok = QPushButton("选择此路径")
        self.btn_ok.setEnabled(False)
        self.btn_up = QPushButton("上一级")
        self.btn_cancel = QPushButton("取消")
        btns.addWidget(self.btn_up)
        btns.addStretch()
        btns.addWidget(self.btn_ok)
        btns.addWidget(self.btn_cancel)
        root.addLayout(btns)

        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_up.clicked.connect(self._go_up)
        self.list.currentRowChanged.connect(self._on_select)

    @staticmethod
    def _normalize(p):
        p = (p or "").strip()
        if not p:
            return "/sdcard"
        return p.rstrip("/") or "/"

    def _read_dir(self, path):
        """返回 (目录列表, 文件列表)"""
        # 目录路径加尾斜杠以正确列出（兼容 /sdcard 这类软链接目录）
        ls_path = path
        if path != "/":
            ls_path = path + "/"
        out = adb_cmd("shell", "ls -l " + shlex.quote(ls_path), timeout=10)
        dirs, files = [], []
        for line in out.splitlines():
            raw = line
            if " -> " in raw:
                raw = raw.split(" -> ", 1)[0]  # 去掉软链接目标
            parts = raw.split()
            if len(parts) < 8 or not parts[0].startswith(("d", "l", "-")):
                continue
            perms = parts[0]
            name = parts[-1].strip()
            if name in (".", "..") or "/" in name:
                continue
            if perms.startswith(("d", "l")):
                dirs.append(name)
            else:
                files.append(name)
        return dirs, files

    def _refresh(self):
        self.cur_label.setText(self._cwd)
        self.list.clear()
        dirs, files = self._read_dir(self._cwd)
        for name in sorted(dirs):
            item = QListWidgetItem("📁  " + name)
            item.setData(0x0100, name)
            item.setData(0x0101, True)
            self.list.addItem(item)
        for name in sorted(files):
            item = QListWidgetItem("📄  " + name)
            item.setData(0x0100, name)
            item.setData(0x0101, False)
            if self._mode == "dir":
                item.setFlags(item.flags() & ~Qt.ItemIsSelectable)
            self.list.addItem(item)
        self.btn_ok.setEnabled(False)
        self.btn_up.setEnabled(self._cwd != "/")

    def _on_select(self, row):
        item = self.list.item(row)
        if item is None:
            self.btn_ok.setEnabled(False)
            return
        is_dir = item.data(0x0101)
        # dir 模式只允许选择目录；file 模式目录和文件都允许
        self.btn_ok.setEnabled(True if self._mode == "file" or is_dir else False)

    def _on_open(self, item):
        name = item.data(0x0100)
        is_dir = item.data(0x0101)
        if is_dir:
            self._cwd = self._normalize(self._cwd) + "/" + name
            self._refresh()
        else:
            self.accept()

    def _go_up(self):
        if self._cwd == "/":
            return
        self._cwd = os.path.dirname(self._cwd) or "/"
        self._refresh()

    def current_path(self):
        item = self.list.currentItem()
        if item is not None and not item.data(0x0101):
            return self._normalize(self._cwd) + "/" + item.data(0x0100)
        return self._normalize(self._cwd)


class InstallPathDialog(QDialog):
    """选择/拖曳 APK 安装包路径的对话框"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择 APK 安装包")
        self.resize(520, 200)
        self.setAcceptDrops(True)
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setSpacing(10)

        tip = QLabel("可选择/拖曳一个 .apk 安装包到下方输入框")
        tip.setStyleSheet("color:#a6adc8;")
        root.addWidget(tip)

        row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("点击右侧浏览选择，或将 APK 文件拖曳到这里…")
        self.path_edit.setAcceptDrops(True)
        # 深色背景输入框（黑色），文字白色，更适合深色界面
        self.path_edit.setStyleSheet(
            "QLineEdit { background-color:#1e1e2e; color:#e6edf3;"
            " border:1px solid #45475a; border-radius:6px; padding:8px 12px;"
            " font-size:13px; selection-background-color:#89b4fa; selection-color:#1e1e2e; }"
            "QLineEdit:focus { border-color:#89b4fa; }")
        row.addWidget(self.path_edit, stretch=1)
        self.btn_browse = QPushButton("浏览…")
        self.btn_browse.setStyleSheet(
            "QPushButton { background-color:#313244; color:#cdd6f4; border:1px solid #45475a;"
            " border-radius:6px; padding:8px 18px; font-size:13px; }"
            "QPushButton:hover { background-color:#45475a; }"
            "QPushButton:pressed { background-color:#585b70; }")
        row.addWidget(self.btn_browse)
        root.addLayout(row)

        hint = QLabel("支持：浏览选择 / 拖曳文件到上框")
        hint.setStyleSheet("color:#6c7086; font-size:11px;")
        root.addWidget(hint)

        btns = QHBoxLayout()
        btns.addStretch()
        self.btn_ok = QPushButton("确定安装")
        self.btn_cancel = QPushButton("取消")
        btns.addWidget(self.btn_ok)
        btns.addWidget(self.btn_cancel)
        root.addLayout(btns)

        self.btn_browse.clicked.connect(self._browse)
        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 APK 安装包", "",
            "APK 安装包 (*.apk);;所有文件 (*.*)")
        if path:
            self.path_edit.setText(path)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if not urls:
            return
        path = urls[0].toLocalFile()
        if path:
            self.path_edit.setText(path)

    def apk_path(self):
        return self.path_edit.text().strip()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("设备控制台")
        self.resize(1280, 800)
        self._closing = False
        self._embedded_once = False
        self._resize_timer = None
        self._resize_tick = 0
        self._build_ui()
        self._scrcpy = ScrcpyEmbed()
        self._monitor = DeviceMonitor(self)
        self._monitor.status.connect(self._on_status)
        self._monitor.start()
        self._status = self.statusBar()
        self._status.showMessage("正在检测设备...")
        self._connected = False
        self._busy_state = False
        self._busy_on = None
        self._worker = None
        self._serial = None
        self._uboot_buf = b""
        self._uboot_sender = None
        # debug 模式回显捕获状态
        self._debug_capture = False
        self._debug_buf = ""
        self._debug_timer = None
        # 欧盟法案交互式认证状态
        self._eu_step = 0
        self._eu_buf = ""
        self._eu_timer = None
        self._eu_delay_timer = None
        self._eu_cancel_timer = None
        # 配置网路的记忆值（serverip / ipaddr / gatewayip）
        self._net_config = {
            "serverip": "10.18.139.42",
            "ipaddr": "10.18.139.230",
            "gatewayip": "10.18.139.254",
        }
        # 定时检查 scrcpy 窗口并同步尺寸
        self._embed_timer = QTimer(self)
        self._embed_timer.timeout.connect(self._tick_embed)
        self._embed_timer.start(500)

        # 默认进入"设备-日志打印"页，串口自动打开
        QTimer.singleShot(300, self._auto_open_log)

    def _auto_open_log(self):
        self._switch_page(1)
        if not getattr(self, "_serial", None):
            self._serial_open()

    # ---------- UI ----------
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(14, 10, 14, 12)
        outer.setSpacing(10)

        # 顶部导航栏（标题 + 两个切换按钮）
        nav = QHBoxLayout()
        title = QLabel("设备控制台")
        title.setObjectName("Title")
        nav.addWidget(title)
        nav.addStretch()
        self.nav_btn_preview = QPushButton("设备-预览界面")
        self.nav_btn_preview.setObjectName("NavBtn")
        self.nav_btn_preview.setProperty("active", "true")
        self.nav_btn_log = QPushButton("设备-日志打印")
        self.nav_btn_log.setObjectName("NavBtn")
        self.nav_btn_log.setProperty("active", "false")
        nav.addWidget(self.nav_btn_preview)
        nav.addWidget(self.nav_btn_log)
        outer.addLayout(nav)

        # 状态行
        status_row = QHBoxLayout()
        self.status_label = QLabel("● 未连接")
        self.status_label.setObjectName("StatusText")
        self.status_label.setProperty("class", "off")
        status_row.addStretch()
        status_row.addWidget(self.status_label)
        outer.addLayout(status_row)

        # 页面堆栈
        self.stack = QStackedWidget()
        self.page_preview = self._build_preview_page()
        self.page_log = self._build_log_page()
        self.stack.addWidget(self.page_preview)
        self.stack.addWidget(self.page_log)
        outer.addWidget(self.stack, stretch=1)

        self.nav_btn_preview.clicked.connect(lambda: self._switch_page(0))
        self.nav_btn_log.clicked.connect(lambda: self._switch_page(1))

    def _build_preview_page(self):
        """预览页：预览尽量占满可用区域，辅助行紧凑置底"""
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(6)

        # 预览卡片（自适应：占满可用高度，预览尽量大）
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(6, 6, 6, 6)
        self.preview_container = QWidget()
        self.preview_container.setObjectName("PreviewBg")
        self.preview_container.setMinimumHeight(300)
        self.preview_placeholder = QLabel("正在启动 30fps 实时预览...\n(未连接或正在初始化)")
        self.preview_placeholder.setAlignment(Qt.AlignCenter)
        ph_layout = QVBoxLayout(self.preview_container)
        ph_layout.setContentsMargins(0, 0, 0, 0)
        ph_layout.addWidget(self.preview_placeholder)
        card_layout.addWidget(self.preview_container)
        lay.addWidget(card, stretch=10)

        # 上传目标设备路径行（紧凑）
        row_up = QHBoxLayout()
        row_up.setSpacing(6)
        lbl_up = QLabel("上传路径:")
        lbl_up.setObjectName("DevLabel")
        row_up.addWidget(lbl_up)
        self.up_path = QLineEdit("/sdcard/Download/")
        row_up.addWidget(self.up_path, stretch=1)
        self.btn_browse_up = QPushButton("浏览")
        self.btn_browse_up.setMaximumWidth(64)
        self.btn_browse_up.setMinimumHeight(28)
        row_up.addWidget(self.btn_browse_up)
        lay.addLayout(row_up)

        # 下载源设备路径行（紧凑）
        row_dl = QHBoxLayout()
        row_dl.setSpacing(6)
        lbl_dl = QLabel("下载路径:")
        lbl_dl.setObjectName("DevLabel")
        row_dl.addWidget(lbl_dl)
        self.dl_path = QLineEdit("/storage/emulated/0/Smlog/")
        row_dl.addWidget(self.dl_path, stretch=1)
        self.btn_browse_dl = QPushButton("浏览")
        self.btn_browse_dl.setMaximumWidth(64)
        self.btn_browse_dl.setMinimumHeight(28)
        row_dl.addWidget(self.btn_browse_dl)
        lay.addLayout(row_dl)

        # 按钮行（紧凑）
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_install = QPushButton("📲 一键安装")
        self.btn_install.setObjectName("BtnInstall")
        self.btn_dl_logs = QPushButton("📥 一键下载")
        self.btn_dl_logs.setObjectName("BtnDlLogs")
        self.btn_up = QPushButton("⬆ 上传文件")
        self.btn_up.setObjectName("BtnUp")
        self.btn_down = QPushButton("⬇ 下载文件")
        self.btn_down.setObjectName("BtnDown")
        for b in (self.btn_install, self.btn_dl_logs, self.btn_up, self.btn_down):
            b.setMinimumHeight(38)
            b.setEnabled(False)
            btn_row.addWidget(b)
        lay.addLayout(btn_row)

        # 进度条（固定高度，常驻布局，显示/隐藏不影响按钮栏布局）
        self.progress = QProgressBar()
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        lay.addWidget(self.progress)

        self.btn_install.clicked.connect(self.on_install)
        self.btn_dl_logs.clicked.connect(self.on_download_logs)
        self.btn_up.clicked.connect(self.on_upload)
        self.btn_down.clicked.connect(self.on_download)
        self.btn_browse_up.clicked.connect(self._browse_up)
        self.btn_browse_dl.clicked.connect(self._browse_dl)

        return page

    def _build_log_page(self):
        """设备-日志打印页：MobaXterm 风格串口命令行终端"""
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(6)

        # ---- 顶栏：仿 MobaXterm 会话工具栏 ----
        top = QFrame()
        top.setStyleSheet("QFrame { background-color:#2b2b2b; border:1px solid #3c3c3c; border-radius:6px; }")
        top_lay = QHBoxLayout(top)
        top_lay.setContentsMargins(10, 6, 10, 6)
        top_lay.setSpacing(8)

        title = QLabel("🔌 Serial")
        title.setStyleSheet("color:#e8e8e8; font-weight:bold; font-size:13px;")
        top_lay.addWidget(title)

        top_lay.addWidget(QLabel("端口:"))
        self.comb_port = QComboBox()
        self._load_serial_ports()
        self.comb_port.setMinimumWidth(100)
        self.comb_port.setStyleSheet(
            "QComboBox{background:#3c3c3c;color:#e8e8e8;border:1px solid #555;"
            "border-radius:4px;padding:4px 8px;} QComboBox QAbstractItemView{background:#2b2b2b;color:#e8e8e8;}")
        top_lay.addWidget(self.comb_port)

        top_lay.addWidget(QLabel("波特率:"))
        self.comb_baud = QComboBox()
        self.comb_baud.addItems(["9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600"])
        self.comb_baud.setCurrentText("115200")
        self.comb_baud.setMinimumWidth(92)
        self.comb_baud.setStyleSheet(self.comb_port.styleSheet())
        top_lay.addWidget(self.comb_baud)

        top_lay.addWidget(QLabel("编码:"))
        self.comb_encoding = QComboBox()
        self.comb_encoding.addItems(["GBK", "UTF-8", "ASCII", "HEX"])
        self.comb_encoding.setCurrentText("GBK")
        self.comb_encoding.setMinimumWidth(76)
        self.comb_encoding.setStyleSheet(self.comb_port.styleSheet())
        top_lay.addWidget(self.comb_encoding)

        self.btn_serial_open = QPushButton("打开串口")
        self.btn_serial_open.setObjectName("BtnUp")
        self.btn_serial_open.setMinimumHeight(30)
        top_lay.addWidget(self.btn_serial_open)
        self.btn_serial_close = QPushButton("关闭")
        self.btn_serial_close.setObjectName("BtnShot")
        self.btn_serial_close.setMinimumHeight(30)
        self.btn_serial_close.setEnabled(False)
        top_lay.addWidget(self.btn_serial_close)

        top_lay.addStretch()
        self.lbl_serial_status = QLabel("已断开")
        self.lbl_serial_status.setStyleSheet("color:#f38ba8; font-weight:bold;")
        top_lay.addWidget(self.lbl_serial_status)
        lay.addWidget(top)

        # ---- 终端外壳（仿 MobaXterm 终端视图）----
        term_shell = QFrame()
        term_shell.setStyleSheet(
            "QFrame { background-color:#0a0a0a; border:1px solid #2a2a2a;"
            " border-radius:4px; }")
        term_lay = QVBoxLayout(term_shell)
        term_lay.setContentsMargins(0, 0, 0, 0)
        self.log_view = TerminalWidget()
        self.log_view.setStyleSheet(
            "QPlainTextEdit { background-color:#0a0a0a; color:#e6edf3;"
            " font-family:'Consolas','Lucida Console','Courier New'; font-size:13px;"
            " border:none; selection-background-color:#3a3a3a; }")
        self.log_view.set_send_cb(self._serial_raw_write)
        term_lay.addWidget(self.log_view)
        lay.addWidget(term_shell, stretch=1)

        # ---- 底部工具条：本地回显 + 快捷命令（多行网格，避免拥挤）----
        bottom = QFrame()
        bottom.setStyleSheet("QFrame { background-color:#232323; border:1px solid #3c3c3c; border-radius:8px; }")
        b_lay = QVBoxLayout(bottom)
        b_lay.setContentsMargins(8, 6, 8, 6)
        b_lay.setSpacing(6)

        # 本地回显开关（开启后输入即时可见；设备本身上报时若重复可关闭）
        echo_row = QHBoxLayout()
        self.chk_echo = QCheckBox("本地回显")
        self.chk_echo.setChecked(True)
        echo_row.addWidget(self.chk_echo)
        echo_row.addStretch()
        self.lbl_echo_hint = QLabel("开启可即时看到输入，设备回显重复时可关闭")
        self.lbl_echo_hint.setStyleSheet("color:#a6adc8; font-size:11px;")
        echo_row.addWidget(self.lbl_echo_hint)
        b_lay.addLayout(echo_row)

        # 命令按钮网格
        grid = QGridLayout()
        grid.setSpacing(6)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 1)
        grid.setColumnStretch(4, 1)

        self.btn_eu = self._mk_btn("欧盟法案", "BtnUp")
        self.btn_debug = self._mk_btn("进入 debug 模式", "BtnInstall")
        self.btn_uboot = self._mk_btn("进入 uboot 模式", "BtnRec")
        self.btn_uboot_stop = self._mk_btn("停止", "BtnShot")
        self.btn_uboot_stop.setEnabled(False)
        self.btn_network = self._mk_btn("配置网路", "BtnUp")
        self.btn_clear_term = self._mk_btn("清屏", "BtnDown")
        self.btn_prthd = self._mk_btn("prtHardInfo", "BtnUp")
        self.btn_upd = self._mk_btn("update", "BtnInstall")
        self.btn_upf = self._mk_btn("upf", "BtnRec")
        self.btn_updb = self._mk_btn("updateb", "BtnUp")

        btns = [
            self.btn_eu, self.btn_debug, self.btn_uboot, self.btn_uboot_stop,
            self.btn_network, self.btn_clear_term, self.btn_prthd,
            self.btn_upd, self.btn_upf, self.btn_updb,
        ]
        for i, btn in enumerate(btns):
            btn.setMinimumHeight(32)
            # 按钮宽度自适应文字，不因网格挤压而截断（文字完整显示）
            btn.setMinimumWidth(btn.sizeHint().width() + 16)
            btn.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            grid.addWidget(btn, i // 5, i % 5)
        b_lay.addLayout(grid)
        lay.addWidget(bottom)

        # 终端本地回显联动
        self.log_view.set_echo(self.chk_echo.isChecked())
        self.chk_echo.toggled.connect(self.log_view.set_echo)

        # 控制
        self.btn_serial_open.clicked.connect(self._serial_open)
        self.btn_serial_close.clicked.connect(self._serial_close)
        self.btn_eu.clicked.connect(self._eu_act)
        self.btn_debug.clicked.connect(self._enter_debug)
        self.btn_uboot.clicked.connect(self._start_uboot)
        self.btn_uboot_stop.clicked.connect(self._stop_uboot)
        self.btn_prthd.clicked.connect(self._send_prthd)
        self.btn_upd.clicked.connect(self._send_upd)
        self.btn_upf.clicked.connect(self._send_upf)
        self.btn_updb.clicked.connect(self._send_updb)
        self.btn_network.clicked.connect(self._config_network)
        self.btn_clear_term.clicked.connect(self.log_view.clear_terminal)

        return page

    @staticmethod
    def _mk_btn(text, objname):
        """创建快捷命令按钮（外观统一）"""
        btn = QPushButton(text)
        btn.setObjectName(objname)
        return btn

    def _load_serial_ports(self):
        self.comb_port.clear()
        if HAS_SERIAL:
            try:
                import serial.tools.list_ports
                ports = serial.tools.list_ports.comports()
                for p in ports:
                    self.comb_port.addItem(p.device)
            except Exception:
                pass
        # 兜底：至少保留常见 COM1
        if self.comb_port.count() == 0:
            self.comb_port.addItem("COM1")

    def _switch_page(self, idx):
        self.stack.setCurrentIndex(idx)
        if idx == 0:
            self.nav_btn_preview.setProperty("active", "true")
            self.nav_btn_log.setProperty("active", "false")
            self.status_label.show()
            # 切回预览时，恢复 scrcpy 尺寸同步
            if self._connected and self._scrcpy.hwnd:
                self._scrcpy.resize_to(self.preview_container)
        else:
            self.nav_btn_preview.setProperty("active", "false")
            self.nav_btn_log.setProperty("active", "true")
            self.status_label.hide()
            # 让终端获得焦点，可直接键入命令
            self.log_view.setFocus()
        # 强制刷新样式（property 选择器生效）
        self.nav_btn_preview.style().unpolish(self.nav_btn_preview)
        self.nav_btn_preview.style().polish(self.nav_btn_preview)
        self.nav_btn_log.style().unpolish(self.nav_btn_log)
        self.nav_btn_log.style().polish(self.nav_btn_log)
        self.nav_btn_preview.update()
        self.nav_btn_log.update()

    # ---------- 串口控制 ----------
    def _serial_open(self):
        if not HAS_SERIAL:
            QMessageBox.warning(self, "错误", "未安装 pyserial，无法打开串口")
            return
        port = self.comb_port.currentText().strip()
        baud = int(self.comb_baud.currentText())
        if not port:
            QMessageBox.warning(self, "提示", "请选择串口")
            return
        self._serial = SerialReader(port, baud, self)
        self._serial.data.connect(self._on_serial_data)
        self._serial.opened.connect(self._on_serial_opened)
        ok = self._serial.open_port()
        if ok:
            self.btn_serial_open.setEnabled(False)
            self.btn_serial_close.setEnabled(True)

    def _serial_close(self):
        if getattr(self, "_serial", None):
            self._serial.close_port()
            self._serial = None
        self.btn_serial_open.setEnabled(True)
        self.btn_serial_close.setEnabled(False)
        self.lbl_serial_status.setText("已断开")
        self.lbl_serial_status.setStyleSheet("color:#f38ba8; font-weight:bold;")
        self.log_view.feed("\r\n-- 串口已关闭 --\r\n")

    def _on_serial_opened(self, ok, msg):
        if ok:
            port = self.comb_port.currentText().strip()
            baud = self.comb_baud.currentText()
            self.lbl_serial_status.setText("● %s @ %s" % (port, baud))
            self.lbl_serial_status.setStyleSheet("color:#4cd964; font-weight:bold;")
            self._status.showMessage("串口已连接")
            self.log_view.feed("\r\n-- 串口已连接: %s @ %s --\r\n" % (port, baud))
            self.log_view.setFocus()
        else:
            self.btn_serial_open.setEnabled(True)
            self.btn_serial_close.setEnabled(False)
            QMessageBox.warning(self, "串口打开失败", msg)

    def _get_encoding(self):
        enc = self.comb_encoding.currentText()
        if enc == "HEX":
            return "HEX", None
        if enc == "ASCII":
            return "ascii", "replace"
        if enc == "GBK":
            return "gbk", "replace"
        return "utf-8", "replace"

    def _decode(self, data):
        enc, dec = self._get_encoding()
        if enc == "HEX":
            return None, " ".join("%02X" % b for b in data)
        return enc, data.decode(enc, errors=dec)

    def _on_serial_data(self, data):
        enc, text = self._decode(data)
        if text is not None:
            if enc == "HEX":
                self.log_view.insertPlainText(text + " ")
            else:
                self.log_view.feed(text)
                # 欧盟法案交互式认证：根据回显推进步骤
                if self._eu_step:
                    self._on_eu_echo(text)
            # debug 捕获模式：累积回显文本用于提取密码
            if self._debug_capture and self._serial:
                self._debug_buf += text
                self._check_debug_capture()
        # 累积最近数据用于 uboot 关键字检测（只保留最近 64KB）
        self._uboot_buf = (self._uboot_buf + data)[-65536:]

    def _serial_raw_write(self, data):
        """从后台线程安全地向串口写入原始字节"""
        if getattr(self, "_serial", None):
            try:
                self._serial.write(data)
            except Exception:
                pass

    # ---------- 快捷命令按钮 ----------
    def _eu_act(self):
        """欧盟法案：交互式认证
        关键：ttyAuth 不能带回车（否则设备跳过 User）
        发 ttyAuth(无回车) -> 识别到 User 再发 admin\r -> 识别到 Password 再发 abcd1234\r"""
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        # 防重入 + 超时保护
        if self._eu_cancel_timer:
            self._eu_cancel_timer.stop()
        self._eu_step = 1
        self._eu_buf = ""
        if self._eu_delay_timer:
            self._eu_delay_timer.stop()
            self._eu_delay_timer = None
        if self._eu_timer:
            self._eu_timer.stop()
            self._eu_timer = None
        # ttyAuth 不带回车
        self._serial_raw_write(b"ttyAuth")
        self._status.showMessage("欧盟法案：已发送 ttyAuth，等待 User...")
        # 超时兜底：15 秒无进展自动复位，防止流程卡死
        self._eu_cancel_timer = QTimer(self)
        self._eu_cancel_timer.setSingleShot(True)
        self._eu_cancel_timer.timeout.connect(self._eu_force_reset)
        self._eu_cancel_timer.start(15000)

    def _send_eu(self, line):
        """发送认证指令（admin / abcd1234 带回车；ttyAuth 不走此方法）"""
        self._serial_raw_write(line.encode("utf-8", errors="replace") + b"\r")

    def _on_eu_echo(self, text):
        """欧盟认证状态机：根据回显提示（user: / password:）延时推进"""
        if self._eu_step == 0:
            return
        self._eu_buf += text
        low = self._eu_buf.lower()
        if self._eu_step == 1 and ("user:" in low or "user " in low or low.rstrip().endswith("user")):
            # 已识别 User 提示，稍作延时等设备稳定在输入态后再发用户名
            self._eu_step = 2
            self._eu_buf = ""
            self._eu_schedule("admin", "已识别 User，准备发送 admin...")
        elif self._eu_step == 2 and ("password:" in low or "password " in low or low.rstrip().endswith("password")):
            self._eu_step = 3
            self._eu_buf = ""
            self._eu_schedule("abcd1234", "已识别 Password，准备发送 abcd1234...")

    def _eu_schedule(self, line, hint):
        """延时一小段后发送下一条，确保设备稳定停在输入态（避免抢发导致错位）"""
        if self._eu_delay_timer:
            self._eu_delay_timer.stop()
        self._eu_delay_timer = QTimer(self)
        self._eu_delay_timer.setSingleShot(True)
        self._eu_delay_timer.timeout.connect(lambda: self._eu_send_and_proceed(line))
        self._status.showMessage("欧盟法案：" + hint)
        self._eu_delay_timer.start(400)

    def _eu_send_and_proceed(self, line):
        self._eu_delay_timer = None
        self._send_eu(line)
        if self._eu_step == 3:
            self._eu_finish("欧盟法案：认证完成")

    def _eu_finish(self, msg):
        self._eu_step = 0
        self._eu_buf = ""
        if self._eu_timer:
            self._eu_timer.stop()
            self._eu_timer = None
        if self._eu_delay_timer:
            self._eu_delay_timer.stop()
            self._eu_delay_timer = None
        if self._eu_cancel_timer:
            self._eu_cancel_timer.stop()
        self.log_view.setFocus()
        self._status.showMessage(msg)

    def _eu_force_reset(self):
        """欧盟认证超时兜底：复位状态机，避免流程卡死"""
        self._eu_cancel_timer = None
        self._eu_step = 0
        self._eu_buf = ""
        if self._eu_delay_timer:
            self._eu_delay_timer.stop()
            self._eu_delay_timer = None
        if self._eu_timer:
            self._eu_timer.stop()
            self._eu_timer = None
        self._status.showMessage("欧盟法案：认证超时，已自动终止")

    def _config_network(self):
        """配置网路：
        先弹窗显示当前(记忆中)的配置值并询问是否修改；
        需要修改则让用户输入新值并记忆；再按最终值发送 setenv + saveenv"""
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        cfg = self._net_config
        current_text = (
            "当前网络配置：\n\n"
            "ServerIP : %s\n"
            "IPAddr   : %s\n"
            "GatewayIP: %s\n\n"
            "是否需要修改？" % (cfg["serverip"], cfg["ipaddr"], cfg["gatewayip"])
        )
        # 询问是否修改
        ret = QMessageBox.question(
            self, "配置网路", current_text,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ret == QMessageBox.Yes:
            new_cfg = self._net_config_dialog(cfg)
            if new_cfg is None:
                return  # 用户取消
            cfg = new_cfg
            self._net_config = new_cfg  # 记忆修改后的值
        # 按最终值发送（先校验 IPv4 格式，防止非法字符经串口注入 uboot 命令）
        for key, val in cfg.items():
            try:
                ipaddress.ip_address(val.strip())
            except ValueError:
                QMessageBox.warning(self, "提示", "%s 不是合法的 IPv4 地址：%r" % (key, val))
                return
        cmds = (
            "setenv serverip %s" % cfg["serverip"],
            "setenv ipaddr %s" % cfg["ipaddr"],
            "setenv gatewayip %s" % cfg["gatewayip"],
            "saveenv",
        )
        for cmd in cmds:
            self._serial_raw_write(cmd.encode("utf-8", errors="replace") + b"\r")
            self.log_view.feed(cmd + "\r\n")
        self.log_view.setFocus()
        self._status.showMessage("配置网路：setenv 与 saveenv 已发送")

    def _net_config_dialog(self, cfg):
        """弹窗让用户修改三个 IP，返回新配置 dict；取消返回 None"""
        dlg = QDialog(self)
        dlg.setWindowTitle("修改网络配置")
        dlg.setMinimumWidth(360)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)

        fields = ["serverip", "ipaddr", "gatewayip"]
        labels = ["ServerIP:", "IPAddr:", "GatewayIP:"]
        edits = {}
        for key, lbl in zip(fields, labels):
            row = QHBoxLayout()
            row.addWidget(QLabel(lbl))
            ed = QLineEdit(cfg.get(key, ""))
            ed.setPlaceholderText("请输入 IP 地址")
            # 输入框背景固定为白色，文字深色（避免被全局样式覆盖）
            ed.setStyleSheet(
                "QLineEdit { background-color:#ffffff; color:#2c3e50;"
                " border:1px solid #c8cdd8; border-radius:4px; padding:6px 10px;"
                " font-size:13px; selection-background-color:#89b4fa; }"
                "QLineEdit:focus { border-color:#5b8def; }")
            edits[key] = ed
            row.addWidget(ed, stretch=1)
            lay.addLayout(row)

        btns = QHBoxLayout()
        btn_ok = QPushButton("确定")
        btn_ok.setObjectName("BtnUp")
        btn_cancel = QPushButton("取消")
        btn_cancel.setObjectName("BtnShot")
        btns.addStretch()
        btns.addWidget(btn_ok)
        btns.addWidget(btn_cancel)
        lay.addLayout(btns)

        result = {}

        def on_ok():
            for k in fields:
                v = edits[k].text().strip()
                if not v:
                    QMessageBox.warning(dlg, "提示", "%s 不能为空" % labels[fields.index(k)])
                    return
                result[k] = v
            dlg.accept()

        btn_ok.clicked.connect(on_ok)
        btn_cancel.clicked.connect(dlg.reject)

        if dlg.exec() != QDialog.Accepted:
            return None
        return result

    def _send_simple_cmd(self, cmd):
        """发送一条简单命令到串口（带回车），并显示回显"""
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        self._serial_raw_write(cmd.encode("utf-8", errors="replace") + b"\r")
        self.log_view.feed(cmd + "\r\n")
        self.log_view.setFocus()
        self._status.showMessage("已发送: %s" % cmd)

    def _send_prthd(self):
        self._send_simple_cmd("prtHardInfo")

    def _send_upd(self):
        self._send_simple_cmd("update")

    def _send_upf(self):
        self._send_simple_cmd("upf")

    def _send_updb(self):
        self._send_simple_cmd("updateb")

    def _enter_debug(self):
        """进入 debug 模式：发送 debug，捕获回显的 5 行并复制到剪贴板"""
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        # 开始捕获
        self._debug_capture = True
        self._debug_buf = ""
        if self._debug_timer:
            self._debug_timer.stop()
        # 超时兜底：3 秒后强制结束捕获
        self._debug_timer = QTimer(self)
        self._debug_timer.setSingleShot(True)
        self._debug_timer.timeout.connect(self._finish_debug_capture)
        self._debug_timer.start(3000)
        self._serial_raw_write(b"debug\r")
        self.log_view.feed("debug\r\n")
        self._status.showMessage("已发送 debug，正在捕获输出...")
        self.log_view.setFocus()

    def _check_debug_capture(self):
        """检查捕获缓冲：非空行达到 5 行即完成"""
        lines = [ln.strip() for ln in self._debug_buf.splitlines() if ln.strip()]
        # 去掉我们发出的 'debug' 回显行
        if lines and lines[0].lower() == "debug":
            lines = lines[1:]
        if len(lines) >= 5:
            self._finish_debug_capture()

    def _finish_debug_capture(self):
        """结束捕获：把 5 行内容复制到剪贴板并弹窗"""
        if not self._debug_capture:
            return
        self._debug_capture = False
        if self._debug_timer:
            self._debug_timer.stop()
            self._debug_timer = None
        lines = [ln.strip() for ln in self._debug_buf.splitlines() if ln.strip()]
        if lines and lines[0].lower() == "debug":
            lines = lines[1:]
        content = "\n".join(lines[:5])
        if content:
            QApplication.clipboard().setText(content)
            self._status.showMessage("已复制 %d 行 debug 输出" % min(len(lines), 5))
            QMessageBox.information(self, "debug 模式",
                                    "已复制以下内容到剪贴板：\n\n%s\n\n"
                                    "请打开 hiklink-hibot，复制密码。" % content)
        else:
            self._status.showMessage("未捕获到 debug 输出")
            QMessageBox.warning(self, "debug 模式", "未捕获到设备回显内容")

    def _uboot_buf_contains_target(self):
        return UbootSender.TARGET in self._uboot_buf

    def _start_uboot(self):
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        if self._uboot_sender is not None and self._uboot_sender.isRunning():
            QMessageBox.warning(self, "提示", "已在执行进入 uboot 模式")
            return
        self._uboot_buf = b""   # 清空检测缓冲
        self.btn_uboot.setEnabled(False)
        self.btn_uboot_stop.setEnabled(True)
        self._status.showMessage("正在进入 uboot 模式...")
        self._uboot_sender = UbootSender(self._serial_raw_write, self._uboot_buf_contains_target, self)
        self._uboot_sender.finished_msg.connect(self._on_uboot_done)
        self._uboot_sender.start()

    def _stop_uboot(self):
        if self._uboot_sender is not None:
            self._uboot_sender.stop()
        self._on_uboot_done("已手动停止")

    def _on_uboot_done(self, msg):
        self._uboot_sender = None
        self.btn_uboot.setEnabled(True)
        self.btn_uboot_stop.setEnabled(False)
        self.log_view.insertPlainText("\n-- [" + msg + "] --\n")
        self._status.showMessage(msg)

    # ---------- scrcpy 嵌入控制 ----------
    def _ensure_embedded(self):
        """确保 scrcpy 窗口已挂载到预览容器（仅在必要时才操作，避免反复重绘）"""
        if not self._connected or not self._scrcpy.hwnd:
            return False
        parent_hwnd = int(self.preview_container.winId())
        cur_parent = _user32.GetParent(ctypes.c_void_p(self._scrcpy.hwnd))
        if cur_parent != parent_hwnd:
            _make_child(self._scrcpy.hwnd)
            _user32.SetParent(ctypes.c_void_p(self._scrcpy.hwnd), ctypes.c_void_p(parent_hwnd))
            _user32.ShowWindow(ctypes.c_void_p(self._scrcpy.hwnd), 5)
            # 嵌入后把主窗口拉回前台，避免 scrcpy 闪现抢焦点
            try:
                _user32.SetForegroundWindow(int(self.winId()))
            except Exception:
                pass
        # 仅在尺寸变化时重设大小，避免每次 tick 都 MoveWindow 干扰绘制
        self._scrcpy.resize_to(self.preview_container)
        self._embedded_once = True
        self.preview_placeholder.hide()
        # 布局稳定后延迟多次重设尺寸，确保首次显示时预览铺满（避免只占四分之一）
        self._schedule_preview_resize()
        return True

    def _schedule_preview_resize(self):
        """在布局稳定后分多次重设 scrcpy 尺寸，保证首次显示铺满容器"""
        if getattr(self, "_resize_timer", None):
            self._resize_timer.stop()
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(False)
        self._resize_timer.timeout.connect(self._do_preview_resize)
        self._resize_tick = 0
        self._resize_timer.start(60)

    def _do_preview_resize(self):
        self._resize_tick += 1
        if self._scrcpy.hwnd:
            self._scrcpy.resize_to(self.preview_container)
        # 重试若干次后停止（布局稳定后尺寸不再变化即可停）
        if self._resize_tick >= 8:
            if self._resize_timer:
                self._resize_timer.stop()
                self._resize_timer = None

    def _tick_embed(self):
        if self._closing:
            return
        if not self._connected or self._busy_state:
            return
        if not self._scrcpy.is_alive():
            self._scrcpy.start()
            return
        if not self._scrcpy.found:
            self._scrcpy.find_window()
        if self._scrcpy.hwnd:
            self._ensure_embedded()

    def _start_preview(self):
        if self._closing:
            return
        if not self._scrcpy.proc:
            ok, msg = self._scrcpy.start()
            if not ok:
                self._status.showMessage(f"启动预览失败: {msg}")

    def _stop_preview(self):
        self._scrcpy.stop()
        self._embedded_once = False
        self.preview_placeholder.show()

    # ---------- slots ----------
    def _on_status(self, connected):
        self._connected = connected
        if connected:
            self.status_label.setText("● 已连接")
            self.status_label.setProperty("class", "")
            self.status_label.setStyle(self.status_label.style())
            for b in (self.btn_install, self.btn_dl_logs, self.btn_up, self.btn_down):
                b.setEnabled(True)
            self._status.showMessage("设备已连接")
            self._start_preview()
        else:
            self.status_label.setText("● 未连接")
            self.status_label.setProperty("class", "off")
            self.status_label.setStyle(self.status_label.style())
            for b in (self.btn_install, self.btn_dl_logs, self.btn_up, self.btn_down):
                b.setEnabled(False)
            self._stop_preview()
            self._status.showMessage("设备已断开，正在尝试重新连接...")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._connected and self._scrcpy.hwnd:
            QTimer.singleShot(50, lambda: self._scrcpy.resize_to(self.preview_container))

    def closeEvent(self, e):
        # 标记正在关闭，屏蔽迟到/残留的 status 信号再次拉起 scrcpy
        self._closing = True
        # 停止预览尺寸重排定时器
        if self._resize_timer:
            self._resize_timer.stop()
            self._resize_timer = None
        # 停止 500ms 定时重连 scrcpy 的 tick 定时器，避免关闭期间其回调重启 scrcpy
        try:
            self._embed_timer.stop()
        except Exception:
            pass
        # 强制终结设备监控线程（立即，而非仅设标志），
        # 避免它在此期间 emit status 重启 scrcpy 或阻塞进程退出
        self._monitor.stop()
        try:
            self._monitor.terminate()
        except Exception:
            pass
        # 后台立即终止 scrcpy 及其全部子进程（含孤儿进程）——不阻塞主线程，
        # 确保没有进程占用 PyInstaller 临时解压目录
        try:
            import threading
            threading.Thread(target=kill_scrcpy_tree, daemon=True).start()
        except Exception:
            kill_scrcpy_tree()
        # 关闭串口后台线程，避免阻止进程退出
        try:
            self._serial_close()
        except Exception:
            pass
        super().closeEvent(e)
        # 用后台线程在短暂延迟后强制退出进程，确保 bootloader 回收临时目录。
        # Job Object(KILL_ON_CLOSE) 会在进程退出时自动终止 scrcpy，无需在主线程等待。
        # 无源码阻塞在关与与杀进程之间，避免窗口“未响应”
        try:
            import threading
            threading.Timer(0.3, lambda: os._exit(0)).start()
        except Exception:
            pass

    def _busy(self, on):
        self._busy_state = on
        for b in (self.btn_install, self.btn_dl_logs, self.btn_up, self.btn_down):
            b.setEnabled(not on and self._connected)
        # 固定高度进度条：显示时进度不确定(忙碌)，隐藏时也常驻不改变布局
        self.progress.setRange(0, 0) if on else self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setVisible(on)

    def _run_async(self, kind, target, on_ok=None):
        """后台执行任务，不阻塞主线程；完成后回调 on_ok(ok, result)"""
        self._busy(True)
        self._busy_on = kind
        worker = TaskRunner(kind, target, self)
        self._worker = worker

        def finish_ok(data):
            _, result = data
            self._end_busy()
            if on_ok:
                on_ok(True, result)

        def finish_fail(kind, msg):
            self._end_busy()
            if on_ok:
                on_ok(False, msg)

        worker.success.connect(finish_ok)
        worker.failed.connect(finish_fail)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _end_busy(self):
        self._busy(False)
        self._busy_on = None

    def on_install(self):
        if not DeviceManager.connected():
            QMessageBox.warning(self, "提示", "设备未连接")
            return
        try:
            dlg = InstallPathDialog(self)
            if dlg.exec() != QDialog.Accepted:
                return
            apk = dlg.apk_path()
        except Exception as e:
            QMessageBox.warning(self, "错误", "选择安装包出错：%s" % e)
            return
        if not apk:
            QMessageBox.warning(self, "提示", "请选择 APK 安装包")
            return
        if not os.path.exists(apk):
            QMessageBox.warning(self, "提示", "所选安装包不存在:\n%s" % apk)
            return
        if not apk.lower().endswith(".apk"):
            QMessageBox.warning(self, "提示", "请选择 .apk 安装包文件")
            return
        self._busy_on = "install"
        self._run_async("install", lambda: DeviceManager.install(apk),
                        self._on_install_done)

    def _on_install_done(self, ok, result):
        if ok:
            QMessageBox.information(self, "完成", result)
        else:
            QMessageBox.warning(self, "安装失败", result)

    def on_download_logs(self):
        if not DeviceManager.connected():
            QMessageBox.warning(self, "提示", "设备未连接")
            return
        self._busy_on = "download_logs"
        self._run_async("download_logs", DeviceManager.download_today_logs,
                        self._on_download_logs_done)

    def _on_download_logs_done(self, ok, result):
        if ok:
            QMessageBox.information(self, "完成", result)
        else:
            QMessageBox.warning(self, "下载失败", result)

    def on_upload(self):
        if not DeviceManager.connected():
            QMessageBox.warning(self, "提示", "设备未连接")
            return
        local, _ = QFileDialog.getOpenFileName(self, "选择要上传的文件")
        if not local:
            return
        dev_dir = self.up_path.text().strip()
        if not dev_dir:
            QMessageBox.warning(self, "提示", "请输入上传目标设备路径")
            return
        self._busy_on = "upload"
        self._run_async("upload", lambda: DeviceManager.upload(local, dev_dir),
                        self._on_upload_done)

    def _on_upload_done(self, ok, result):
        if ok:
            self._status.showMessage("上传成功")
        else:
            QMessageBox.warning(self, "错误", "上传失败")

    def on_download(self):
        if not DeviceManager.connected():
            QMessageBox.warning(self, "提示", "设备未连接")
            return
        dev_path = self.dl_path.text().strip()
        if not dev_path:
            QMessageBox.warning(self, "提示", "请输入设备路径")
            return
        local_dir = QFileDialog.getExistingDirectory(self, "选择保存位置")
        if not local_dir:
            return
        self._busy_on = "download"
        self._run_async("download", lambda: DeviceManager.download(dev_path, local_dir),
                        self._on_download_done)

    def _on_download_done(self, ok, result):
        if ok:
            self._status.showMessage("下载完成")
        else:
            QMessageBox.warning(self, "错误", "下载失败，请检查设备内路径是否存在")

    def _browse_up(self):
        if not DeviceManager.connected():
            QMessageBox.warning(self, "提示", "设备未连接")
            return
        start = self.up_path.text().strip() or "/sdcard/Download"
        dlg = DevicePathDialog(mode="dir", start=start, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self.up_path.setText(dlg.current_path())

    def _browse_dl(self):
        if not DeviceManager.connected():
            QMessageBox.warning(self, "提示", "设备未连接")
            return
        start = self.dl_path.text().strip() or "/sdcard"
        dlg = DevicePathDialog(mode="file", start=start, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self.dl_path.setText(dlg.current_path())


def main():
    # 程序启动最前端：清理上次异常退出可能残留的 scrcpy，避免其脱离本程序独立弹前台
    kill_scrcpy_tree()
    app = QApplication(sys.argv)
    app.setStyleSheet(DARK_STYLE)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
