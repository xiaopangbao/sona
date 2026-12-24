"""串口终端相关：终端控件、串口读取线程、uboot 发送线程。"""
import threading
import time

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QPlainTextEdit

try:
    import serial
    HAS_SERIAL = True
except Exception:
    HAS_SERIAL = False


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
        self._cur_line = ""       # 本地回显模式下当前输入行（用于命令历史）
        # 本地回显去重：记录本地回显过但设备可能马上回显的字符
        self._echo_pending = ""
        # 标记本地回车已换行，设备回显 \r\n 时不再重复换行
        self._expect_echo_newline = False
        self.setCursorWidth(0)    # 隐藏光标（回显驱动）
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.document().setMaximumBlockCount(20000)
        # 日志终端不需要撤销/重做：关闭 undo 栈，避免持续输出时 QTextDocument
        # 累积撤销命令导致内存持续增长（长期打印日志时的内存泄漏）
        self.document().setUndoRedoEnabled(False)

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
        self._cur_line = ""
        self._ansi_buf = ""

    # ---------- 显示驱动 ----------
    def _append_text(self, s):
        """批量追加可视文本（一次光标操作，避免逐字符操作文档导致高吞吐日志卡顿）"""
        if not s:
            return
        tc = self.textCursor()
        tc.movePosition(QTextCursor.End)
        tc.insertText(s)
        self.setTextCursor(tc)
        parts = s.split("\n")
        if len(parts) > 1:
            self._col = len(parts[-1])
            self._row_start = tc.blockNumber() if self._col > 0 else -1
        else:
            if self._row_start < 0:
                self._row_start = tc.blockNumber()
            self._col += len(s)

    def feed(self, text):
        """喂入一段解码后的文本，动态渲染到屏幕（连续可见字符批量插入）"""
        i = 0
        n = len(text)
        buf = []

        def flush():
            if buf:
                self._append_text("".join(buf))
                buf.clear()

        while i < n:
            ch = text[i]
            if self._ansi_buf:
                b = self._ansi_buf
                if b == "\x1b":
                    if ch == "[":
                        self._ansi_buf = "\x1b["
                    elif ch == "]":
                        self._ansi_buf = "\x1b]"
                    else:
                        self._ansi_buf = ""
                    i += 1
                    continue
                if b == "\x1b[":
                    # CSI：以 0x40~0x7E 结尾
                    if "@" <= ch <= "~":
                        self._ansi_buf = ""
                    i += 1
                    continue
                if b == "\x1b]":
                    # OSC：以 BEL 或 ESC \ 结尾
                    if ch == "\x07":
                        self._ansi_buf = ""
                    elif ch == "\x1b":
                        self._ansi_buf = "\x1b]e"
                    i += 1
                    continue
                if b == "\x1b]e":
                    self._ansi_buf = "" if ch == "\\" else "\x1b]"
                    i += 1
                    continue
                self._ansi_buf = ""
            if ch == "\x1b":
                self._ansi_buf = "\x1b"
                i += 1
                continue
            if ch == "\b":
                flush()
                self._backspace_visible()
                i += 1
                continue
            if ch == "\r":
                # \r\n -> 换行；孤立 \r -> 也视为换行（避免误删已显示内容）
                if self._expect_echo_newline:
                    # 本地回车已换行，跳过设备回显的这个换行，避免产生空行
                    self._expect_echo_newline = False
                else:
                    buf.append("\n")
                self._echo_pending = ""
                if i + 1 < n and text[i + 1] == "\n":
                    i += 1
                i += 1
                continue
            if ch == "\n":
                if self._expect_echo_newline:
                    self._expect_echo_newline = False
                else:
                    buf.append("\n")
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
            buf.append(ch)
            i += 1
        flush()
        if n:
            sb = self.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _append_char(self, ch):
        """在当前编辑行末追加一个可视字符"""
        self._append_text(ch)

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
            # Ctrl+Shift+C：始终复制选中内容到剪贴板（终端习惯）
            if key == Qt.Key_C and (e.modifiers() & Qt.ShiftModifier):
                self.copy()
                return
            # Ctrl+C：有选中文本时复制到剪贴板（Windows 习惯，如复制日志），
            # 没有选中时发送 0x03（中断设备当前命令）
            if key == Qt.Key_C:
                if self.textCursor().hasSelection():
                    self.copy()
                else:
                    self._tx(send, b"\x03")
                return
            ctrl_map = {
                Qt.Key_D: 0x04, Qt.Key_Z: 0x1a,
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
            if self._echo:
                self._backspace_visible()
                if self._cur_line:
                    self._cur_line = self._cur_line[:-1]
            return
        if key == Qt.Key_Enter or key == Qt.Key_Return:
            self._tx(send, b"\r")
            if self._echo:
                # 本地回显换行；并标记已本地换过，避免设备回显 \r\n 时再加一个空行
                self._newline()
                self._expect_echo_newline = True
                if self._cur_line.strip():
                    self.record_command(self._cur_line)
                self._cur_line = ""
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
                self._cur_line += text[0]
                # 记录本地回显的字符，供设备回显去重（限长，避免设备不回显时无限增长）
                self._echo_pending = (self._echo_pending + text[0])[-4096:]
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
        menu.deleteLater()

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
            self._cur_line = ""
        else:
            # 单行：直接发送（不带回车，便于继续编辑）
            self._tx(send, text.encode("utf-8", errors="replace"))
            if self._echo:
                for ch in text:
                    self._append_char(ch)
                self._cur_line += text

    def _row_for_echo(self, line):
        """本地回显模式下，把粘贴的一行动态显示"""
        if line:
            self._append_text(line)
        self._newline()

    def _hist_nav(self, step):
        """本地历史命令导航（仅本地回显模式下有意义）。step=+1 上翻更旧，-1 下翻更新"""
        if not self._history or not self._echo:
            return
        n = len(self._history)
        if self._hist_i < 0 or self._hist_i > n:
            self._hist_i = n
        self._hist_i = max(0, min(n, self._hist_i - step))
        cur = self._history[self._hist_i] if self._hist_i < n else ""
        # 覆盖当前命令行
        self._reset_current_line()
        self._cur_line = ""
        for c in cur:
            self._append_char(c)
            self._cur_line += c
            self._tx(self._send_cb, c.encode("utf-8", errors="replace"))

    def record_command(self, text):
        """记录一条已发送命令（用于历史，限长）"""
        if text and (not self._history or self._history[-1] != text):
            self._history.append(text)
            if len(self._history) > 500:
                del self._history[:-500]
        self._hist_i = -1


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
        self._lock = threading.Lock()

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
        with self._lock:
            if self._ser and self._ser.is_open:
                try:
                    self._ser.write(data)
                except Exception:
                    pass

    def close_port(self):
        self._running = False
        with self._lock:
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
