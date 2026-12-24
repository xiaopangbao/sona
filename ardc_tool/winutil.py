"""Win32 与系统工具：API 签名、窗口消息探测、进程终止、路径探测等。"""
import os
import sys
import ctypes
import ctypes.wintypes
import subprocess
import socket
import time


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

_user32 = ctypes.windll.user32

SMTO_ABORTIFHUNG = 0x0002
SMTO_BLOCK = 0x0001

def _setup_win32_sigs():
    """显式声明 Win32 API 的指针宽度签名（64 位下默认 int 返回会截断句柄）。
    避免在某些机器上 HWND/HANDLE 大于 2^31 时被截断导致异常。"""
    try:
        u = _user32
        k = ctypes.windll.kernel32
        sh = ctypes.windll.shell32
        u.FindWindowW.restype = ctypes.c_void_p
        u.FindWindowW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        u.GetParent.restype = ctypes.c_void_p
        u.GetParent.argtypes = [ctypes.c_void_p]
        u.SetParent.restype = ctypes.c_void_p
        u.SetParent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        u.IsWindow.restype = ctypes.c_bool
        u.IsWindow.argtypes = [ctypes.c_void_p]
        u.IsWindowVisible.restype = ctypes.c_bool
        u.IsWindowVisible.argtypes = [ctypes.c_void_p]
        u.IsHungAppWindow.restype = ctypes.c_bool
        u.IsHungAppWindow.argtypes = [ctypes.c_void_p]
        u.GetWindowLongW.restype = ctypes.c_long
        u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u.SetWindowLongW.restype = ctypes.c_long
        u.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
        u.ShowWindow.restype = ctypes.c_bool
        u.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u.ShowWindowAsync.restype = ctypes.c_bool
        u.ShowWindowAsync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u.PostMessageW.restype = ctypes.c_bool
        u.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                   ctypes.c_size_t, ctypes.c_size_t]
        u.GetWindowRect.restype = ctypes.c_bool
        u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        u.GetClientRect.restype = ctypes.c_bool
        u.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        u.MoveWindow.restype = ctypes.c_bool
        u.MoveWindow.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_bool]
        u.SetWindowPos.restype = ctypes.c_bool
        u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u.MapWindowPoints.restype = ctypes.c_int
        u.MapWindowPoints.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.c_void_p, ctypes.c_uint]
        u.SetForegroundWindow.restype = ctypes.c_bool
        u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        u.SendMessageTimeoutW.restype = ctypes.c_size_t
        u.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
                                          ctypes.c_size_t, ctypes.c_uint, ctypes.c_uint,
                                          ctypes.POINTER(ctypes.c_size_t)]
        k.CreateJobObjectW.restype = ctypes.c_void_p
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        k.SetInformationJobObject.restype = ctypes.c_bool
        k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                              ctypes.c_void_p, ctypes.c_uint]
        k.AssignProcessToJobObject.restype = ctypes.c_bool
        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.CloseHandle.restype = ctypes.c_bool
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.GetCurrentProcess.argtypes = []
        k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        k.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint, ctypes.c_uint]
        k.Process32FirstW.restype = ctypes.c_bool
        k.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.Process32NextW.restype = ctypes.c_bool
        k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.OpenProcess.restype = ctypes.c_void_p
        k.OpenProcess.argtypes = [ctypes.c_uint, ctypes.c_bool, ctypes.c_uint]
        k.TerminateProcess.restype = ctypes.c_bool
        k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        sh.ShellExecuteW.restype = ctypes.c_void_p
        sh.ShellExecuteW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
                                     ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_int]
        u.EnumWindows.restype = ctypes.c_bool
        u.EnumWindows.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        u.GetWindowThreadProcessId.restype = ctypes.c_uint
        u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        u.GetClassNameW.restype = ctypes.c_int
        u.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        u.GetWindowTextW.restype = ctypes.c_int
        u.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    except Exception:
        pass


_setup_win32_sigs()


def _window_responsive(hwnd, timeout_ms=300):
    """检测目标窗口线程是否在正常处理消息。
    跨进程 SetParent/MoveWindow 是同步调用，若目标进程尚未进入消息循环（例如
    工具刚启动还在初始化）会阻塞我们的 GUI 线程导致界面“未响应”，必须先探测。"""
    if not hwnd:
        return False
    try:
        res = ctypes.c_size_t(0)
        fn = _user32.SendMessageTimeoutW
        fn.restype = ctypes.c_size_t
        fn.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
                       ctypes.c_size_t, ctypes.c_uint, ctypes.c_uint,
                       ctypes.POINTER(ctypes.c_size_t)]
        ok = fn(ctypes.c_void_p(hwnd), 0, 0, 0,
                SMTO_ABORTIFHUNG | SMTO_BLOCK, int(timeout_ms), ctypes.byref(res))
        return bool(ok)
    except Exception:
        return False

def _window_hung(hwnd):
    """非阻塞判断目标窗口所属线程是否已“无响应”（IsHungAppWindow）。
    比 SendMessageTimeout 更快，适合高频轮询时提前过滤，避免对卡住的窗口
    发起同步跨进程调用把本程序也拖死。"""
    try:
        return bool(_user32.IsHungAppWindow(ctypes.c_void_p(hwnd)))
    except Exception:
        return False

GWL_STYLE = -16
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040


