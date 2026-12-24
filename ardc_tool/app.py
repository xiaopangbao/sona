"""设备控制台 2.0 —— 程序入口。

各功能模块（同目录）：
  theme            深色主题
  winutil          Win32 / 进程 / 路径辅助
  core             设备管理与后台线程
  serial_console   串口终端与串口线程
  tftp_server      内置 TFTP 服务器（tftpy 懒加载）
  embeds           scrcpy / 外部工具窗口嵌入
  dialogs          对话框
  main_window      主窗口（四个页面）
"""
import os
import sys
import tempfile
from datetime import datetime

from PySide6.QtWidgets import QApplication

from theme import DARK_STYLE
from main_window import MainWindow

# 兼容旧引用：重新导出常用名称（外部脚本/测试可能直接 import app）
from winutil import (  # noqa: F401
    ADB, CREATE_NO_WINDOW, DEV_UPLOAD_DIR, GWL_STYLE, SCRCPY,
    SMTO_ABORTIFHUNG, SMTO_BLOCK, SWP_FRAMECHANGED, SWP_NOACTIVATE,
    SWP_NOMOVE, SWP_NOZORDER, SWP_NOSIZE, SWP_SHOWWINDOW, WS_CAPTION,
    WS_CHILD, WS_MAXIMIZEBOX, WS_MINIMIZEBOX, WS_POPUP, WS_SYSMENU,
    WS_THICKFRAME, WS_VISIBLE, _assign_job_kill_on_close, _desktop_dir,
    _find_adb, _find_scrcpy, _ipv4_cache, _kill_procs_by_name,
    _local_ipv4_list, _make_child, _scrcpy_env, _user32, _window_hung,
    _window_responsive, adb_cmd, kill_scrcpy_tree, run_quiet,
)
from core import (  # noqa: F401
    DeviceManager, DeviceMonitor, TaskRunner, _MainThreadCaller,
)
from serial_console import (  # noqa: F401
    HAS_SERIAL, SerialReader, TerminalWidget, UbootSender,
)
from tftp_server import (  # noqa: F401
    TftpServerThread, _TftpProgressFile, _get_tftpy,
)
from embeds import (  # noqa: F401
    PreviewFullscreenWindow, ScrcpyEmbed, ToolEmbed,
)
from dialogs import (  # noqa: F401
    DevicePathDialog, InstallPathDialog,
)

import tftp_server as _tftp_server


def __getattr__(name):
    # 兼容旧版本直接访问 app._tftpy_mod（实际值保存在 tftp_server 模块中）
    if name == "_tftpy_mod":
        return _tftp_server._tftpy_mod
    raise AttributeError("module %r has no attribute %r" % (__name__, name))


def _log_line(msg):
    """把启动阶段/异常信息追加写入日志文件，便于在别人电脑上排查崩溃。"""
    try:
        p = os.path.join(tempfile.gettempdir(), "设备控制台2.0_error.log")
        try:
            if os.path.getsize(p) > 512 * 1024:
                os.remove(p)
        except Exception:
            pass
        with open(p, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _install_crash_log():
    """把未捕获异常写入日志文件，便于别人电脑上出问题时排查（无控制台窗口看不到报错）"""
    import traceback

    # 原生崩溃（访问违例等）也记录：faulthandler 钩到本进程的致命信号
    try:
        import faulthandler
        p = os.path.join(tempfile.gettempdir(), "设备控制台2.0_crash.log")
        try:
            if os.path.getsize(p) > 512 * 1024:
                os.remove(p)
        except Exception:
            pass
        _fh = open(p, "a")
        faulthandler.enable(file=_fh, all_threads=True)
        globals()["_CRASH_FH"] = _fh  # 保持文件句柄不被回收
    except Exception:
        pass

    def _hook(exctype, value, tb):
        try:
            p = os.path.join(tempfile.gettempdir(), "设备控制台2.0_error.log")
            with open(p, "a", encoding="utf-8") as f:
                f.write("==== %s ====\n" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                traceback.print_exception(exctype, value, tb, file=f)
        except Exception:
            pass
        try:
            sys.__excepthook__(exctype, value, tb)
        except Exception:
            pass

    sys.excepthook = _hook
    try:
        import threading

        def _thread_hook(args):
            try:
                p = os.path.join(tempfile.gettempdir(), "设备控制台2.0_error.log")
                with open(p, "a", encoding="utf-8") as f:
                    f.write("==== thread %s ====\n" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                    traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback, file=f)
            except Exception:
                pass

        threading.excepthook = _thread_hook
    except Exception:
        pass


def main():
    _log_line("=== 启动. exe=%s frozen=%s py=%s plat=%s" % (
        sys.executable, getattr(sys, "frozen", False),
        sys.version.split()[0], sys.platform))
    try:
        _log_line("meipass=%s cwd=%s" % (getattr(sys, "_MEIPASS", ""), os.getcwd()))
        _install_crash_log()
        _log_line("stage: crash log installed")
        # 不再全局杀 scrcpy.exe：子进程已挂 Job Object，宿主退出会自动回收，
        # 避免误杀用户自己在用的 scrcpy。
        app = QApplication(sys.argv)
        _log_line("stage: QApplication created")
        app.setStyleSheet(DARK_STYLE)
        w = MainWindow()
        _log_line("stage: MainWindow created")
        w.show()
        _log_line("stage: window shown")
        rc = app.exec()
        _log_line("stage: app.exec returned %s" % rc)
        sys.exit(rc)
    except Exception:
        import traceback
        try:
            p = os.path.join(tempfile.gettempdir(), "设备控制台2.0_error.log")
            with open(p, "a", encoding="utf-8") as f:
                f.write("==== 启动失败 %s ====\n" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                traceback.print_exc(file=f)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
