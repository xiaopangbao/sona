"""外部窗口嵌入：scrcpy 预览、通用工具窗口、全屏预览窗口。"""
import ctypes
import ctypes.wintypes
import os
import subprocess
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget

from winutil import (
    CREATE_NO_WINDOW, SCRCPY, SWP_FRAMECHANGED, SWP_NOACTIVATE, SWP_NOMOVE,
    SWP_NOSIZE, SWP_NOZORDER, _assign_job_kill_on_close, _make_child,
    _scrcpy_env, _user32, _window_hung, _window_responsive, kill_scrcpy_tree,
)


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
        # scrcpy 视频画面原始比例（在嵌入前从它自己的窗口客户区读取），
        # 用于把嵌入窗口按画面比例缩放并居中，避免“窗口和实际画面不一致”
        self.video_w = 0
        self.video_h = 0
        # 画面比例需要“连续两次采样一致”才锁定：scrcpy 窗口刚创建时尺寸可能尚未定稿，
        # 若在那一瞬间采样就会得到错误比例，导致预览画面比例不对/显示不全。
        self._aspect_ready = False
        self._aspect_last = None
        self._aspect_last_ts = 0.0
        self._found_ts = 0.0
        # 录屏文件路径；非空时启动 scrcpy 会带 --record
        self.record_path = None
        # 是否优先使用瑞芯微硬件编码器；设备/编码失败后自动回退为默认编码器
        self.use_rk_encoder = True
        self._start_ts = 0.0
        # 残留 scrcpy 清理已由 main() 在最前端统一处理，此处不再重复 taskkill

    def _reap_prev(self):
        """检查上一次 scrcpy 是否异常退出：若使用 rk 编码器启动后很快退出则回退默认编码器"""
        p = self.proc
        if p is None:
            return
        if p.poll() is not None:
            if self.use_rk_encoder and self._start_ts and (time.time() - self._start_ts) < 15:
                self.use_rk_encoder = False
            self.proc = None

    def start(self):
        if not SCRCPY:
            return False, "未找到 scrcpy.exe"
        self._reap_prev()
        if self.proc and self.proc.poll() is None:
            return True, "already running"
        try:
            if self._job:
                try:
                    ctypes.windll.kernel32.CloseHandle(self._job)
                except Exception:
                    pass
                self._job = None
            self.hwnd = None
            self.found = False
            self._aspect_ready = False
            self._aspect_last = None
            self._aspect_last_ts = 0.0
            self._found_ts = 0.0
            self.video_w = 0
            self.video_h = 0
            env = _scrcpy_env()
            args = [SCRCPY, "--no-audio", "--window-borderless",
                    "--window-title", self.WINDOW_TITLE,
                    "--video-bit-rate", "50M"]
            if self.use_rk_encoder:
                args += ["--video-encoder", "c2.rk.avc.encoder"]
            if self.record_path:
                try:
                    os.makedirs(os.path.dirname(os.path.abspath(self.record_path)), exist_ok=True)
                except Exception:
                    pass
                args += ["--record", self.record_path]
            self._start_ts = time.time()
            self.proc = subprocess.Popen(
                args,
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
            if not self._found_ts:
                self._found_ts = time.time()
            # 比例锁定由 _capture_aspect 的“连续两次采样一致”机制完成，
            # 避免窗口刚创建、尺寸未定稿时采到错误比例
            if not self._aspect_ready:
                self._capture_aspect()
        else:
            self._lookup_i += 1
        return hwnd

    def _capture_aspect(self, force=False):
        """采样 scrcpy 窗口客户区尺寸作为画面基准比例。
        连续两次采样相同（或在窗口发现后超时兜底）才锁定，避免采到创建瞬间的错误尺寸。"""
        if not self.hwnd:
            return False
        try:
            r = ctypes.wintypes.RECT()
            _user32.GetClientRect(ctypes.c_void_p(self.hwnd), ctypes.byref(r))
            w = r.right - r.left
            h = r.bottom - r.top
        except Exception:
            return False
        if w < 16 or h < 16:
            return False
        now = time.time()
        if force or (self._found_ts and now - self._found_ts > 2.5):
            self.video_w, self.video_h = w, h
            self._aspect_last = (w, h)
            self._aspect_last_ts = now
            self._aspect_ready = True
            return True
        if self._aspect_last == (w, h):
            if not self._aspect_ready and now - self._aspect_last_ts >= 0.25:
                self.video_w, self.video_h = w, h
                self._aspect_ready = True
        else:
            self._aspect_last = (w, h)
            self._aspect_last_ts = now
        return self._aspect_ready

    def embed_into(self, parent_widget):
        """把 scrcpy 窗口 SetParent 进 parent, 并铺满其客户区"""
        if not self.hwnd or _window_hung(self.hwnd) or not _window_responsive(self.hwnd, 200):
            return
        parent_hwnd = int(parent_widget.winId())
        _make_child(self.hwnd)
        _user32.SetParent(ctypes.c_void_p(self.hwnd), ctypes.c_void_p(parent_hwnd))
        self.resize_to(parent_widget)
        _user32.ShowWindow(ctypes.c_void_p(self.hwnd), 5)  # SW_SHOW

    def resize_to(self, parent_widget):
        """按设备画面比例，把 scrcpy 窗口缩放并居中到预览容器内。

        关键点：不再把窗口硬拉成容器的任意比例。scrcpy 内部是保持画面比例的，
        如果窗口比例和画面比例不一致，它会在窗口内留黑边，表现为“嵌入窗口和实际
        画面不一致”。这里先算出符合画面比例的最大矩形并居中放置，使 scrcpy 的
        客户区与视频画面完全一致，周围多出来的区域由容器深色背景自然填充。
        """
        if not self.hwnd or _window_hung(self.hwnd) or not _window_responsive(self.hwnd, 200):
            return None
        parent_hwnd = int(parent_widget.winId())
        r = ctypes.wintypes.RECT()
        _user32.GetClientRect(ctypes.c_void_p(parent_hwnd), ctypes.byref(r))
        cw = r.right - r.left
        ch = r.bottom - r.top
        if cw <= 0 or ch <= 0:
            return (cw, ch)

        # 若首次没拿到比例，且窗口尚未嵌入（仍是顶层窗口），立即读取并锁定一次
        if (not self._aspect_ready) and not _user32.GetParent(ctypes.c_void_p(self.hwnd)):
            self._capture_aspect(force=True)
        vw, vh = self.video_w, self.video_h
        if vw <= 0 or vh <= 0:
            # 还没拿到画面比例时先铺满，拿到后会自动纠正
            w, h = cw, ch
        elif cw * vh <= ch * vw:
            # 容器更“窄高”：以宽度为准（向下取整避免 1px 溢出被裁）
            w = cw
            h = max(1, int(cw * vh / float(vw)))
        else:
            # 容器更“宽扁”：以高度为准
            h = ch
            w = max(1, int(ch * vw / float(vh)))
        x = (cw - w) // 2
        y = (ch - h) // 2

        # 读取窗口当前实际矩形（转换到父窗口客户区坐标），只有真正变化时才移动，
        # 既能校正漂移，又避免每次 tick 都 MoveWindow 造成闪烁
        cur = ctypes.wintypes.RECT()
        if _user32.GetWindowRect(ctypes.c_void_p(self.hwnd), ctypes.byref(cur)):
            pt = ctypes.wintypes.POINT(cur.left, cur.top)
            _user32.MapWindowPoints(None, ctypes.c_void_p(parent_hwnd), ctypes.byref(pt), 1)
            cur_w = cur.right - cur.left
            cur_h = cur.bottom - cur.top
            if (pt.x, pt.y, cur_w, cur_h) == (x, y, w, h):
                self._last_w = w
                self._last_h = h
                return (w, h)
        _user32.SetWindowPos(
            ctypes.c_void_p(self.hwnd), None, x, y, w, h,
            SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)
        self._last_w = w
        self._last_h = h
        return (w, h)

    def is_alive(self):
        return self.proc is not None and self.proc.poll() is None

    def graceful_shutdown(self, timeout=4.0):
        """优雅关闭 scrcpy：先发 WM_CLOSE 让其正常退出（这样录像文件能正确收尾），
        超时再强制结束。随后清理 Job 与状态。"""
        proc = self.proc
        hwnd = self.hwnd
        job = self._job
        pid = proc.pid if proc is not None else None
        if hwnd:
            try:
                _user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0)  # WM_CLOSE
            except Exception:
                pass
        if proc and proc.poll() is None:
            try:
                proc.wait(timeout=timeout)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=2)
                except Exception:
                    pass
        # 兜底：只清理本实例启动的 scrcpy 及其子进程，避免误杀用户自己开的 scrcpy
        if pid:
            kill_scrcpy_tree(pid)
        if job:
            try:
                ctypes.windll.kernel32.CloseHandle(job)
            except Exception:
                pass
            if self._job is job:
                self._job = None
        # 只在状态仍是本次要关闭的对象时清空，避免误清后台关闭期间新启动的实例
        if self.proc is proc:
            self.proc = None
        if self.hwnd == hwnd:
            self.hwnd = None
            self.found = False

    def stop(self):
        # 优雅关闭以让录屏文件收尾，再等文件句柄释放
        self.graceful_shutdown(timeout=4.0)
        time.sleep(0.2)