def _make_child(hwnd):
    """把窗口样式改为 WS_CHILD（去掉标题栏/边框）并返回新样式"""
    style = _user32.GetWindowLongW(hwnd, GWL_STYLE)
    new_style = ((style & ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME | WS_SYSMENU
                            | WS_MINIMIZEBOX | WS_MAXIMIZEBOX))
                 | WS_CHILD | WS_VISIBLE)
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

def _scrcpy_env():
    """构造 scrcpy 运行环境：把内置 platform-tools 加到 PATH 并设置 ADB，
    保证在未安装 adb 的电脑上预览/录屏也能找到 adb。"""
    env = dict(os.environ)
    env["SDL_RENDER_SCALE_QUALITY"] = "best"
    adb_path = ADB or ""
    adb_dir = os.path.dirname(adb_path) if os.path.isfile(adb_path) else ""
    if adb_dir:
        env["ADB"] = adb_path
        env["PATH"] = adb_dir + os.pathsep + env.get("PATH", "")
    return env

def _desktop_dir():
    """返回当前用户桌面目录（兼容 OneDrive 重定向/非默认位置）"""
    try:
        from PySide6.QtCore import QStandardPaths
        p = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
        if p:
            return p
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")

def adb_cmd(*args, timeout=30):
    return run_quiet([ADB, *args], timeout=timeout)

def _kill_procs_by_name(exe_name, kill_tree=True, root_pid=None):
    """用原生 ToolHelp 快照结束指定进程（及其子进程），不启动 taskkill 子进程，
    启动/关闭时几乎零耗时。失败返回 False。"""
    try:
        import ctypes.wintypes as wt
        k = ctypes.windll.kernel32
        TH32CS_SNAPPROCESS = 0x2
        PROCESS_TERMINATE = 0x0001
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD),
                        ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                        ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                        ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long),
                        ("dwFlags", wt.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

        k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        k.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
        snap = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if not snap or snap == INVALID_HANDLE_VALUE:
            return False
        procs = []
        try:
            pe = PROCESSENTRY32W()
            pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            if k.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(pe)):
                while True:
                    procs.append((pe.th32ProcessID, pe.th32ParentProcessID, pe.szExeFile.lower()))
                    if not k.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(pe)):
                        break
        finally:
            k.CloseHandle(ctypes.c_void_p(snap))

        target = (exe_name or "").lower()
        if root_pid:
            root_pid = int(root_pid)
            # 仅在该 PID 仍对应目标进程时才清理，避免 PID 被系统复用后误杀无关进程；
            # 进程已退出则直接返回（其残留子进程由 Job Object(KILL_ON_CLOSE) 兜底）
            match = [r for r in procs if r[0] == root_pid]
            if (not match) or match[0][2] != target:
                return False
            anchor = {root_pid}
            if kill_tree:
                changed = True
                while changed:
                    changed = False
                    for pid, ppid, _nm in procs:
                        if ppid in anchor and pid not in anchor:
                            anchor.add(pid)
                            changed = True
            pids = set(anchor)
        else:
            pids = set(pid for pid, _ppid, nm in procs if nm == target)
            if kill_tree:
                changed = True
                while changed:
                    changed = False
                    for pid, ppid, _nm in procs:
                        if ppid in pids and pid not in pids:
                            pids.add(pid)
                            changed = True
        k.OpenProcess.restype = wt.HANDLE
        k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        k.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
        for pid in pids:
            try:
                h = k.OpenProcess(PROCESS_TERMINATE, False, pid)
                if h:
                    k.TerminateProcess(h, 0)
                    k.CloseHandle(h)
            except Exception:
                pass
        return True
    except Exception:
        return False

def kill_scrcpy_tree(pid=None):
    """杀掉指定 scrcpy 进程及其子进程；未指定 pid 时才清理全部 scrcpy.exe。"""
    if pid:
        _kill_procs_by_name("scrcpy.exe", kill_tree=True, root_pid=pid)
        return
    if _kill_procs_by_name("scrcpy.exe", kill_tree=True):
        return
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
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
        job = ctypes.windll.kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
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
        handle = getattr(proc, "_handle", None)
        if handle is None:
            handle = getattr(proc, "pid", None)
        ok = kernel32.AssignProcessToJobObject(job, ctypes.c_void_p(int(handle)))
        if not ok:
            try:
                kernel32.CloseHandle(job)
            except Exception:
                pass
            return None
        return job
    except Exception:
        return None


_ipv4_cache = {"ts": 0.0, "ips": []}

def _local_ipv4_list(force=False):
    """返回本机可用 IPv4 地址（用于选择 TFTP 监听地址）。
    带短 TTL 缓存，避免频繁 getaddrinfo 阻塞界面。"""
    now = time.time()
    if not force and _ipv4_cache["ips"] and (now - _ipv4_cache["ts"]) < 5.0:
        return list(_ipv4_cache["ips"])
    ips = []
    try:
        host = socket.gethostname()
        for info in socket.getaddrinfo(host, None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass
    # 通过 UDP connect 探测默认出口 IP（覆盖多网卡/VPN 漏列）
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and ip not in ips and not ip.startswith("127."):
            ips.insert(0, ip)
    except Exception:
        pass
    _ipv4_cache["ts"] = now
    _ipv4_cache["ips"] = list(ips)
    return ips
