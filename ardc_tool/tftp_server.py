"""内置 TFTP 服务器（tftpy 懒加载，双向传输）。"""
import logging
import os
import re
import socket
import time

from PySide6.QtCore import QThread, Signal

# tftpy 仅在启动 TFTP 服务器时才需要，改为懒加载：避免程序启动时加载它拖慢打开速度
_tftpy_mod = None


def _get_tftpy():
    """懒加载 tftpy（仅 TFTP 页首次启动时导入）。不可用返回 False。"""
    global _tftpy_mod
    if _tftpy_mod is None:
        try:
            import tftpy as _t
            _tftpy_mod = _t
        except Exception:
            _tftpy_mod = False
    return _tftpy_mod


class _TftpProgressFile(object):
    """包装写文件对象，向上转发写入进度（设备上传到 PC 时显示进度）。
    进度信号做节流（约 10 次/秒），避免每块数据都跨线程发信号拖慢界面/传输。"""
    def __init__(self, f, name, total, emit):
        self._f = f
        self._name = name
        self._total = total
        self._done = 0
        self._emit = emit
        self._last_emit = 0.0

    def write(self, data):
        n = self._f.write(data)
        self._done += len(data)
        now = time.monotonic()
        if (now - self._last_emit) >= 0.1 or (self._total > 0 and self._done >= self._total):
            self._last_emit = now
            try:
                self._emit(self._name, self._done, self._total)
            except Exception:
                pass
        return n

    def close(self):
        try:
            self._f.close()
        finally:
            try:
                self._emit(self._name, self._done, self._total)
            except Exception:
                pass

    def __getattr__(self, item):
        return getattr(self._f, item)


class TftpServerThread(QThread):
    """内置 TFTP 服务器（tftpy），支持双向：
       - RRQ（设备从 PC 下载）：从 download_root 提供文件
       - WRQ（设备上传到 PC）：按文件名写入 upload_dir
    """
    sig_status = Signal(bool, str)          # 运行中?, 描述
    sig_log = Signal(str, str)              # level, message
    sig_progress = Signal(str, int, int)    # 文件名, 已完成字节, 总字节(-1未知)

    _INTERESTING = (
        "opening file", "transferred", "average rate", "file not found",
        "not within", "failed", "timeout", "fatal", "successful transfer",
        "error", "already", "requested file",
    )

    def __init__(self, download_root, upload_dir, listen_ip, port, parent=None):
        super().__init__(parent)
        self.download_root = download_root
        self.upload_dir = upload_dir
        self.listen_ip = listen_ip
        self.port = int(port)
        self._server = None
        self._stop_requested = False

    def _upload_open(self, path, context):
        # 设备上传：只按文件名落到 upload_dir，避免目录穿越/写进下载根
        name = os.path.basename((context.file_to_transfer or "").replace("\\", "/"))
        if not name or name in (".", ".."):
            return None
        up_root = os.path.abspath(self.upload_dir)
        dest = os.path.abspath(os.path.join(up_root, name))
        if not (dest == up_root or dest.startswith(up_root + os.sep)):
            return None
        try:
            os.makedirs(up_root, exist_ok=True)
        except Exception as e:
            self.sig_log.emit("ERROR", "创建上传目录失败: %s" % e)
            return None
        total = -1
        try:
            t = context.options.get("tsize")
            if t:
                total = int(t)
        except Exception:
            total = -1
        self.sig_log.emit("INFO", "设备上传: %s -> %s" % (name, dest))
        try:
            f = open(dest, "wb")
        except Exception as e:
            self.sig_log.emit("ERROR", "打开上传文件失败: %s" % e)
            return None
        return _TftpProgressFile(f, name, total, self.sig_progress.emit)

    def run(self):
        tf = _get_tftpy()
        if tf is False:
            self.sig_status.emit(False, "未安装 tftpy，无法启动 TFTP")
            return

        outer = self

        class _Bridge(logging.Handler):
            def emit(self, record):
                try:
                    msg = record.getMessage()
                except Exception:
                    msg = str(record.msg)
                low = msg.lower()
                if (record.levelno >= logging.WARNING
                        or any(p in low for p in outer._INTERESTING)
                        or re.search(r"\d{1,3}(?:\.\d{1,3}){3}:\d+", msg)):
                    try:
                        outer.sig_log.emit(record.levelname, msg)
                    except Exception:
                        pass

        handler = _Bridge()
        handler.setLevel(logging.INFO)
        tftp_logger = logging.getLogger("tftpy")
        old_level = tftp_logger.level
        try:
            tftp_logger.addHandler(handler)
            tftp_logger.setLevel(logging.INFO)
        except Exception:
            pass

        try:
            self._server = tf.TftpServer(self.download_root, upload_open=self._upload_open, flock=False)
            if self._stop_requested:
                return
            # 先探测端口能否正常绑定，再对外报“运行中”，避免端口被占用时界面误显示为已启动
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                probe.bind((self.listen_ip or "0.0.0.0", self.port))
            except OSError as e:
                self.sig_status.emit(False, "TFTP 启动失败（端口 %d 可能被占用）: %s" % (self.port, e))
                return
            finally:
                try:
                    probe.close()
                except Exception:
                    pass
            self.sig_status.emit(True, "TFTP 已监听 %s:%d" % (self.listen_ip or "0.0.0.0", self.port))
            self._server.listen(listenip=self.listen_ip or "",
                                listenport=self.port, timeout=0.2)
        except OSError as e:
            self.sig_status.emit(False, "TFTP 启动失败（端口可能被占用）: %s" % e)
        except Exception as e:
            self.sig_status.emit(False, "TFTP 启动失败: %s" % e)
        finally:
            try:
                tftp_logger.removeHandler(handler)
                tftp_logger.setLevel(old_level)
            except Exception:
                pass
            self._server = None
            self.sig_status.emit(False, "TFTP 已停止")

    def stop(self):
        self._stop_requested = True
        srv = self._server
        if srv is not None:
            try:
                srv.stop(now=True)
            except Exception:
                pass