class ToolEmbed:
    """启动并嵌入任意外部工具窗口（按进程 PID / Flutter 窗口类查找）"""
    def __init__(self):
        self.proc = None
        self.hwnd = None
        self._job = None
        self._last_size = (0, 0)
        self._title_hint = ""

    def start(self, exe, hidden=False):
        if not exe or not os.path.exists(exe):
            return False, "未找到工具: %s" % (exe or "(空)")
        if self.proc and self.proc.poll() is None:
            return True, "already running"
        try:
            if self._job:
                try:
                    ctypes.windll.kernel32.CloseHandle(self._job)
                except Exception:
                    pass
                self._job = None
            self.hwnd = None
            self._title_hint = os.path.splitext(os.path.basename(exe))[0].lower()
            env = dict(os.environ)
            si = None
            if hidden:
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 0  # SW_HIDE：后台预加载时不闪窗
            self.proc = subprocess.Popen(
                [exe], cwd=os.path.dirname(exe),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=env, creationflags=CREATE_NO_WINDOW,
                startupinfo=si)
            self._job = _assign_job_kill_on_close(self.proc)
            self.hwnd = None
        except Exception as e:
            self.proc = None
            return False, str(e)
        return True, "started"

    def is_alive(self):
        return self.proc is not None and self.proc.poll() is None

    def cleanup_dead(self):
        """进程已退出时释放 Job 句柄并清空状态，避免句柄泄漏"""
        if self._job:
            try:
                ctypes.windll.kernel32.CloseHandle(self._job)
            except Exception:
                pass
            self._job = None
        self.proc = None
        self.hwnd = None

    def top_windows(self, resp_timeout=0):
        """枚举该工具进程当前所有顶层窗口（仅保留能响应消息的），
        返回 [(hwnd, is_flutter, title_match, visible, has_title, area, title)]。
        resp_timeout<=0 时用非阻塞的 IsHungAppWindow 快筛，避免高频轮询阻塞界面。"""
        if not self.proc:
            return []
        pid = self.proc.pid
        found = []
        u32 = _user32
        try:
            u32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
        except Exception:
            pass

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def cb(h, _l):
            wp = ctypes.c_uint()
            u32.GetWindowThreadProcessId(h, ctypes.byref(wp))
            if wp.value == pid:
                cls = ctypes.create_unicode_buffer(128)
                u32.GetClassNameW(h, cls, 128)
                ttl = ctypes.create_unicode_buffer(256)
                u32.GetWindowTextW(h, ttl, 256)
                r = ctypes.wintypes.RECT()
                area = 0
                try:
                    u32.GetWindowRect(ctypes.c_void_p(h), ctypes.byref(r))
                    area = max(0, r.right - r.left) * max(0, r.bottom - r.top)
                except Exception:
                    pass
                visible = bool(u32.IsWindowVisible(h))
                is_flutter = (cls.value == "FLUTTER_RUNNER_WIN32_WINDOW")
                # 排除 IME/内部辅助隐藏窗口（Qt 的 QEventDispatcherWin32_Internal_Widget 等）
                cn = cls.value
                helper = (cn.startswith("QEventDispatcher") or cn == "IME"
                          or cn == "MSCTFIME UI" or cn.startswith("MSCTF"))
                if helper:
                    return True
                # 允许匹配隐藏窗口（后台预加载时工具以 SW_HIDE 启动）
                has_title = bool(ttl.value.strip())
                tl = ttl.value.lower()
                hint = self._title_hint
                title_match = bool(hint) and (
                    hint in tl or (len(hint) >= 5 and hint[:4] in tl))
                if is_flutter or has_title or area >= 200 * 200:
                    if resp_timeout and resp_timeout > 0:
                        ok = _window_responsive(h, resp_timeout)
                    else:
                        ok = not _window_hung(h)
                    if ok:
                        found.append((h, is_flutter, title_match, visible,
                                      has_title, area, ttl.value))
            return True

        try:
            u32.EnumWindows(cb, 0)
        except Exception:
            pass
        return found

    @staticmethod
    def _rank(row):
        h, fl, tm, vis, ht, area, ttl = row
        # 可见优先（真正的主界面在初始化完成后才显示），其次 Flutter 窗口、
        # 标题命中工具名，最后按面积取最大（避开小提示框）
        return (1 if vis else 0, 1 if fl else 0, 1 if tm else 0, area)

    @staticmethod
    def _win_area(hwnd):
        try:
            r = ctypes.wintypes.RECT()
            _user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
            return max(0, r.right - r.left) * max(0, r.bottom - r.top)
        except Exception:
            return 0

    _DIALOG_TITLES = ("提示", "错误", "警告", "信息", "warning", "error",
                      "information", "question", "confirm")

    @classmethod
    def _is_dialog_title(cls, title):
        t = (title or "").strip().lower()
        if not t:
            return False
        return any(k == t or t.startswith(k) for k in cls._DIALOG_TITLES)

    def _pick(self, rows, visible_only=False, strict=True, allow_fallback=True):
        """从候选中选最合适的主窗口。
        strict=True 时优先标题命中工具名或 Flutter 窗口；
        若都没有（例如主窗口标题是中文“设备网络搜索”，不含工具名），
        则在 allow_fallback 时退而选择“可见、面积较大、且不是提示框”的窗口，
        避免主界面永远嵌不进来而露在外面。"""
        cand = [r for r in rows if (not visible_only or r[3])]
        if strict:
            # 只要存在可见窗口，就只在可见窗口里挑（隐藏的占位窗口不能盖过真正的主界面）
            vis = [r for r in cand if r[3]]
            pool = vis if vis else cand
            named = [r for r in pool if r[1] or r[2]]
            if named:
                return max(named, key=self._rank)[0]
            if not allow_fallback:
                return 0
            # 回退：可见 + 面积足够大（>= 400x300）+ 标题不像提示框
            cand = [r for r in pool if r[3] and r[5] >= 400 * 300
                    and not self._is_dialog_title(r[6])]
        if not cand:
            return 0
        return max(cand, key=self._rank)[0]

    def find_window(self):
        rows = self.top_windows()
        hwnd = self._pick(rows, strict=True)
        if hwnd:
            self.hwnd = hwnd
        return hwnd

    def embed_into(self, container):
        if not self.hwnd or _window_hung(self.hwnd):
            return
        parent_hwnd = int(container.winId())
        _make_child(self.hwnd)
        _user32.SetParent(ctypes.c_void_p(self.hwnd), ctypes.c_void_p(parent_hwnd))
        try:
            _user32.SetWindowPos(ctypes.c_void_p(self.hwnd), None, 0, 0, 0, 0,
                                 SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)
        except Exception:
            pass
        _user32.ShowWindow(ctypes.c_void_p(self.hwnd), 5)
        self.resize_to(container)

    def resize_to(self, container):
        if not self.hwnd or _window_hung(self.hwnd):
            return
        parent_hwnd = int(container.winId())
        r = ctypes.wintypes.RECT()
        _user32.GetClientRect(ctypes.c_void_p(parent_hwnd), ctypes.byref(r))
        cw = r.right - r.left
        ch = r.bottom - r.top
        if cw <= 0 or ch <= 0:
            return
        self._last_size = (cw, ch)
        cur = ctypes.wintypes.RECT()
        try:
            if _user32.GetWindowRect(ctypes.c_void_p(self.hwnd), ctypes.byref(cur)):
                pt = ctypes.wintypes.POINT(cur.left, cur.top)
                _user32.MapWindowPoints(None, ctypes.c_void_p(parent_hwnd), ctypes.byref(pt), 1)
                if (pt.x, pt.y, cur.right - cur.left, cur.bottom - cur.top) == (0, 0, cw, ch):
                    return
        except Exception:
            pass
        _user32.MoveWindow(ctypes.c_void_p(self.hwnd), 0, 0, cw, ch, True)

    def force_redraw(self):
        """强制嵌入工具重绘：把窗口高度抖 1px 再恢复，触发一次 WM_SIZE。
        （Flutter 窗口被父页面隐藏后再次显示时可能不自动重绘，需要这样唤醒。）"""
        if not self.hwnd or _window_hung(self.hwnd):
            return
        cw, ch = self._last_size
        if cw <= 0 or ch <= 1:
            return
        try:
            _user32.MoveWindow(ctypes.c_void_p(self.hwnd), 0, 0, cw, ch - 1, True)
            _user32.MoveWindow(ctypes.c_void_p(self.hwnd), 0, 0, cw, ch, True)
        except Exception:
            pass

    def request_close(self):
        """非阻塞关闭：只通知工具窗口退出，不等待进程结束（用于软件关闭时快速退出）"""
        if self.hwnd:
            try:
                _user32.PostMessageW(ctypes.c_void_p(self.hwnd), 0x0010, 0, 0)
            except Exception:
                pass

    def stop(self):
        proc = self.proc
        hwnd = self.hwnd
        job = self._job
        if hwnd:
            try:
                _user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0)
            except Exception:
                pass
        if proc and proc.poll() is None:
            try:
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=2)
                except Exception:
                    pass
        if job:
            try:
                ctypes.windll.kernel32.CloseHandle(job)
            except Exception:
                pass
            if self._job is job:
                self._job = None
        if self.proc is proc:
            self.proc = None
        if self.hwnd == hwnd:
            self.hwnd = None


class PreviewFullscreenWindow(QWidget):
    """预览全屏窗口：黑色背景，承载嵌入的 scrcpy 原生窗口；Esc/双击退出。"""
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Window | Qt.FramelessWindowHint)
        self.setWindowTitle("设备预览-全屏")
        self.setStyleSheet("background-color:#000000;")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.BlankCursor)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Escape, Qt.Key_F11):
            self.closed.emit()
            return
        super().keyPressEvent(e)

    def mouseDoubleClickEvent(self, e):
        self.closed.emit()

    def closeEvent(self, e):
        e.ignore()
        self.closed.emit()
