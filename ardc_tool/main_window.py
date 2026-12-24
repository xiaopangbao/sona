"""主窗口：四个页面（预览、日志打印、TFTP、日志解析）的界面与交互逻辑。"""
import codecs
import ctypes
import ipaddress
import os
import subprocess
import sys
import threading
import time
from datetime import datetime

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)

try:
    import serial
except Exception:
    serial = None

from core import DeviceManager, DeviceMonitor, TaskRunner, _MainThreadCaller
from dialogs import InstallPathDialog
from embeds import PreviewFullscreenWindow, ScrcpyEmbed, ToolEmbed
from serial_console import HAS_SERIAL, SerialReader, TerminalWidget, UbootSender
from tftp_server import TftpServerThread, _get_tftpy
from winutil import (
    CREATE_NO_WINDOW, SCRCPY, _assign_job_kill_on_close, _desktop_dir,
    _local_ipv4_list, _make_child, _scrcpy_env, _user32, _window_hung,
    kill_scrcpy_tree,
)


class MainWindow(QMainWindow):
    # 客户端日志下载可选 App：(显示名, 设备日志目录, 桌面保存文件夹)
    CLIENT_LOG_APPS = (
        ("微影鱼探app",
         "/storage/emulated/0/Android/data/com.hikvision.hikmicromultiaSonar/files/logs/",
         "微影鱼探app日志"),
        ("hikchart",
         "/storage/emulated/0/Android/data/com.hikvision.hikmicromultiaSonarOverSea/files/logs/",
         "hikchart日志"),
    )

    def __init__(self):
        super().__init__()
        self.setWindowTitle("设备控制台2.0")
        self._closing = False
        self._embedded_once = False
        self._resize_timer = None
        self._resize_tick = 0
        # 录屏 / 全屏预览状态
        self._recording = False
        self._record_path = None
        self._fullscreen_win = None
        # 独立录制进程（第二个 scrcpy），不影响预览进程
        self._recorder_proc = None
        self._recorder_job = None
        self._recorder_title = None
        # 日志解析工具（mars_xlog_decoder_gui.exe）嵌入
        self._decoder = ToolEmbed()
        self._decode_timer = None
        self._decode_resize_pending = False
        self._decode_embedded = False
        self._decode_need_jiggle = False
        self._decode_user_stopped = False
        # 后台线程回主线程调用器
        self._defer = _MainThreadCaller(self)
        # 串口解码：按编码保持增量解码器，避免多字节中文跨分块被截断乱码
        self._dec_decoder = None
        self._dec_dec_key = None
        # 配置网路的记忆值（serverip / ipaddr / gatewayip），从本地文件加载，重启后保留；
        # 必须在 _build_ui() 之前加载，TFTP 页才能据此预选监听地址
        self._net_config = self._load_net_config()
        # 运行日志下载命令（可在弹窗修改并记忆）
        self._log_print_cmds = self._load_log_cmds()
        self._build_ui()
        # 构建完界面后再按屏幕可用区域设定窗口大小（此时 minimumSizeHint 才准确）
        self._init_window_size()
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
        self._eu_pending_line = None
        self._eu_delay_timer = None
        self._eu_cancel_timer = None
        # TFTP 服务器状态
        self._tftp = None
        self._tftp_fw_checked_ports = set()
        # scrcpy 启动失败退避
        self._preview_next_start = 0.0
        self._preview_fail_count = 0
        # 定时检查 scrcpy 窗口并同步尺寸
        self._embed_timer = QTimer(self)
        self._embed_timer.timeout.connect(self._tick_embed)
        self._embed_timer.start(300)

        # 默认进入"设备-日志打印"页，串口自动打开
        QTimer.singleShot(300, self._auto_open_log)
        # 说明：日志解析工具改为「首次切到对应页面时再启动」，
        # 不在启动阶段后台拉起重度进程（Flutter），让软件打开更快、更轻。

    def _init_window_size(self):
        """按屏幕可用区域设置初始窗口大小并居中，避免小屏/高缩放下窗口溢出导致显示不全"""
        try:
            scr = None
            try:
                app = QApplication.instance()
                scr = app.primaryScreen() if app is not None else None
            except Exception:
                scr = None
            if scr is not None:
                avail = scr.availableGeometry()
                # 不设硬性下限，确保窗口永远不超过屏幕可用区域（适配小屏/高 DPI 缩放）
                w = min(1280, max(480, avail.width() - 40))
                h = min(800, max(360, avail.height() - 40))
                # 若布局最小尺寸比屏幕更大，则放弃居中改为贴屏幕左上角（避免被裁）
                mw = max(w, self.minimumSizeHint().width())
                mh = max(h, self.minimumSizeHint().height())
                if mw > avail.width() or mh > avail.height():
                    w = min(mw, avail.width())
                    h = min(mh, avail.height())
                    self.resize(w, h)
                    self.move(avail.x(), avail.y())
                else:
                    self.resize(w, h)
                    self.move(avail.x() + (avail.width() - w) // 2,
                              avail.y() + (avail.height() - h) // 2)
            else:
                self.resize(1280, 800)
        except Exception:
            self.resize(1280, 800)

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_win_fitted", False):
            self._win_fitted = True
            try:
                scr = QApplication.instance().primaryScreen()
                avail = scr.availableGeometry()
                # 若窗口超出可用区域（高缩放/小屏），收敛到屏幕内
                g = self.frameGeometry()
                outside = (g.right() > avail.right() + 1 or g.bottom() > avail.bottom() + 1
                           or g.left() < avail.left() - 1 or g.top() < avail.top() - 1)
                if outside:
                    w = min(self.width(), avail.width() - 20)
                    h = min(self.height(), avail.height() - 20)
                    self.resize(w, h)
                    self.move(avail.x() + (avail.width() - w) // 2,
                              avail.y() + (avail.height() - h) // 2)
            except Exception:
                pass

    def _auto_open_log(self):
        self._switch_page(1)
        if getattr(self, "_serial", None):
            return
        # 只在“上次成功使用过的端口”仍然存在时才自动打开，避免误开 COM1 占位口
        saved = self._load_serial_cfg()
        port = (saved or {}).get("port")
        baud = (saved or {}).get("baud")
        items = [self.comb_port.itemText(i) for i in range(self.comb_port.count())]
        real_count = getattr(self, "_serial_real_count", 0)
        if port and real_count > 0 and port in items:
            if baud:
                self.comb_baud.setCurrentText(str(baud))
            self.comb_port.setCurrentText(port)
            self._serial_open()
        else:
            self.lbl_serial_status.setText("请选择串口")
            self.lbl_serial_status.setStyleSheet("color:#f9e2af; font-weight:bold;")
            try:
                self.log_view.feed("\r\n-- 未自动打开串口：请选择端口后点击『打开串口』 --\r\n")
            except Exception:
                pass
            self.log_view.setFocus()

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
        title = QLabel("设备控制台2.0")
        title.setObjectName("Title")
        nav.addWidget(title)
        nav.addStretch()
        self.nav_btn_preview = QPushButton("设备-预览界面")
        self.nav_btn_preview.setObjectName("NavBtn")
        self.nav_btn_preview.setProperty("active", "true")
        self.nav_btn_log = QPushButton("设备-日志打印")
        self.nav_btn_log.setObjectName("NavBtn")
        self.nav_btn_log.setProperty("active", "false")
        self.nav_btn_tftp = QPushButton("固件-TFTP传输")
        self.nav_btn_tftp.setObjectName("NavBtn")
        self.nav_btn_tftp.setProperty("active", "false")
        self.nav_btn_decode = QPushButton("日志-解析")
        self.nav_btn_decode.setObjectName("NavBtn")
        self.nav_btn_decode.setProperty("active", "false")
        nav.addWidget(self.nav_btn_preview)
        nav.addWidget(self.nav_btn_log)
        nav.addWidget(self.nav_btn_tftp)
        nav.addWidget(self.nav_btn_decode)
        # 连接状态：放到“日志-解析”旁边，与导航按钮同一排
        self.status_label = QLabel("● 未连接")
        self.status_label.setObjectName("StatusText")
        self.status_label.setProperty("class", "off")
        self.status_label.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
        nav.addSpacing(10)
        nav.addWidget(self.status_label)
        outer.addLayout(nav)

        # 页面堆栈
        self.stack = QStackedWidget()
        self.page_preview = self._build_preview_page()
        self.page_log = self._build_log_page()
        self.page_tftp = self._build_tftp_page()
        self.page_decode = self._build_decode_page()
        self.stack.addWidget(self.page_preview)
        self.stack.addWidget(self.page_log)
        self.stack.addWidget(self.page_tftp)
        self.stack.addWidget(self.page_decode)
        outer.addWidget(self.stack, stretch=1)

        self.nav_btn_preview.clicked.connect(lambda: self._switch_page(0))
        self.nav_btn_log.clicked.connect(lambda: self._switch_page(1))
        self.nav_btn_tftp.clicked.connect(lambda: self._switch_page(2))
        self.nav_btn_decode.clicked.connect(lambda: self._switch_page(3))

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
        self.preview_container.setMinimumHeight(200)
        # 监听预览容器本身的尺寸变化，实时同步嵌入窗口（比只看主窗口 resize 更准）
        self.preview_container.installEventFilter(self)
        self.preview_placeholder = QLabel("正在启动 30fps 实时预览...\n(未连接或正在初始化)")
        self.preview_placeholder.setAlignment(Qt.AlignCenter)
        ph_layout = QVBoxLayout(self.preview_container)
        ph_layout.setContentsMargins(0, 0, 0, 0)
        ph_layout.addWidget(self.preview_placeholder)
        card_layout.addWidget(self.preview_container)
        lay.addWidget(card, stretch=10)

        # 录制状态提示行
        ctrl = QHBoxLayout()
        ctrl.setSpacing(8)
        self.lbl_record_state = QLabel("")
        self.lbl_record_state.setStyleSheet("color:#f9e2af; font-size:12px;")
        ctrl.addWidget(self.lbl_record_state)
        ctrl.addStretch()
        lay.addLayout(ctrl)

        # 按钮行：一键安装 / 客户端日志下载 / 屏幕日志下载 / 录屏 / 全屏预览
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_install = QPushButton("📲 一键安装")
        self.btn_install.setObjectName("BtnInstall")
        self.btn_dl_logs = QPushButton("📥 客户端日志下载")
        self.btn_dl_logs.setObjectName("BtnDlLogs")
        self.btn_dl_screen_logs = QPushButton("📥 屏幕日志下载")
        self.btn_dl_screen_logs.setObjectName("BtnDlLogs")
        self.btn_record = QPushButton("● 开始录屏")
        self.btn_record.setObjectName("BtnDown")
        self.btn_fullscreen = QPushButton("⛶ 全屏预览")
        self.btn_fullscreen.setObjectName("BtnDlLogs")
        for b in (self.btn_install, self.btn_dl_logs, self.btn_dl_screen_logs,
                  self.btn_record, self.btn_fullscreen):
            b.setMinimumHeight(38)
            btn_row.addWidget(b)
        self.btn_install.setEnabled(False)
        self.btn_dl_logs.setEnabled(False)
        self.btn_dl_screen_logs.setEnabled(False)
        lay.addLayout(btn_row)

        # 宏命令行（一键安装下一排）：宏命令在左，宏管理在最右
        macro_mgr_row = QHBoxLayout()
        macro_mgr_row.setSpacing(6)
        plbl = QLabel("宏命令:")
        plbl.setObjectName("DevLabel")
        macro_mgr_row.addWidget(plbl)
        self.preview_macro_widget = QWidget()
        self.preview_macro_layout = QHBoxLayout(self.preview_macro_widget)
        self.preview_macro_layout.setContentsMargins(0, 0, 0, 0)
        self.preview_macro_layout.setSpacing(6)
        macro_mgr_row.addWidget(self.preview_macro_widget)
        macro_mgr_row.addStretch()
        self.btn_preview_macro_mgr = QPushButton("宏管理")
        self.btn_preview_macro_mgr.setObjectName("BtnUp")
        self.btn_preview_macro_mgr.setMinimumHeight(32)
        self.btn_preview_macro_mgr.setMaximumWidth(100)
        self.btn_preview_macro_mgr.clicked.connect(self._open_macro_manager)
        macro_mgr_row.addWidget(self.btn_preview_macro_mgr)
        lay.addLayout(macro_mgr_row)

        # 进度条：空闲时隐藏（避免界面下方出现一条黑线），执行任务时才显示
        self.progress = QProgressBar()
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        lay.addWidget(self.progress)

        self.btn_install.clicked.connect(self.on_install)
        self.btn_dl_logs.clicked.connect(self.on_download_logs)
        self.btn_dl_screen_logs.clicked.connect(self.on_download_screen_logs)
        self.btn_record.clicked.connect(self._toggle_record)
        self.btn_fullscreen.clicked.connect(self._enter_preview_fullscreen)

        return page

    def _build_log_page(self):
        """设备-日志打印页：MobaXterm 风格串口命令行终端"""
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(6)

        # ---- 顶栏：串口会话工具栏 ----
        top = QFrame()
        top.setStyleSheet("QFrame { background-color:#181825; border:1px solid #313244; border-radius:8px; }")
        top_lay = QHBoxLayout(top)
        top_lay.setContentsMargins(10, 6, 10, 6)
        top_lay.setSpacing(8)

        title = QLabel("🔌 Serial")
        title.setStyleSheet("color:#cdd6f4; font-weight:bold; font-size:13px;")
        top_lay.addWidget(title)

        top_lay.addWidget(QLabel("端口:"))
        self.comb_port = QComboBox()
        # 延迟到窗口显示后再枚举串口（枚举 COM 口稍慢），让窗口更快出现
        QTimer.singleShot(0, self._load_serial_ports)
        self.comb_port.setMinimumWidth(76)
        self.comb_port.setStyleSheet(
            "QComboBox{background:#313244;color:#cdd6f4;border:1px solid #45475a;"
            "border-radius:6px;padding:4px 8px;} QComboBox:hover{border-color:#89b4fa;}"
            "QComboBox QAbstractItemView{background:#1e1e2e;color:#cdd6f4;border:1px solid #45475a;"
            "selection-background-color:#89b4fa;selection-color:#1e1e2e;}")
        top_lay.addWidget(self.comb_port)
        self.btn_serial_refresh = QPushButton("刷新")
        self.btn_serial_refresh.setObjectName("BtnShot")
        self.btn_serial_refresh.setMinimumHeight(30)
        self.btn_serial_refresh.clicked.connect(self._refresh_serial_ports)
        top_lay.addWidget(self.btn_serial_refresh)

        top_lay.addWidget(QLabel("波特率:"))
        self.comb_baud = QComboBox()
        self.comb_baud.addItems(["9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600"])
        self.comb_baud.setCurrentText("115200")
        self.comb_baud.setMinimumWidth(72)
        self.comb_baud.setStyleSheet(self.comb_port.styleSheet())
        top_lay.addWidget(self.comb_baud)

        top_lay.addWidget(QLabel("编码:"))
        self.comb_encoding = QComboBox()
        self.comb_encoding.addItems(["GBK", "UTF-8", "ASCII", "HEX"])
        self.comb_encoding.setCurrentText("GBK")
        self.comb_encoding.setMinimumWidth(64)
        self.comb_encoding.setStyleSheet(self.comb_port.styleSheet())
        self.comb_encoding.currentTextChanged.connect(self._reset_decoder)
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
            "QFrame { background-color:#11111b; border:1px solid #313244;"
            " border-radius:8px; }")
        term_lay = QVBoxLayout(term_shell)
        term_lay.setContentsMargins(2, 2, 2, 2)
        self.log_view = TerminalWidget()
        self.log_view.setStyleSheet(
            "QPlainTextEdit { background-color:#11111b; color:#cdd6f4;"
            " font-family:'Consolas','Lucida Console','Courier New'; font-size:13px;"
            " border:none; selection-background-color:#45475a; selection-color:#cdd6f4; }")
        self.log_view.set_send_cb(self._serial_raw_write)
        term_lay.addWidget(self.log_view)
        lay.addWidget(term_shell, stretch=1)

        # ---- 底部工具条：本地回显 + 快捷命令（多行网格，避免拥挤）----
        bottom = QFrame()
        bottom.setStyleSheet("QFrame { background-color:#181825; border:1px solid #313244; border-radius:8px; }")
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

        # 宏命令栏：动态显示各宏按钮（点击即发送）+ 宏管理
        macro_row = QHBoxLayout()
        macro_row.setSpacing(6)
        lbl_macro = QLabel("宏命令:")
        lbl_macro.setObjectName("DevLabel")
        macro_row.addWidget(lbl_macro)
        self.macro_btns_widget = QWidget()
        self.macro_btns_layout = QHBoxLayout(self.macro_btns_widget)
        self.macro_btns_layout.setContentsMargins(0, 0, 0, 0)
        self.macro_btns_layout.setSpacing(6)
        macro_row.addWidget(self.macro_btns_widget)
        macro_row.addStretch()
        self.btn_macro_mgr = self._mk_btn("宏管理", "BtnUp")
        self.btn_macro_mgr.setMinimumHeight(30)
        self.btn_macro_mgr.clicked.connect(self._open_macro_manager)
        macro_row.addWidget(self.btn_macro_mgr)
        b_lay.addLayout(macro_row)

        # 命令按钮网格（一行 4 个）
        grid = QGridLayout()
        grid.setSpacing(6)
        for col in range(4):
            grid.setColumnStretch(col, 1)

        self.btn_eu = self._mk_btn("欧盟法案", "BtnUp")
        self.btn_debug = self._mk_btn("进入 debug 模式", "BtnInstall")
        self.btn_uboot = self._mk_btn("进入 uboot 模式", "BtnRec")
        self.btn_network = self._mk_btn("配置网路", "BtnUp")
        # 常用命令：外观与其他命令按钮一致，点击弹窗选择（清屏 / prtHardInfo / ls / ifconfig）
        self.btn_common_cmd = self._mk_btn("常用命令", "BtnUp")
        self.btn_upgrade = self._mk_btn("升级", "BtnInstall")
        self.btn_show_log = self._mk_btn("显示日志下载", "BtnDlLogs")
        self.btn_run_log = self._mk_btn("运行日志下载", "BtnUp")

        btns = [
            self.btn_eu, self.btn_debug, self.btn_uboot, self.btn_network,
            self.btn_common_cmd, self.btn_upgrade, self.btn_show_log, self.btn_run_log,
        ]
        for i, btn in enumerate(btns):
            btn.setMinimumHeight(32)
            # 按钮宽度自适应，但设上限，窗口变窄时可压缩；悬停显示完整文字
            btn.setToolTip(btn.text())
            btn.setMinimumWidth(min(btn.sizeHint().width() + 16, 104))
            btn.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            grid.addWidget(btn, i // 4, i % 4)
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
        self.btn_upgrade.clicked.connect(self._open_upgrade_dialog)
        self.btn_network.clicked.connect(self._config_network)
        self.btn_common_cmd.clicked.connect(self._open_common_cmd_dialog)
        self.btn_show_log.clicked.connect(self._save_log_display)
        self.btn_run_log.clicked.connect(self._run_log_print_cmds)

        self._rebuild_macro_buttons()
        return page

    @staticmethod
    def _mk_btn(text, objname):
        """创建快捷命令按钮（外观统一）"""
        btn = QPushButton(text)
        btn.setObjectName(objname)
        return btn

    def _open_common_cmd_dialog(self):
        """常用命令：弹窗选择要输入的命令（清屏 / prtHardInfo / ls / ifconfig），点中即下发"""
        dlg = QDialog(self)
        dlg.setWindowTitle("常用命令")
        dlg.setMinimumWidth(400)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        title = QLabel("请选择要输入的命令")
        title.setStyleSheet("color:#94e2d5; font-size:15px; font-weight:bold;")
        lay.addWidget(title)
        tip = QLabel("点击后直接下发到串口（清屏仅清空本地终端显示）。")
        tip.setStyleSheet("color:#a6adc8; font-size:12px;")
        lay.addWidget(tip)
        items = (
            ("清屏", self.log_view.clear_terminal),
            ("prtHardInfo", self._send_prthd),
            ("ls", lambda: self._send_simple_cmd("ls")),
            ("ifconfig", lambda: self._send_simple_cmd("ifconfig")),
        )
        for label, handler in items:
            b = QPushButton(label)
            b.setObjectName("BtnDlLogs")
            b.setMinimumHeight(40)
            b.clicked.connect(
                lambda checked=False, h=handler: (dlg.accept(), h()))
            lay.addWidget(b)
        btns = QHBoxLayout()
        btns.addStretch()
        b_cancel = QPushButton("取消")
        b_cancel.setObjectName("BtnShot")
        b_cancel.clicked.connect(dlg.reject)
        btns.addWidget(b_cancel)
        lay.addLayout(btns)
        dlg.exec()
        dlg.deleteLater()

    def _save_log_display(self):
        """显示日志下载：把当前终端日志全部内容另存为文件（弹出保存路径）"""
        try:
            text = self.log_view.toPlainText()
        except Exception:
            text = ""
        desktop = _desktop_dir()
        default = os.path.join(
            desktop, "设备日志下载_%s.txt" % datetime.now().strftime("%Y%m%d_%H%M%S"))
        path, _ = QFileDialog.getSaveFileName(
            self, "保存日志下载内容", default,
            "文本文件 (*.txt *.log);;所有文件 (*.*)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8", errors="replace") as f:
                f.write(text)
        except Exception as e:
            QMessageBox.warning(self, "保存失败", str(e))
            return
        try:
            self._status.showMessage("日志已保存：%s" % path)
        except Exception:
            pass

    def _log_cmds_path(self):
        return os.path.join(os.path.expanduser("~"), ".device_console_logcmds.json")

    def _load_log_cmds(self):
        default = [
            "cd /mnt/mmc01",
            "ifconfig eth0 10.18.139.250 netmask 255.255.255.0",
            "tar -cvf log.tar *.log",
            "tftp -pl log.tar 10.18.139.29",
        ]
        try:
            import json
            with open(self._log_cmds_path(), "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, list):
                out = [str(x) for x in d if str(x).strip()]
                if out:
                    return out
        except Exception:
            pass
        return default

    def _save_log_cmds(self, cmds):
        try:
            import json
            with open(self._log_cmds_path(), "w", encoding="utf-8") as f:
                json.dump([str(x) for x in cmds], f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _run_log_print_cmds(self):
        """运行日志下载：先弹窗确认/修改命令（同配置网络），再依次下发到串口"""
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        cmds = list(getattr(self, "_log_print_cmds", []))
        current_text = (
            "当前运行日志下载命令：\n\n"
            + "\n".join("%d. %s" % (i + 1, c) for i, c in enumerate(cmds))
            + "\n\n是否需要修改？"
        )
        ret = QMessageBox.question(
            self, "运行日志下载", current_text,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ret == QMessageBox.Yes:
            new_cmds = self._log_print_cmds_dialog(cmds)
            if new_cmds is None:
                return  # 用户取消
            cmds = new_cmds
            self._log_print_cmds = new_cmds  # 记忆修改后的值
            self._save_log_cmds(new_cmds)
        cmds = [c.strip() for c in cmds if c.strip()]
        if not cmds:
            QMessageBox.warning(self, "提示", "没有可执行的命令")
            return
        # tftp 上传目标应指向本机（推荐 serverip）；若命令里的 IP 不是本机地址则自动纠正
        try:
            rec_ip = self._recommended_server_ip()
            locals_ = set(_local_ipv4_list())
            if rec_ip:
                fixed = []
                for c in cmds:
                    if c.lower().startswith("tftp"):
                        toks = c.split()
                        if toks and toks[-1] not in locals_:
                            try:
                                ipaddress.ip_address(toks[-1])
                                is_ip = True
                            except Exception:
                                is_ip = False
                            if is_ip:
                                toks[-1] = rec_ip
                                c = " ".join(toks)
                    fixed.append(c)
                cmds = fixed
        except Exception:
            pass

        def send(i=0):
            if i >= len(cmds):
                try:
                    self._status.showMessage(
                        "运行日志下载：命令已全部发送（tftp 上传需先在 TFTP 页启动服务）")
                except Exception:
                    pass
                return
            cmd = cmds[i]
            try:
                self._serial_raw_write(cmd.encode("utf-8", errors="replace") + b"\r")
                self.log_view.feed(cmd + "\r\n")
            except Exception as e:
                QMessageBox.warning(self, "错误", "发送失败：%s" % e)
                return
            QTimer.singleShot(250, lambda: send(i + 1))

        send(0)

    def _log_print_cmds_dialog(self, cmds):
        """弹窗编辑运行日志下载命令（类似网络配置弹窗），取消返回 None"""
        dlg = QDialog(self)
        dlg.setWindowTitle("修改运行日志下载命令")
        dlg.setMinimumWidth(600)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)
        tip = QLabel("修改后自动记住；留空的行会被跳过。")
        tip.setStyleSheet("color:#a6adc8; font-size:12px;")
        lay.addWidget(tip)
        items = list(cmds) if cmds else [""]
        while len(items) < 4:
            items.append("")
        edits = []
        for i, c in enumerate(items):
            row = QHBoxLayout()
            lbl = QLabel("命令%d:" % (i + 1))
            lbl.setFixedWidth(64)
            row.addWidget(lbl)
            ed = QLineEdit(c)
            ed.setPlaceholderText("输入命令（留空则跳过）")
            row.addWidget(ed, 1)
            edits.append(ed)
            lay.addLayout(row)
        btns = QHBoxLayout()
        b_ok = QPushButton("确定")
        b_ok.setObjectName("BtnUp")
        b_cancel = QPushButton("取消")
        b_cancel.setObjectName("BtnShot")
        btns.addStretch()
        btns.addWidget(b_ok)
        btns.addWidget(b_cancel)
        lay.addLayout(btns)
        result = []

        def on_ok():
            vals = [ed.text().strip() for ed in edits]
            if not any(vals):
                QMessageBox.warning(dlg, "提示", "至少填写一条命令")
                return
            result[:] = vals
            dlg.accept()

        b_ok.clicked.connect(on_ok)
        b_cancel.clicked.connect(dlg.reject)
        accepted = (dlg.exec() == QDialog.Accepted)
        dlg.deleteLater()
        return list(result) if accepted else None

    # ---------- 宏命令 ----------
    def _macros_path(self):
        return os.path.join(os.path.expanduser("~"), ".device_console_macros.json")

    def _load_macros(self):
        try:
            import json
            with open(self._macros_path(), "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, list):
                out = []
                for x in d:
                    if isinstance(x, dict) and x.get("name") and x.get("cmd"):
                        out.append({"name": str(x["name"]), "cmd": str(x["cmd"])})
                return out
        except Exception:
            pass
        return []

    def _save_macros(self, macros):
        try:
            import json
            with open(self._macros_path(), "w", encoding="utf-8") as f:
                json.dump(macros, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _rebuild_macro_buttons(self):
        macros = self._load_macros()
        layouts = [getattr(self, "macro_btns_layout", None),
                   getattr(self, "preview_macro_layout", None)]
        for layout in layouts:
            if layout is None:
                continue
            while layout.count():
                item = layout.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()
            for m in macros:
                btn = QPushButton(m.get("name") or "宏")
                btn.setObjectName("BtnShot")
                btn.setMinimumHeight(30)
                btn.setToolTip((m.get("cmd") or "")[:400])
                btn.clicked.connect(lambda checked=False, mm=dict(m): self._run_macro(mm))
                layout.addWidget(btn)

    def _run_macro(self, macro):
        """执行宏：把命令文本按行拆分后逐条发送到串口/终端"""
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        text = (macro or {}).get("cmd") or ""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        if not lines:
            return

        def send(i=0):
            if i >= len(lines):
                try:
                    self._status.showMessage(
                        "宏[%s] 已发送 %d 条命令" % ((macro or {}).get("name", ""), len(lines)))
                except Exception:
                    pass
                return
            cmd = lines[i]
            try:
                self._serial_raw_write(cmd.encode("utf-8", errors="replace") + b"\r")
                self.log_view.feed(cmd + "\r\n")
            except Exception as e:
                QMessageBox.warning(self, "错误", "发送失败：%s" % e)
                return
            QTimer.singleShot(200, lambda: send(i + 1))

        send(0)

    def _macro_edit_dialog(self, existing=None):
        dlg = QDialog(self)
        dlg.setWindowTitle("编辑宏命令" if existing else "新增宏命令")
        dlg.setMinimumWidth(520)
        dlg.setMinimumHeight(320)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.addWidget(QLabel("名称:"))
        ed_name = QLineEdit((existing or {}).get("name", ""))
        ed_name.setPlaceholderText("如：进入uboot / 采集日志")
        row.addWidget(ed_name, 1)
        lay.addLayout(row)
        lay.addWidget(QLabel("命令（可直接 Ctrl+V 粘贴多行，每行一条）:"))
        ed_cmd = QPlainTextEdit((existing or {}).get("cmd", ""))
        ed_cmd.setPlaceholderText("直接粘贴命令，例如：\ncd /mnt/mmc01\nls")
        lay.addWidget(ed_cmd, 1)
        btns = QHBoxLayout()
        btns.addStretch()
        b_ok = QPushButton("保存")
        b_ok.setObjectName("BtnInstall")
        b_cancel = QPushButton("取消")
        btns.addWidget(b_ok)
        btns.addWidget(b_cancel)
        lay.addLayout(btns)
        res = {}

        def on_ok():
            name = ed_name.text().strip()
            cmd = ed_cmd.toPlainText().strip()
            if not name:
                QMessageBox.warning(dlg, "提示", "请填写宏名称")
                return
            if not cmd:
                QMessageBox.warning(dlg, "提示", "请粘贴/填写命令")
                return
            res.update({"name": name, "cmd": cmd})
            dlg.accept()

        b_ok.clicked.connect(on_ok)
        b_cancel.clicked.connect(dlg.reject)
        ok = (dlg.exec() == QDialog.Accepted and bool(res))
        dlg.deleteLater()
        return dict(res) if ok else None

    def _open_macro_manager(self):
        macros = self._load_macros()
        dlg = QDialog(self)
        dlg.setWindowTitle("宏命令管理")
        dlg.setMinimumWidth(560)
        dlg.setMinimumHeight(380)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(8)
        tip = QLabel("双击宏可执行；可用新增/编辑/删除维护。命令支持一次粘贴多行（每行一条）。")
        tip.setStyleSheet("color:#a6adc8;")
        lay.addWidget(tip)
        lst = QListWidget()
        lay.addWidget(lst, 1)

        def refresh():
            lst.clear()
            for m in macros:
                first = (m.get("cmd") or "").splitlines()
                preview = first[0] if first else ""
                lst.addItem("%s    —  %s" % (m.get("name", ""), preview))

        refresh()
        btns = QHBoxLayout()
        b_run = QPushButton("执行")
        b_run.setObjectName("BtnInstall")
        b_add = QPushButton("新增")
        b_add.setObjectName("BtnUp")
        b_edit = QPushButton("编辑")
        b_del = QPushButton("删除")
        b_del.setObjectName("BtnDown")
        b_close = QPushButton("关闭")
        for b in (b_run, b_add, b_edit, b_del, b_close):
            btns.addWidget(b)
        lay.addLayout(btns)

        def sel_idx():
            r = lst.currentRow()
            return r if 0 <= r < len(macros) else -1

        def do_run():
            i = sel_idx()
            if i < 0:
                return
            m = macros[i]
            dlg.accept()
            self._run_macro(m)

        def do_add():
            m = self._macro_edit_dialog(None)
            if m:
                macros.append(m)
                self._save_macros(macros)
                refresh()
                self._rebuild_macro_buttons()

        def do_edit():
            i = sel_idx()
            if i < 0:
                return
            m = self._macro_edit_dialog(macros[i])
            if m:
                macros[i] = m
                self._save_macros(macros)
                refresh()
                self._rebuild_macro_buttons()

        def do_del():
            i = sel_idx()
            if i < 0:
                return
            ret = QMessageBox.question(
                dlg, "删除宏", "确定删除宏“%s”吗？" % macros[i].get("name", ""),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret == QMessageBox.Yes:
                macros.pop(i)
                self._save_macros(macros)
                refresh()
                self._rebuild_macro_buttons()

        b_run.clicked.connect(do_run)
        b_add.clicked.connect(do_add)
        b_edit.clicked.connect(do_edit)
        b_del.clicked.connect(do_del)
        b_close.clicked.connect(dlg.reject)
        lst.itemDoubleClicked.connect(lambda _it: do_run())
        dlg.exec()
        dlg.deleteLater()
        self._rebuild_macro_buttons()

    def _serial_cfg_path(self):
        return os.path.join(os.path.expanduser("~"), ".device_console_serial.json")

    def _load_serial_cfg(self):
        try:
            import json
            with open(self._serial_cfg_path(), "r", encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _save_serial_cfg(self, port, baud):
        try:
            import json
            with open(self._serial_cfg_path(), "w", encoding="utf-8") as f:
                json.dump({"port": port, "baud": str(baud)}, f, ensure_ascii=False)
        except Exception:
            pass

    def _load_serial_ports(self, select=None):
        """刷新端口列表；尽量保留当前/指定选择。列表为空时保留 COM1 占位。"""
        cur = select
        if cur is None:
            try:
                cur = self.comb_port.currentText().strip()
            except Exception:
                cur = ""
        self.comb_port.clear()
        devices = []
        if HAS_SERIAL:
            try:
                import serial.tools.list_ports
                devices = sorted({p.device for p in serial.tools.list_ports.comports()})
            except Exception:
                devices = []
        for d in devices:
            self.comb_port.addItem(d)
        if devices:
            # 优先恢复上次选择，其次记住的端口
            want = cur or (self._load_serial_cfg().get("port") or "")
            if want and want in devices:
                self.comb_port.setCurrentText(want)
        else:
            # 兜底：至少保留常见 COM1（仅作占位，不再自动打开）
            self.comb_port.addItem("COM1")
        self._serial_real_count = len(devices)

    def _refresh_serial_ports(self):
        self._load_serial_ports()
        n = getattr(self, "_serial_real_count", 0)
        if n == 0:
            self.lbl_serial_status.setText("未检测到串口")
            self.lbl_serial_status.setStyleSheet("color:#f38ba8; font-weight:bold;")
        try:
            self._status.showMessage("串口已刷新（检测到 %d 个）" % n)
        except Exception:
            pass

    # ---------- 固件传输（TFTP） ----------
    def _build_tftp_page(self):
        """固件传输（TFTP）页：PC 作为 TFTP 服务器，支持设备下载/上传双向"""
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(8)

        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 12, 12, 12)
        cl.setSpacing(8)

        desktop = _desktop_dir()
        # 下载目录（设备从 PC 拉取）
        row1 = QHBoxLayout()
        row1.setSpacing(6)
        row1.addWidget(QLabel("下载目录(设备←PC):"))
        self.tftp_dl_dir = QLineEdit(desktop)
        row1.addWidget(self.tftp_dl_dir, 1)
        b1 = QPushButton("浏览")
        b1.setMaximumWidth(64)
        b1.clicked.connect(self._tftp_browse_dl)
        row1.addWidget(b1)
        cl.addLayout(row1)

        # 上传目录（设备传到 PC）
        row2 = QHBoxLayout()
        row2.setSpacing(6)
        row2.addWidget(QLabel("上传目录(设备→PC):"))
        self.tftp_ul_dir = QLineEdit(os.path.join(desktop, "TFTP接收"))
        row2.addWidget(self.tftp_ul_dir, 1)
        b2 = QPushButton("浏览")
        b2.setMaximumWidth(64)
        b2.clicked.connect(self._tftp_browse_ul)
        row2.addWidget(b2)
        cl.addLayout(row2)

        # 监听地址 + 端口
        row3 = QHBoxLayout()
        row3.setSpacing(6)
        row3.addWidget(QLabel("监听地址:"))
        self.tftp_ip = QComboBox()
        self.tftp_ip.addItem("0.0.0.0 (全部网卡)", "")
        # 延迟到显示后再探测本机 IP（getaddrinfo 稍慢），避免拖慢启动
        QTimer.singleShot(0, self._tftp_fill_ips)
        row3.addWidget(self.tftp_ip, 1)
        row3.addWidget(QLabel("端口:"))
        self.tftp_port = QLineEdit("69")
        self.tftp_port.setMaximumWidth(80)
        row3.addWidget(self.tftp_port)
        cl.addLayout(row3)

        # 状态 + 启停
        row4 = QHBoxLayout()
        row4.setSpacing(8)
        self.tftp_status = QLabel("未启动")
        self.tftp_status.setStyleSheet("color:#f38ba8;")
        row4.addWidget(self.tftp_status, 1)
        self.tftp_btn_start = QPushButton("启动 TFTP")
        self.tftp_btn_start.setObjectName("BtnInstall")
        self.tftp_btn_start.clicked.connect(self._tftp_start)
        self.tftp_btn_stop = QPushButton("停止")
        self.tftp_btn_stop.setObjectName("BtnDown")
        self.tftp_btn_stop.setEnabled(False)
        self.tftp_btn_stop.clicked.connect(self._tftp_stop)
        row4.addWidget(self.tftp_btn_start)
        row4.addWidget(self.tftp_btn_stop)
        cl.addLayout(row4)

        # 传输进度
        self.tftp_progress = QProgressBar()
        self.tftp_progress.setFixedHeight(6)
        self.tftp_progress.setTextVisible(False)
        self.tftp_progress.setRange(0, 1)
        self.tftp_progress.setValue(0)
        cl.addWidget(self.tftp_progress)

        # 传输日志
        self.tftp_log = QPlainTextEdit()
        self.tftp_log.setReadOnly(True)
        self.tftp_log.document().setMaximumBlockCount(3000)
        self.tftp_log.setStyleSheet(
            "QPlainTextEdit{background-color:#11111b;color:#cdd6f4;border:1px solid #313244;"
            "border-radius:6px;padding:6px;font-size:12px;}")
        cl.addWidget(self.tftp_log, 1)

        lay.addWidget(card, 1)
        return page

    def _tftp_fill_ips(self):
        """延迟填充本机监听 IP 列表并选中已记忆的 serverip。"""
        try:
            if self.tftp_ip.count() > 1:
                return
            for ip in _local_ipv4_list():
                self.tftp_ip.addItem(ip, ip)
            srv = getattr(self, "_net_config", {}).get("serverip", "")
            for i in range(self.tftp_ip.count()):
                if self.tftp_ip.itemData(i) == srv:
                    self.tftp_ip.setCurrentIndex(i)
                    break
        except Exception:
            pass

    def _tftp_append(self, level, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        self.tftp_log.appendPlainText("[%s] %-5s %s" % (ts, level, msg))

    def _tftp_sender_is_current(self):
        try:
            snd = self.sender()
        except Exception:
            snd = None
        if snd is not None and snd is not self._tftp:
            return False
        return True

    def _tftp_on_log(self, level, msg):
        if not self._tftp_sender_is_current():
            return
        self._tftp_append(level, msg)

    def _tftp_browse_dl(self):
        d = QFileDialog.getExistingDirectory(self, "选择下载目录(设备从PC拉取)",
                                             self.tftp_dl_dir.text().strip())
        if d:
            self.tftp_dl_dir.setText(d)

    def _tftp_browse_ul(self):
        d = QFileDialog.getExistingDirectory(self, "选择上传保存目录(设备传到PC)",
                                             self.tftp_ul_dir.text().strip())
        if d:
            self.tftp_ul_dir.setText(d)

    def _tftp_ensure_firewall(self, port):
        """确保存在放行 UDP <port> 入站的防火墙规则；缺失则弹 UAC 尝试添加，
        并等待规则真正生效后才返回 True（避免“已弹出 UAC”误判为已放行）。"""
        name = "设备控制台TFTP_%d" % int(port)

        def _rule_exists():
            try:
                r = subprocess.run(
                    ["netsh", "advfirewall", "firewall", "show", "rule", "name=%s" % name],
                    capture_output=True, creationflags=CREATE_NO_WINDOW)
                return r.returncode == 0
            except Exception:
                return False

        if _rule_exists():
            return True
        args = ('advfirewall firewall add rule name="%s" dir=in action=allow '
                'protocol=UDP localport=%d' % (name, port))
        try:
            ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", "netsh", args, None, 0)
            ret = int(ret or 0)
            if ret <= 32:
                return False
        except Exception:
            return False
        for _ in range(24):          # 等待用户点 UAC 且规则生效（最长约 12 秒）
            time.sleep(0.5)
            if _rule_exists():
                return True
        return False

    def _recommended_server_ip(self):
        """推荐本机应作为设备 serverip 的地址：优先与设备 ipaddr 同 /24 的本机 IP"""
        ips = _local_ipv4_list()
        if not ips:
            return ""
        dev = str(getattr(self, "_net_config", {}).get("ipaddr", "")).strip()
        try:
            net = ipaddress.ip_network(dev + "/24", strict=False)
            for ip in ips:
                if ipaddress.ip_address(ip) in net:
                    return ip
        except Exception:
            pass
        for ip in ips:
            if not ip.startswith("172.") and not ip.startswith("169.254."):
                return ip
        return ips[0]

    def _ensure_serverip_recommended(self):
        """若当前 serverip 不是本机任一网卡 IP，自动纠正为本机同网段推荐 IP 并持久化"""
        rec = self._recommended_server_ip()
        if not rec:
            return ""
        try:
            cur = str(self._net_config.get("serverip", "")).strip()
            if cur not in set(_local_ipv4_list()):
                self._net_config["serverip"] = rec
                self._save_net_config()
        except Exception:
            pass
        return rec

    # ---------- 网络配置持久化 ----------
    NET_CFG_DEFAULT = {
        "serverip": "10.18.139.42",
        "ipaddr": "10.18.139.230",
        "gatewayip": "10.18.139.254",
    }

    def _net_cfg_path(self):
        return os.path.join(os.path.expanduser("~"), ".device_console_net.json")

    def _load_net_config(self):
        cfg = dict(self.NET_CFG_DEFAULT)
        try:
            import json
            with open(self._net_cfg_path(), "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                for k in ("serverip", "ipaddr", "gatewayip"):
                    v = str(d.get(k, "")).strip()
                    if v:
                        try:
                            ipaddress.ip_address(v)
                            cfg[k] = v
                        except Exception:
                            pass
        except Exception:
            pass
        return cfg

    def _save_net_config(self):
        try:
            import json
            with open(self._net_cfg_path(), "w", encoding="utf-8") as f:
                json.dump(self._net_config, f, ensure_ascii=False)
        except Exception:
            pass

    def _tftp_sync_with_net_config(self):
        """配置网路变更后，让 TFTP 监听地址与新 serverip 保持一致（必要时重启监听）"""
        if self._tftp is None or not self._tftp.isRunning():
            return
        srv = str(self._net_config.get("serverip", "")).strip()
        locals_ = set(_local_ipv4_list())
        want = srv if srv in locals_ else ""
        cur = self.tftp_ip.currentData() or ""
        if want:
            found = False
            for i in range(self.tftp_ip.count()):
                if self.tftp_ip.itemData(i) == want:
                    found = True
                    break
            if not found:
                self.tftp_ip.addItem(want, want)
        if cur == "" or want == cur:
            return  # 原本监听全部网卡(0.0.0.0)，无需重启
        target_idx = 0
        if want:
            for i in range(self.tftp_ip.count()):
                if self.tftp_ip.itemData(i) == want:
                    target_idx = i
                    break
        self.tftp_ip.setCurrentIndex(target_idx)
        self._tftp_append("INFO", "网络配置已变更，TFTP 重启监听：%s -> %s"
                          % (cur, want or "0.0.0.0"))
        self._tftp_stop()
        self._tftp_start()

    def _tftp_start(self):
        if _get_tftpy() is False:
            QMessageBox.warning(self, "提示", "未安装 tftpy，无法启动 TFTP 服务")
            return
        if self._tftp is not None and self._tftp.isRunning():
            return
        # 清理上一次已结束的 TFTP 线程对象，避免反复启停累积
        old_tftp = self._tftp
        if old_tftp is not None:
            try:
                old_tftp.stop()
                old_tftp.wait(800)
                if old_tftp.isRunning():
                    old_tftp.finished.connect(old_tftp.deleteLater)
                else:
                    old_tftp.deleteLater()
            except Exception:
                pass
            self._tftp = None
        dl = self.tftp_dl_dir.text().strip()
        ul = self.tftp_ul_dir.text().strip() or dl
        if not dl or not os.path.isdir(dl):
            QMessageBox.warning(self, "提示", "请选择存在的下载目录")
            return
        try:
            os.makedirs(ul, exist_ok=True)
        except Exception as e:
            QMessageBox.warning(self, "提示", "创建上传目录失败：%s" % e)
            return
        try:
            port = int(self.tftp_port.text().strip())
            if not (1 <= port <= 65535):
                raise ValueError
        except Exception:
            QMessageBox.warning(self, "提示", "端口无效（1-65535）")
            return
        ip = self.tftp_ip.currentData() or ""
        if ip:
            try:
                if ip not in set(_local_ipv4_list()):
                    self._tftp_append("WARN", "所选监听地址 %s 不是本机 IP，改用 0.0.0.0（全部网卡）" % ip)
                    ip = ""
            except Exception:
                pass
        if port not in self._tftp_fw_checked_ports:
            # 同一端口失败后 60 秒内不再重复弹 UAC，避免每次启动反复打扰
            now = time.time()
            attempted = getattr(self, "_tftp_fw_attempted", None)
            if attempted is None:
                attempted = {}
                self._tftp_fw_attempted = attempted
            if now - attempted.get(port, 0.0) > 60.0:
                attempted[port] = now

                def _fw_bg(p=port):
                    ok = self._tftp_ensure_firewall(p)
                    def _apply():
                        if ok:
                            self._tftp_fw_checked_ports.add(p)
                        else:
                            try:
                                self._tftp_append(
                                    "WARN",
                                    "未能自动放行防火墙；如设备拉取/上传失败，请手动允许 UDP %d 入站" % p)
                            except Exception:
                                pass
                    try:
                        self._defer.call.emit(_apply)
                    except Exception:
                        pass

                self._tftp_append("INFO",
                                  "首次启动将请求防火墙放行 UDP %d（如弹出 UAC 请点“是”）" % port)
                threading.Thread(target=_fw_bg, daemon=True).start()
        # 推荐/纠正 serverip：设备端必须把 serverip 指向本机在设备同网段的 IP
        rec = self._ensure_serverip_recommended()
        if rec:
            self._tftp_append("INFO", "提示：设备端请设置 serverip = %s（本机在设备同网段的 IP，"
                                      "可用“配置网路”一键下发）" % rec)
        self._tftp = TftpServerThread(dl, ul, ip, port, self)
        self._tftp.sig_status.connect(self._tftp_on_status)
        self._tftp.sig_log.connect(self._tftp_on_log)
        self._tftp.sig_progress.connect(self._tftp_on_progress)
        self.tftp_btn_start.setEnabled(False)
        self.tftp_btn_stop.setEnabled(True)
        self.tftp_status.setText("正在启动...")
        self._tftp_append("INFO", "启动 TFTP：下载=%s 上传=%s 监听=%s:%d" % (dl, ul, ip or "0.0.0.0", port))
        self._tftp.start()

    def _tftp_stop(self):
        t = self._tftp
        if t is not None:
            self.tftp_status.setText("正在停止...")
            try:
                t.stop()
                t.wait(800)
                if t.isRunning():
                    t.finished.connect(t.deleteLater)
                else:
                    t.deleteLater()
            except Exception:
                pass
            self._tftp = None
        self.tftp_btn_start.setEnabled(True)
        self.tftp_btn_stop.setEnabled(False)
        self.tftp_progress.setRange(0, 1)
        self.tftp_progress.setValue(0)
        self.tftp_status.setText("未启动")
        self.tftp_status.setStyleSheet("color:#f38ba8;")

    def _tftp_on_status(self, running, msg):
        if not self._tftp_sender_is_current():
            return
        self._tftp_append("INFO" if running else "WARN", msg)
        if running:
            self.tftp_status.setText("● 运行中")
            self.tftp_status.setStyleSheet("color:#a6e3a1;")
            self.tftp_btn_start.setEnabled(False)
            self.tftp_btn_stop.setEnabled(True)
            self.tftp_progress.setRange(0, 0)
        else:
            self.tftp_status.setText("● 未启动")
            self.tftp_status.setStyleSheet("color:#f38ba8;")
            self.tftp_btn_start.setEnabled(True)
            self.tftp_btn_stop.setEnabled(False)
            self.tftp_progress.setRange(0, 1)
            self.tftp_progress.setValue(0)

    def _tftp_on_progress(self, name, done, total):
        if not self._tftp_sender_is_current():
            return
        if total and total > 0:
            self.tftp_progress.setRange(0, 100)
            self.tftp_progress.setValue(min(100, int(done * 100 / total)))
            self.tftp_status.setText("传输中 %s: %d/%d 字节" % (name, done, total))
        else:
            self.tftp_progress.setRange(0, 0)
            self.tftp_status.setText("接收上传 %s: %d 字节" % (name, done))

    # ---------- 日志解析工具（mars_xlog_decoder_gui.exe）嵌入 ----------
    def _decode_cfg_path(self):
        return os.path.join(os.path.expanduser("~"), ".device_console_decode.json")

    def _load_decode_exe(self):
        try:
            import json
            with open(self._decode_cfg_path(), "r", encoding="utf-8") as f:
                d = json.load(f)
            p = d.get("exe", "") if isinstance(d, dict) else ""
            if p and os.path.exists(p):
                return p
        except Exception:
            pass
        return ""

    def _save_decode_exe(self, path):
        try:
            import json
            with open(self._decode_cfg_path(), "w", encoding="utf-8") as f:
                json.dump({"exe": path}, f, ensure_ascii=False)
        except Exception:
            pass

    def _bundled_decode_exe(self):
        """软件内置的解析工具路径（随程序一起打包在 mars_xlog_decoder 目录）"""
        bases = []
        if getattr(sys, "frozen", False):
            mp = getattr(sys, "_MEIPASS", None)
            if mp:
                bases.append(mp)
            bases.append(os.path.dirname(sys.executable))
        else:
            bases.append(os.path.dirname(os.path.abspath(__file__)))
        for b in bases:
            for rel in (os.path.join("mars_xlog_decoder", "mars_xlog_decoder_gui.exe"),
                        "mars_xlog_decoder_gui.exe"):
                p = os.path.join(b, rel)
                if os.path.exists(p):
                    return p
        return ""

    def _auto_find_decode_exe(self):
        p = self._bundled_decode_exe()
        if p:
            return p
        bases = [os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
                 else os.path.dirname(os.path.abspath(__file__))]
        for b in bases:
            for rel in ("mars_xlog_decoder_gui.exe",
                        os.path.join("tools", "mars_xlog_decoder_gui.exe")):
                q = os.path.join(b, rel)
                if os.path.exists(q):
                    return q
        hik = os.path.join(os.path.expanduser("~"), "Documents", "HikLink_Files")
        if os.path.isdir(hik):
            try:
                for dp, _dn, fn in os.walk(hik):
                    if "mars_xlog_decoder_gui.exe" in fn:
                        return os.path.join(dp, "mars_xlog_decoder_gui.exe")
            except Exception:
                pass
        return ""

    def _build_decode_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(8)
        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 12, 12, 12)
        cl.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("解析工具:"))
        self.decode_exe_edit = QLineEdit(self._bundled_decode_exe() or self._load_decode_exe())
        self.decode_exe_edit.setPlaceholderText("mars_xlog_decoder_gui.exe 路径（留空会自动查找）")
        row.addWidget(self.decode_exe_edit, 1)
        b_browse = QPushButton("浏览")
        b_browse.setMaximumWidth(64)
        b_browse.clicked.connect(self._decode_browse)
        row.addWidget(b_browse)
        self.btn_decode_start = QPushButton("启动解析工具")
        self.btn_decode_start.setObjectName("BtnInstall")
        self.btn_decode_start.setMinimumHeight(32)
        self.btn_decode_start.clicked.connect(self._decode_start)
        row.addWidget(self.btn_decode_start)
        self.btn_decode_stop = QPushButton("停止")
        self.btn_decode_stop.setObjectName("BtnDown")
        self.btn_decode_stop.setMinimumHeight(32)
        self.btn_decode_stop.setEnabled(False)
        self.btn_decode_stop.clicked.connect(self._decode_stop)
        row.addWidget(self.btn_decode_stop)
        cl.addLayout(row)

        self.decode_status = QLabel("未启动")
        self.decode_status.setStyleSheet("color:#f38ba8;")
        cl.addWidget(self.decode_status)

        self.decode_container = QWidget()
        self.decode_container.setObjectName("PreviewBg")
        self.decode_container.setMinimumHeight(200)
        self.decode_container.installEventFilter(self)
        ph_layout = QVBoxLayout(self.decode_container)
        ph_layout.setContentsMargins(0, 0, 0, 0)
        self.decode_placeholder = QLabel("点击『启动解析工具』启动并嵌入 mars_xlog_decoder_gui.exe")
        self.decode_placeholder.setAlignment(Qt.AlignCenter)
        ph_layout.addWidget(self.decode_placeholder)
        cl.addWidget(self.decode_container, 1)

        lay.addWidget(card, 1)
        return page

    def _decode_browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "选择 mars_xlog_decoder_gui.exe", "",
                                           "可执行文件 (*.exe)")
        if p:
            self.decode_exe_edit.setText(p)
            self._save_decode_exe(p)

    def _decode_start(self, preload=False):
        # 注意：按钮 clicked 会传入 checked(bool)，这里兼容为 preload=False
        if isinstance(preload, bool) is False:
            preload = False
        if self._decoder.is_alive():
            return
        exe = self.decode_exe_edit.text().strip()
        if not exe or not os.path.exists(exe):
            exe = self._bundled_decode_exe() or self._auto_find_decode_exe()
            if exe:
                self.decode_exe_edit.setText(exe)
        if not exe or not os.path.exists(exe):
            if not preload:
                QMessageBox.warning(self, "提示",
                                    "未找到 mars_xlog_decoder_gui.exe，请点『浏览』选择")
            return
        self._save_decode_exe(exe)
        if not preload:
            self._decode_user_stopped = False
        ok, msg = self._decoder.start(exe, hidden=bool(preload))
        if not ok:
            if not preload:
                QMessageBox.warning(self, "启动失败", msg)
            return
        self.btn_decode_start.setEnabled(False)
        self.btn_decode_stop.setEnabled(True)
        self.decode_status.setText("正在启动...")
        self._decode_embedded = False
        if self._decode_timer is None:
            self._decode_timer = QTimer(self)
            self._decode_timer.timeout.connect(self._decode_tick)
        self._decode_timer.start(150 if preload else 250)

    def _decode_preload(self):
        """程序启动后在后台预加载并隐藏嵌入解析工具，切到该页时即可立即显示"""
        try:
            if getattr(self, "_closing", False):
                return
            if self._decoder.is_alive():
                return
            if self._bundled_decode_exe() or self.decode_exe_edit.text().strip():
                self._decode_start(preload=True)
        except Exception:
            pass

    def _decode_tick(self):
        if not self._decoder.is_alive():
            if self._decode_timer:
                self._decode_timer.stop()
            self._decoder.cleanup_dead()
            self.decode_placeholder.show()
            self.decode_status.setText("未启动")
            self.decode_status.setStyleSheet("color:#f38ba8;")
            self.btn_decode_start.setEnabled(True)
            self.btn_decode_stop.setEnabled(False)
            self._decode_embedded = False
            return
        if not self._decoder.hwnd:
            self._decoder.find_window()
        if self._decoder.hwnd:
            if _window_hung(self._decoder.hwnd):
                return
            try:
                cur_parent = int(_user32.GetParent(ctypes.c_void_p(self._decoder.hwnd)) or 0)
            except Exception:
                cur_parent = 0
            if cur_parent != int(self.decode_container.winId()):
                self._decoder.embed_into(self.decode_container)
                self.decode_placeholder.hide()
                self.decode_status.setText("● 运行中（已嵌入）")
                self.decode_status.setStyleSheet("color:#a6e3a1;")
                if not self._decode_embedded:
                    self._decode_embedded = True
                    # 已嵌入后降低轮询频率（仅作存活看门狗）
                    if self._decode_timer:
                        self._decode_timer.setInterval(800)
            else:
                self._decode_embedded = True
                if self._decode_timer and self._decode_timer.interval() != 800:
                    self._decode_timer.setInterval(800)
                # 尺寸同步由容器 Resize 事件/切页负责，这里不再周期性跨进程查询

    def _schedule_decode_resize(self):
        """合并并延迟解析窗口尺寸同步，避免切页路径上同步 MoveWindow 造成卡顿"""
        if getattr(self, "_decode_resize_pending", False):
            return
        self._decode_resize_pending = True

        def _do():
            self._decode_resize_pending = False
            dec = getattr(self, "_decoder", None)
            if dec is not None and dec.hwnd and self.stack.currentIndex() == 3:
                if _window_hung(dec.hwnd):
                    return
                try:
                    dec.resize_to(self.decode_container)
                    if getattr(self, "_decode_need_jiggle", False):
                        self._decode_need_jiggle = False
                        # 从其它页切回解析页时，Flutter 窗口常不自动重绘；
                        # 抖动 1px 触发 WM_SIZE，强制它立刻刷新画面。
                        dec.force_redraw()
                except Exception:
                    pass
        QTimer.singleShot(0, _do)

    def _decode_stop(self):
        self._decode_user_stopped = True
        if self._decode_timer:
            self._decode_timer.stop()

        def _finish():
            self._decode_embedded = False
            self._decode_resize_pending = False
            self._decode_need_jiggle = False
            self.decode_placeholder.show()
            self.btn_decode_start.setEnabled(True)
            self.btn_decode_stop.setEnabled(False)
            self.decode_status.setText("未启动")
            self.decode_status.setStyleSheet("color:#f38ba8;")

        self._decode_embedded = False
        self._decode_resize_pending = False
        self._decode_need_jiggle = False
        self.decode_placeholder.show()
        self.btn_decode_start.setEnabled(False)
        self.btn_decode_stop.setEnabled(False)
        self.decode_status.setText("正在停止...")
        dec = self._decoder
        if dec is None or not dec.is_alive():
            if dec is not None:
                dec.cleanup_dead()
            _finish()
            return
        # 通知窗口关闭，等待/强杀放到后台线程，避免界面卡顿
        dec.request_close()

        def _bg():
            try:
                dec.stop()
            except Exception:
                pass
            try:
                self._defer.call.emit(_finish)
            except Exception:
                _finish()

        threading.Thread(target=_bg, daemon=True).start()

    def _switch_page(self, idx):
        # 切离预览页时若处于全屏，先退出全屏
        if idx != 0 and getattr(self, "_fullscreen_win", None) is not None:
            self._exit_preview_fullscreen()
        prev = self.stack.currentIndex()
        if idx == 3 and prev != 3 and getattr(self, "_decoder", None) is not None:
            # 从其它页切到解析页：需要强制唤醒 Flutter 重绘
            self._decode_need_jiggle = True
        self.stack.setCurrentIndex(idx)
        btns = (self.nav_btn_preview, self.nav_btn_log, self.nav_btn_tftp,
                self.nav_btn_decode)
        for i, b in enumerate(btns):
            b.setProperty("active", "true" if i == idx else "false")
            b.style().unpolish(b)
            b.style().polish(b)
            b.update()
        # 说明：status_label 不再随页面显示/隐藏（保持占位），
        # 这样切页时 stack 高度不变，不会触发嵌入窗口（scrcpy/Flutter）跨进程 resize 重建画面。
        if idx == 0:
            # 切回预览时，恢复 scrcpy 尺寸同步
            if self._connected and self._scrcpy.hwnd:
                self._scrcpy.resize_to(self._preview_target_widget())
        elif idx == 1:
            # 让终端获得焦点，可直接键入命令
            self.log_view.setFocus()
        if idx == 3 and getattr(self, "_decoder", None) and self._decoder.hwnd:
            # 延迟到事件循环下一轮再同步尺寸（尺寸未变时为 no-op）
            self._schedule_decode_resize()
        if (idx == 3 and getattr(self, "_decoder", None)
                and not self._decoder.is_alive()
                and not getattr(self, "_decode_user_stopped", False)):
            # 首次进入解析页才启动（隐藏启动后立即嵌入），避免启动阶段后台拉重进程
            self._decode_preload()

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
        if getattr(self, "_serial", None) is not None:
            try:
                self._serial_close()
            except Exception:
                pass
        reader = SerialReader(port, baud, self)
        reader.data.connect(self._on_serial_data)
        reader.opened.connect(self._on_serial_opened)
        ok = reader.open_port()
        if ok:
            self._serial = reader
            self._dec_decoder = None
            self._dec_dec_key = None
            self.btn_serial_open.setEnabled(False)
            self.btn_serial_close.setEnabled(True)
        else:
            try:
                reader.deleteLater()
            except Exception:
                pass

    def _serial_close(self):
        reader = getattr(self, "_serial", None)
        if reader is not None:
            self._serial = None
            try:
                reader.close_port()
                reader.wait(200)
            except Exception:
                pass
            try:
                reader.deleteLater()
            except Exception:
                pass
        # 串口关闭时复位依赖串口的交互状态，避免残留状态卡死或误操作
        try:
            if self._uboot_sender is not None:
                self._uboot_sender.stop()
            self._uboot_sender = None
            self.btn_uboot.setEnabled(True)
            try:
                self.btn_uboot.setText("进入 uboot 模式")
            except Exception:
                pass
        except Exception:
            pass
        try:
            self._eu_step = 0
            self._eu_buf = ""
            self._eu_pending_line = None
            if self._eu_delay_timer:
                self._eu_delay_timer.stop()
            if self._eu_cancel_timer:
                self._eu_cancel_timer.stop()
        except Exception:
            pass
        try:
            self._debug_capture = False
            if self._debug_timer:
                self._debug_timer.stop()
        except Exception:
            pass
        self._dec_decoder = None
        self._dec_dec_key = None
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
            self.lbl_serial_status.setStyleSheet("color:#a6e3a1; font-weight:bold;")
            self._status.showMessage("串口已连接")
            self.log_view.feed("\r\n-- 串口已连接: %s @ %s --\r\n" % (port, baud))
            self.log_view.setFocus()
            self._save_serial_cfg(port, baud)
        else:
            self.btn_serial_open.setEnabled(True)
            self.btn_serial_close.setEnabled(False)
            QMessageBox.warning(self, "串口打开失败", msg)

    def _reset_decoder(self, *_args):
        self._dec_decoder = None
        self._dec_dec_key = None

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
            self._dec_decoder = None
            self._dec_dec_key = None
            return None, " ".join("%02X" % b for b in data)
        if self._dec_decoder is None or self._dec_dec_key != enc:
            self._dec_decoder = codecs.getincrementaldecoder(enc)("replace")
            self._dec_dec_key = enc
        return enc, self._dec_decoder.decode(data)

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
            # debug 捕获模式：累积回显文本用于提取密码（限长）
            if self._debug_capture and self._serial:
                self._debug_buf = (self._debug_buf + text)[-65536:]
                self._check_debug_capture()
        # 仅在进入 uboot 流程时累积最近数据做关键字检测，平时不做无谓的字节拼接
        if getattr(self, "_uboot_sender", None) is not None:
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
        self._eu_step = 1
        self._eu_buf = ""
        self._eu_pending_line = None
        if self._eu_delay_timer:
            self._eu_delay_timer.stop()
        # ttyAuth 不带回车
        self._serial_raw_write(b"ttyAuth")
        self._status.showMessage("欧盟法案：已发送 ttyAuth，等待 User...")
        # 超时兜底：15 秒无进展自动复位，防止流程卡死（复用同一个定时器）
        if self._eu_cancel_timer is None:
            self._eu_cancel_timer = QTimer(self)
            self._eu_cancel_timer.setSingleShot(True)
            self._eu_cancel_timer.timeout.connect(self._eu_force_reset)
        else:
            self._eu_cancel_timer.stop()
        self._eu_cancel_timer.start(15000)

    def _send_eu(self, line):
        """发送认证指令（admin / abcd1234 带回车；ttyAuth 不走此方法）"""
        self._serial_raw_write(line.encode("utf-8", errors="replace") + b"\r")

    def _on_eu_echo(self, text):
        """欧盟认证状态机：根据回显提示（user: / password:）延时推进"""
        if self._eu_step == 0:
            return
        self._eu_buf = (self._eu_buf + text)[-8192:]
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
        if self._eu_delay_timer is None:
            self._eu_delay_timer = QTimer(self)
            self._eu_delay_timer.setSingleShot(True)
            self._eu_delay_timer.timeout.connect(self._eu_send_pending)
        else:
            self._eu_delay_timer.stop()
        self._eu_pending_line = line
        self._status.showMessage("欧盟法案：" + hint)
        self._eu_delay_timer.start(400)

    def _eu_send_pending(self):
        line = getattr(self, "_eu_pending_line", None)
        self._eu_pending_line = None
        if not line:
            return
        self._send_eu(line)
        if self._eu_step == 3:
            self._eu_finish("欧盟法案：认证完成")

    def _eu_finish(self, msg):
        self._eu_step = 0
        self._eu_buf = ""
        self._eu_pending_line = None
        if self._eu_delay_timer:
            self._eu_delay_timer.stop()
        if self._eu_cancel_timer:
            self._eu_cancel_timer.stop()
        self.log_view.setFocus()
        self._status.showMessage(msg)

    def _eu_force_reset(self):
        """欧盟认证超时兜底：复位状态机，避免流程卡死"""
        self._eu_step = 0
        self._eu_buf = ""
        self._eu_pending_line = None
        if self._eu_delay_timer:
            self._eu_delay_timer.stop()
        self._status.showMessage("欧盟法案：认证超时，已自动终止")

    def _config_network(self):
        """配置网路：
        先弹窗显示当前(记忆中)的配置值并询问是否修改；
        需要修改则让用户输入新值并记忆；再按最终值发送 setenv + saveenv"""
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        # 先对齐 serverip（否则未先启动 TFTP 时，弹窗里会显示不可达的旧 IP）
        rec = self._ensure_serverip_recommended()
        cfg = self._net_config
        current_text = (
            "当前网络配置：\n\n"
            "ServerIP : %s\n"
            "IPAddr   : %s\n"
            "GatewayIP: %s\n\n"
            "是否需要修改？" % (cfg["serverip"], cfg["ipaddr"], cfg["gatewayip"])
        )
        if rec:
            current_text += "\n\n提示：本机在设备同网段的 IP 为 %s，ServerIP 应指向它" % rec
        # 询问是否修改
        ret = QMessageBox.question(
            self, "配置网路", current_text,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ret == QMessageBox.Yes:
            new_cfg = self._net_config_dialog(cfg)
            if new_cfg is None:
                return  # 用户取消
            cfg = new_cfg
        # 按最终值发送（先校验 IPv4 格式，防止非法字符经串口注入 uboot 命令）
        for key, val in cfg.items():
            try:
                ipaddress.ip_address(val.strip())
            except ValueError:
                QMessageBox.warning(self, "提示", "%s 不是合法的 IPv4 地址：%r" % (key, val))
                return
        if ret == QMessageBox.Yes:
            self._net_config = dict(cfg)  # 校验通过后再记忆修改后的值
            self._save_net_config()
        # serverip 必须是本机任一网卡 IP，否则设备永远连不上 TFTP
        try:
            if str(cfg.get("serverip", "")).strip() not in set(_local_ipv4_list()):
                r2 = QMessageBox.question(
                    self, "注意",
                    "ServerIP %s 不是本机网卡的 IP，设备将无法连到本机 TFTP。\n仍然发送吗？"
                    % cfg["serverip"],
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if r2 != QMessageBox.Yes:
                    return
        except Exception:
            pass
        cmds = (
            "setenv serverip %s" % cfg["serverip"],
            "setenv ipaddr %s" % cfg["ipaddr"],
            "setenv gatewayip %s" % cfg["gatewayip"],
            "saveenv",
        )

        def send(i=0):
            if i >= len(cmds):
                try:
                    self.log_view.setFocus()
                    self._status.showMessage("配置网路：setenv 与 saveenv 已发送")
                except Exception:
                    pass
                # 让正在运行的 TFTP 监听地址与新 serverip 保持一致
                self._tftp_sync_with_net_config()
                return
            cmd = cmds[i]
            try:
                self._serial_raw_write(cmd.encode("utf-8", errors="replace") + b"\r")
                self.log_view.feed(cmd + "\r\n")
            except Exception as e:
                QMessageBox.warning(self, "错误", "发送失败：%s" % e)
                return
            # 逐条发送，给 U-Boot 足够处理时间（尤其 saveenv 写 flash 较慢）
            delay = 450 if cmd == "saveenv" else 220
            QTimer.singleShot(delay, lambda: send(i + 1))

        send(0)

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
            # 输入框统一深色，与整体主题一致
            ed.setStyleSheet(
                "QLineEdit { background-color:#11111b; color:#cdd6f4;"
                " border:1px solid #45475a; border-radius:6px; padding:6px 10px;"
                " font-size:13px; selection-background-color:#89b4fa; selection-color:#11111b; }"
                "QLineEdit:focus { border-color:#89b4fa; }")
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

        accepted = (dlg.exec() == QDialog.Accepted)
        dlg.deleteLater()
        return dict(result) if accepted else None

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

    UPGRADE_PRESETS = ("go", "update", "updateb", "upf")

    def _open_upgrade_dialog(self):
        """升级：弹窗选择命令（go/update/updateb/upf 或自定义），每次只发送一条"""
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("升级")
        dlg.setMinimumWidth(420)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        tip = QLabel("选择要发送的升级命令（每次只发送一条）：")
        tip.setStyleSheet("color:#a6adc8; font-size:12px;")
        lay.addWidget(tip)

        grid = QGridLayout()
        grid.setSpacing(8)
        sent_ref = {"sent": None}

        def fire(cmd):
            if not cmd:
                return
            sent_ref["sent"] = cmd
            dlg.accept()

        for i, name in enumerate(self.UPGRADE_PRESETS):
            b = QPushButton(name)
            b.setObjectName("BtnInstall")
            b.setMinimumHeight(34)
            b.clicked.connect(lambda checked=False, c=name: fire(c))
            grid.addWidget(b, i // 2, i % 2)
        lay.addLayout(grid)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(QLabel("自定义:"))
        ed = QLineEdit()
        ed.setPlaceholderText("输入自定义命令后点发送")
        row.addWidget(ed, 1)
        b_custom = QPushButton("发送")
        b_custom.setObjectName("BtnUp")
        row.addWidget(b_custom)
        lay.addLayout(row)

        btns = QHBoxLayout()
        btns.addStretch()
        b_cancel = QPushButton("取消")
        b_cancel.setObjectName("BtnShot")
        btns.addWidget(b_cancel)
        lay.addLayout(btns)

        b_custom.clicked.connect(lambda: fire(ed.text().strip()))
        ed.returnPressed.connect(lambda: fire(ed.text().strip()))
        b_cancel.clicked.connect(dlg.reject)

        accepted = (dlg.exec() == QDialog.Accepted)
        dlg.deleteLater()
        if not accepted:
            return
        cmd = sent_ref["sent"]
        if cmd:
            self._send_simple_cmd(cmd)

    def _enter_debug(self):
        """进入 debug 模式：发送 debug，捕获回显的 5 行并复制到剪贴板"""
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        # 开始捕获
        self._debug_capture = True
        self._debug_buf = ""
        # 超时兜底：3 秒后强制结束捕获（复用定时器，避免重复创建）
        if self._debug_timer is None:
            self._debug_timer = QTimer(self)
            self._debug_timer.setSingleShot(True)
            self._debug_timer.timeout.connect(self._finish_debug_capture)
        else:
            self._debug_timer.stop()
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
        lines = [ln.strip() for ln in self._debug_buf.splitlines() if ln.strip()]
        if lines and lines[0].lower() == "debug":
            lines = lines[1:]
        content = "\n".join(lines[:5])
        if content:
            QApplication.clipboard().setText(content)
            self._status.showMessage("已复制 %d 行 debug 输出" % min(len(lines), 5))
            self._debug_result_dialog(content)
        else:
            self._status.showMessage("未捕获到 debug 输出")
            QMessageBox.warning(self, "debug 模式", "未捕获到设备回显内容")

    def _debug_result_dialog(self, content):
        """debug 结果弹窗：展示捕获内容，并提供输入框自动把内容发送到串口"""
        dlg = QDialog(self)
        dlg.setWindowTitle("debug 模式")
        dlg.setMinimumWidth(580)
        dlg.setMinimumHeight(460)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        title = QLabel("进入 debug 模式")
        title.setStyleSheet("color:#94e2d5; font-size:16px; font-weight:bold;")
        lay.addWidget(title)

        hint = QLabel("已复制以下内容到剪贴板。请打开 hiklink-hibot 复制密码，"
                      "粘贴到下方输入框，将自动发送到串口。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#a6adc8; font-size:12px;")
        lay.addWidget(hint)

        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(content)
        view.setMinimumHeight(150)
        view.setStyleSheet(
            "QPlainTextEdit{background-color:#11111b;color:#cdd6f4;"
            "border:1px solid #45475a;border-radius:6px;padding:8px;font-size:13px;}")
        lay.addWidget(view, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(QLabel("发送内容:"))
        ed = QLineEdit()
        ed.setPlaceholderText("粘贴/输入要发送到串口的内容（停顿约0.4秒自动发送，回车立即发送）")
        row.addWidget(ed, 1)
        btn_copy = QPushButton("复制")
        btn_copy.setObjectName("BtnUp")
        row.addWidget(btn_copy)
        lay.addLayout(row)

        st = QLabel("")
        st.setStyleSheet("color:#a6e3a1; font-size:12px;")
        lay.addWidget(st)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_send = QPushButton("发送到串口")
        btn_send.setObjectName("BtnInstall")
        btn_close = QPushButton("关闭")
        btn_close.setObjectName("BtnShot")
        btns.addWidget(btn_send)
        btns.addWidget(btn_close)
        lay.addLayout(btns)

        pending = QTimer(dlg)
        pending.setSingleShot(True)
        pending.setInterval(400)

        def do_send():
            pending.stop()
            txt = ed.text()
            if not txt:
                return
            if not getattr(self, "_serial", None):
                st.setText("串口未打开，无法发送")
                st.setStyleSheet("color:#f38ba8; font-size:12px;")
                return
            try:
                self._serial_raw_write(txt.encode("utf-8", errors="replace") + b"\r")
                self.log_view.feed(txt + "\r\n")
                st.setText("已发送到串口（%d 字符）" % len(txt))
                st.setStyleSheet("color:#a6e3a1; font-size:12px;")
            except Exception as e:
                st.setText("发送失败：%s" % e)
                st.setStyleSheet("color:#f38ba8; font-size:12px;")
                return
            # 发送成功后自动关闭窗口
            pending.stop()
            try:
                self._status.showMessage("debug 内容已发送到串口")
            except Exception:
                pass
            dlg.accept()

        def on_copy():
            QApplication.clipboard().setText(content)
            try:
                self._status.showMessage("已复制 debug 内容到剪贴板")
            except Exception:
                pass

        pending.timeout.connect(do_send)
        ed.textChanged.connect(lambda _t: pending.start())
        ed.returnPressed.connect(do_send)
        btn_send.clicked.connect(do_send)
        btn_copy.clicked.connect(on_copy)
        btn_close.clicked.connect(dlg.accept)
        dlg.setFocusProxy(ed)
        ed.setFocus()
        dlg.exec()
        dlg.deleteLater()

    def _uboot_buf_contains_target(self):
        return UbootSender.TARGET in self._uboot_buf

    def _start_uboot(self):
        if not getattr(self, "_serial", None):
            QMessageBox.warning(self, "提示", "请先打开串口")
            return
        if self._uboot_sender is not None and self._uboot_sender.isRunning():
            # 再次点击即取消正在进行的流程
            self._stop_uboot()
            return
        self._uboot_buf = b""   # 清空检测缓冲
        self.btn_uboot.setText("停止进入 uboot")
        self._status.showMessage("正在进入 uboot 模式...")
        self._uboot_sender = UbootSender(self._serial_raw_write, self._uboot_buf_contains_target, self)
        self._uboot_sender.finished_msg.connect(self._on_uboot_done)
        # 线程真正结束后自动释放 QThread 对象，避免重复使用累积
        self._uboot_sender.finished.connect(self._uboot_sender.deleteLater)
        self._uboot_sender.start()

    def _stop_uboot(self):
        s = self._uboot_sender
        if s is not None:
            try:
                s.stop()
            except Exception:
                pass
            if s.isRunning():
                self._status.showMessage("正在停止进入 uboot 模式...")
                return
        self._on_uboot_done("已手动停止")

    def _on_uboot_done(self, msg):
        cur = self._uboot_sender
        if cur is None:
            return  # 已收尾，避免 finished_msg 重复触发
        try:
            snd = self.sender()
        except Exception:
            snd = None
        if snd is not None and snd is not cur:
            return  # 旧 sender 的迟到信号，避免清掉新一次流程的状态
        self._uboot_sender = None
        self.btn_uboot.setEnabled(True)
        try:
            self.btn_uboot.setText("进入 uboot 模式")
        except Exception:
            pass
        self.log_view.insertPlainText("\n-- [" + msg + "] --\n")
        self._status.showMessage(msg)

    # ---------- scrcpy 嵌入控制 ----------
    def _preview_target_widget(self):
        """当前 scrcpy 应该嵌入的目标：全屏窗口优先，否则预览容器"""
        fs = getattr(self, "_fullscreen_win", None)
        return fs if fs is not None else self.preview_container

    def _resize_scrcpy_to_current(self):
        sc = getattr(self, "_scrcpy", None)
        if sc is not None and sc.hwnd:
            try:
                sc.resize_to(self._preview_target_widget())
            except Exception:
                pass

    def _ensure_embedded(self):
        """确保 scrcpy 窗口已挂载到当前目标（预览容器或全屏窗口）"""
        if not self._connected or not self._scrcpy.hwnd:
            return False
        target = self._preview_target_widget()
        parent_hwnd = int(target.winId())
        cur_parent = _user32.GetParent(ctypes.c_void_p(self._scrcpy.hwnd))
        if cur_parent != parent_hwnd:
            _make_child(self._scrcpy.hwnd)
            _user32.SetParent(ctypes.c_void_p(self._scrcpy.hwnd), ctypes.c_void_p(parent_hwnd))
            _user32.ShowWindow(ctypes.c_void_p(self._scrcpy.hwnd), 5)
            if target is self.preview_container:
                # 普通嵌入时把主窗口拉回前台，避免 scrcpy 闪现抢焦点
                try:
                    _user32.SetForegroundWindow(int(self.winId()))
                except Exception:
                    pass
                self.preview_placeholder.hide()
            self._embedded_once = True
            # 仅在“新嵌入”时做一次布局稳定后的多次重设，避免每个 tick 都新建定时器
            self._schedule_preview_resize()
            # 新嵌入时先同步一次尺寸；后续尺寸由容器 Resize 事件负责，避免每 tick 跨进程查询
            self._scrcpy.resize_to(target)
        return True

    def _schedule_preview_resize(self):
        """在布局稳定后分多次重设 scrcpy 尺寸；复用同一个定时器，避免长期运行累积"""
        if getattr(self, "_resize_timer", None) is None:
            self._resize_timer = QTimer(self)
            self._resize_timer.setSingleShot(False)
            self._resize_timer.timeout.connect(self._do_preview_resize)
        self._resize_tick = 0
        self._resize_timer.start(60)

    def _do_preview_resize(self):
        self._resize_tick += 1
        if self._scrcpy.hwnd:
            self._scrcpy.resize_to(self._preview_target_widget())
        # 重试若干次后停止（定时器对象保留以便复用，不再反复新建）
        if self._resize_tick >= 8 and self._resize_timer:
            self._resize_timer.stop()

    def _tick_embed(self):
        if self._closing:
            return
        if not self._connected or self._busy_state:
            return
        if not self._scrcpy.is_alive():
            now = time.time()
            if now < getattr(self, "_preview_next_start", 0.0):
                return
            prev_ts = getattr(self, "_preview_start_ts", 0.0)
            if prev_ts and (now - prev_ts) < 5.0:
                self._preview_fail_count = getattr(self, "_preview_fail_count", 0) + 1
            else:
                self._preview_fail_count = 0
            self._preview_start_ts = now
            ok, msg = self._scrcpy.start()
            if not ok:
                self._preview_fail_count += 1
            if self._preview_fail_count > 0:
                delay = min(30.0, 2.0 ** min(self._preview_fail_count, 4))
                self._preview_next_start = now + delay
            return
        self._preview_fail_count = 0
        if not self._scrcpy.found:
            self._scrcpy.find_window()
        if self._scrcpy.hwnd:
            if _window_hung(self._scrcpy.hwnd):
                return
            if not self._scrcpy._aspect_ready:
                self._scrcpy._capture_aspect()
                if not self._scrcpy._aspect_ready:
                    return
            self._ensure_embedded()
            # 低频纠偏：若某些情况漏掉容器 Resize（切页/全屏回来等）导致尺寸不对，
            # 每隔约 2 秒校正一次；resize_to 内部无变化时不会 MoveWindow，不闪烁
            now = time.time()
            if (now - getattr(self, "_last_preview_fix", 0.0) >= 2.0
                    and getattr(self, "_fullscreen_win", None) is None):
                self._last_preview_fix = now
                try:
                    self._scrcpy.resize_to(self._preview_target_widget())
                except Exception:
                    pass

    def _start_preview(self):
        if self._closing:
            return
        if not self._scrcpy.proc:
            # 设备重新连接/主动启动预览时清零退避，保证能立刻拉起
            self._preview_fail_count = 0
            self._preview_next_start = 0.0
            ok, msg = self._scrcpy.start()
            if not ok:
                self._status.showMessage(f"启动预览失败: {msg}")

    def _stop_preview(self):
        # 录制进程是独立的，设备断开/停预览前先把它优雅收尾
        if getattr(self, "_recording", False) or getattr(self, "_recorder_proc", None) is not None:
            self._stop_recording(silent=True)
        if getattr(self, "_fullscreen_win", None) is not None:
            self._exit_preview_fullscreen()
        self._embedded_once = False
        self.preview_placeholder.show()
        sc = self._scrcpy
        if sc is None:
            return
        # 通知窗口关闭，真正的等待/兜底清理放到后台线程，避免卡住界面
        if sc.hwnd:
            try:
                _user32.PostMessageW(ctypes.c_void_p(sc.hwnd), 0x0010, 0, 0)
            except Exception:
                pass
        self._preview_next_start = time.time() + 1.0
        if sc.proc is None and not sc.hwnd:
            sc.stop()
            return

        def _bg_stop():
            try:
                sc.stop()
            except Exception:
                pass

        threading.Thread(target=_bg_stop, daemon=True).start()

    # ---------- 录屏 ----------
    def _update_record_ui(self, recording, path=None):
        self._recording = recording
        if recording:
            self.btn_record.setText("■ 停止录屏")
            base = os.path.basename(path) if path else ""
            self.lbl_record_state.setText("● 录制中：%s" % base)
            self.lbl_record_state.setStyleSheet("color:#f38ba8; font-size:12px; font-weight:bold;")
        else:
            self.btn_record.setText("● 开始录屏")
            self.lbl_record_state.setText("")
            self.lbl_record_state.setStyleSheet("color:#f9e2af; font-size:12px;")

    def _toggle_record(self):
        if getattr(self, "_recording", False):
            self._stop_recording()
            return
        if not getattr(self, "_connected", False):
            QMessageBox.warning(self, "提示", "设备未连接，无法录屏")
            return
        desktop = _desktop_dir()
        default = os.path.join(desktop, "设备录屏_%s.mp4" % datetime.now().strftime("%Y%m%d_%H%M%S"))
        path, _ = QFileDialog.getSaveFileName(self, "保存录屏文件", default, "MP4 视频 (*.mp4)")
        if not path:
            return
        if not path.lower().endswith(".mp4"):
            path += ".mp4"
        self._start_recording(path)

    def _recorder_hwnd(self):
        if not getattr(self, "_recorder_title", None):
            return 0
        try:
            return _user32.FindWindowW(None, self._recorder_title) or 0
        except Exception:
            return 0

    def _cleanup_recorder(self, only_proc=None, job=None):
        if only_proc is not None and self._recorder_proc is not only_proc:
            # 状态已被新一次录屏占用：只关闭旧 Job 句柄，不动新录屏状态
            if job is not None:
                try:
                    ctypes.windll.kernel32.CloseHandle(job)
                except Exception:
                    pass
            return
        j = job if job is not None else getattr(self, "_recorder_job", None)
        if j:
            try:
                ctypes.windll.kernel32.CloseHandle(j)
            except Exception:
                pass
            if self._recorder_job is j:
                self._recorder_job = None
        self._recorder_proc = None
        self._recorder_title = None

    def _start_recording(self, path):
        """用独立的第二个 scrcpy 进程录屏：不影响现有预览，不重启预览。"""
        if not getattr(self, "_connected", False) or not self._scrcpy.hwnd:
            QMessageBox.warning(self, "提示", "设备未连接或预览未就绪，无法录屏")
            return
        if getattr(self, "_recorder_stopping", False) or (
                self._recorder_proc and self._recorder_proc.poll() is None):
            return
        title = "AIOT_RECORDER_%d" % int(time.time() * 1000)
        args = [SCRCPY, "--no-audio", "--window-borderless",
                "--window-title", title,
                "--window-x=-32000", "--window-y=-32000",
                "--video-bit-rate", "8M",
                "--record", path]
        try:
            env = _scrcpy_env()
            self._recorder_proc = subprocess.Popen(
                args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=env, creationflags=CREATE_NO_WINDOW)
            self._recorder_job = _assign_job_kill_on_close(self._recorder_proc)
        except Exception as e:
            self._recorder_proc = None
            QMessageBox.warning(self, "录屏失败", str(e))
            return
        self._recorder_title = title
        self._record_path = path
        self._update_record_ui(True, path)
        self._status.showMessage("开始录屏（独立进程，不影响预览）：%s" % path)

        def _hide_rec():
            h = self._recorder_hwnd()
            if h:
                try:
                    _user32.ShowWindow(ctypes.c_void_p(h), 0)  # SW_HIDE
                except Exception:
                    pass
        QTimer.singleShot(400, _hide_rec)
        QTimer.singleShot(1800, self._check_recorder_started)

    def _check_recorder_started(self):
        proc = self._recorder_proc
        if not self._recording or proc is None:
            return
        if proc.poll() is not None:
            path = self._record_path
            self._cleanup_recorder(only_proc=proc, job=getattr(self, "_recorder_job", None))
            self._update_record_ui(False)
            QMessageBox.warning(
                self, "录屏失败",
                "录制进程已退出，可能设备不支持同时录制或编码异常。\n文件：%s" % (path or ""))

    def _stop_recording(self, silent=False):
        path = self._record_path
        proc = getattr(self, "_recorder_proc", None)
        job = getattr(self, "_recorder_job", None)
        self._record_path = None
        self._update_record_ui(False)

        def _notify():
            if silent:
                return
            try:
                QMessageBox.information(self, "录屏已停止", "已保存：\n%s" % (path or ""))
            except Exception:
                pass
            try:
                self._status.showMessage("录屏已保存：%s" % (path or ""))
            except Exception:
                pass

        if proc is not None:
            self._recorder_stopping = True
            try:
                self.btn_record.setEnabled(False)
            except Exception:
                pass
            h = self._recorder_hwnd()
            if h:
                try:
                    _user32.PostMessageW(ctypes.c_void_p(h), 0x0010, 0, 0)  # WM_CLOSE 优雅收尾
                except Exception:
                    pass

            def _bg():
                try:
                    proc.wait(timeout=6.0)
                except Exception:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    try:
                        proc.wait(timeout=3)
                    except Exception:
                        pass

                def _finish():
                    self._recorder_stopping = False
                    try:
                        self.btn_record.setEnabled(True)
                    except Exception:
                        pass
                    self._cleanup_recorder(only_proc=proc, job=job)
                    _notify()

                try:
                    self._defer.call.emit(_finish)
                except Exception:
                    _finish()

            threading.Thread(target=_bg, daemon=True).start()
        else:
            self._cleanup_recorder()
            _notify()

    # ---------- 全屏预览 ----------
    def _enter_preview_fullscreen(self):
        if getattr(self, "_fullscreen_win", None) is not None:
            return
        if not (getattr(self, "_connected", False) and self._scrcpy and self._scrcpy.hwnd):
            QMessageBox.information(self, "提示", "设备未连接或预览未就绪，无法全屏")
            return
        fs = PreviewFullscreenWindow(self)
        fs.closed.connect(self._exit_preview_fullscreen)
        self._fullscreen_win = fs
        try:
            parent_hwnd = int(fs.winId())
            _make_child(self._scrcpy.hwnd)
            _user32.SetParent(ctypes.c_void_p(self._scrcpy.hwnd), ctypes.c_void_p(parent_hwnd))
            _user32.ShowWindow(ctypes.c_void_p(self._scrcpy.hwnd), 5)
        except Exception:
            pass
        fs.showFullScreen()
        fs.raise_()
        fs.activateWindow()
        fs.setFocus()
        self._embedded_once = True
        QTimer.singleShot(50, self._resize_scrcpy_to_current)

    def _exit_preview_fullscreen(self):
        fs = getattr(self, "_fullscreen_win", None)
        if fs is None:
            return
        self._fullscreen_win = None
        try:
            if self._scrcpy and self._scrcpy.hwnd:
                parent_hwnd = int(self.preview_container.winId())
                _make_child(self._scrcpy.hwnd)
                _user32.SetParent(ctypes.c_void_p(self._scrcpy.hwnd), ctypes.c_void_p(parent_hwnd))
                _user32.ShowWindow(ctypes.c_void_p(self._scrcpy.hwnd), 5)
        except Exception:
            pass
        try:
            fs.closed.disconnect()
        except Exception:
            pass
        fs.hide()
        fs.deleteLater()
        try:
            _user32.SetForegroundWindow(int(self.winId()))
        except Exception:
            pass
        self.activateWindow()
        QTimer.singleShot(50, self._resize_scrcpy_to_current)

    # ---------- slots ----------
    def _on_status(self, connected):
        if getattr(self, "_closing", False):
            return
        self._connected = connected
        if connected:
            self.status_label.setText("● 已连接")
            self.status_label.setProperty("class", "")
            self.status_label.setStyle(self.status_label.style())
            for b in (self.btn_install, self.btn_dl_logs, self.btn_dl_screen_logs):
                b.setEnabled(True)
            self._status.showMessage("设备已连接")
            self._start_preview()
        else:
            self.status_label.setText("● 未连接")
            self.status_label.setProperty("class", "off")
            self.status_label.setStyle(self.status_label.style())
            for b in (self.btn_install, self.btn_dl_logs, self.btn_dl_screen_logs):
                b.setEnabled(False)
            self._stop_preview()
            self._status.showMessage("设备已断开，正在尝试重新连接...")

    def eventFilter(self, obj, ev):
        # 预览容器自身尺寸一变，立即同步嵌入的 scrcpy 窗口，避免拖拽时画面跟窗不齐
        if obj is getattr(self, "preview_container", None) and ev.type() == QEvent.Resize:
            if getattr(self, "_fullscreen_win", None) is None:
                sc = getattr(self, "_scrcpy", None)
                if getattr(self, "_connected", False) and sc is not None and sc.hwnd:
                    try:
                        sc.resize_to(self.preview_container)
                    except Exception:
                        pass
        # 日志解析容器尺寸变化时，延迟合并同步嵌入的解析工具窗口
        if obj is getattr(self, "decode_container", None) and ev.type() == QEvent.Resize:
            self._schedule_decode_resize()
        return super().eventFilter(obj, ev)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._connected and self._scrcpy.hwnd:
            QTimer.singleShot(50, self._resize_scrcpy_to_current)
        if getattr(self, "_decoder", None) and self._decoder.hwnd:
            self._schedule_decode_resize()

    def moveEvent(self, e):
        super().moveEvent(e)

    def closeEvent(self, e):
        # 幂等：关闭流程只走一次
        if getattr(self, "_closing", False):
            e.accept()
            return
        # 标记正在关闭，屏蔽迟到/残留的 status 信号再次拉起 scrcpy
        self._closing = True
        # 记录本程序启动的 scrcpy/录屏进程 PID，退出时只清理它们，避免误杀用户自己的 scrcpy
        kill_pids = []
        try:
            sc0 = getattr(self, "_scrcpy", None)
            if sc0 is not None and sc0.proc is not None:
                kill_pids.append(sc0.proc.pid)
        except Exception:
            pass
        try:
            rp0 = getattr(self, "_recorder_proc", None)
            if rp0 is not None:
                kill_pids.append(rp0.pid)
        except Exception:
            pass
        # 立刻隐藏主窗口：用户点关闭后窗口立即消失，后续收尾全部快速/非阻塞
        try:
            self.hide()
        except Exception:
            pass
        # 停止定时器（防止关闭期间任何回调再拉起窗口/进程）
        for tname in ("_decode_timer", "_resize_timer", "_embed_timer"):
            t = getattr(self, tname, None)
            if t is not None:
                try:
                    t.stop()
                except Exception:
                    pass
        self._resize_timer = None
        # 嵌入工具（日志解析）：只发 WM_CLOSE，不等待进程退出（Job 会随进程清理）
        try:
            if getattr(self, "_decoder", None):
                self._decoder.request_close()
        except Exception:
            pass
        # scrcpy 预览：只发送关闭消息，不等待
        try:
            sc = getattr(self, "_scrcpy", None)
            if sc is not None and sc.hwnd:
                _user32.PostMessageW(ctypes.c_void_p(sc.hwnd), 0x0010, 0, 0)
        except Exception:
            pass
        # 若正在录屏：最多等 0.5 秒让 mp4 收尾，超时直接结束，避免关闭卡顿
        try:
            proc = getattr(self, "_recorder_proc", None)
            if proc is not None and proc.poll() is None:
                h = self._recorder_hwnd()
                if h:
                    try:
                        _user32.PostMessageW(ctypes.c_void_p(h), 0x0010, 0, 0)
                    except Exception:
                        pass
                try:
                    proc.wait(timeout=0.5)
                except Exception:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
            if getattr(self, "_recording", False):
                self._cleanup_recorder()
                self._update_record_ui(False)
                self._record_path = None
        except Exception:
            pass
        # 停止内置 TFTP 服务（非阻塞，不等待线程结束；进程退出会释放端口）
        try:
            if getattr(self, "_tftp", None) is not None:
                self._tftp.stop()
                self._tftp = None
        except Exception:
            pass
        # 强制终结设备监控线程（避免它 emit status 重启 scrcpy 或阻塞退出）
        try:
            self._monitor.stop()
            self._monitor.terminate()
        except Exception:
            pass
        # 后台立即终止本程序启动的 scrcpy 及其子进程——不阻塞主线程
        try:
            import threading
            if kill_pids:
                threading.Thread(
                    target=lambda ps=list(kill_pids): [kill_scrcpy_tree(p) for p in ps],
                    daemon=True).start()
        except Exception:
            for p in kill_pids:
                try:
                    kill_scrcpy_tree(p)
                except Exception:
                    pass
        # 关闭串口后台线程
        try:
            self._serial_close()
        except Exception:
            pass
        super().closeEvent(e)
        # 兜底：极短延迟后强制退出进程（窗口已隐藏，用户体感立即关闭）
        try:
            import threading
            threading.Timer(0.03, lambda: os._exit(0)).start()
        except Exception:
            pass

    def _busy(self, on):
        self._busy_state = on
        for b in (self.btn_install, self.btn_dl_logs, self.btn_dl_screen_logs):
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
        if not self._connected:
            QMessageBox.warning(self, "提示", "设备未连接")
            return
        dlg = None
        try:
            dlg = InstallPathDialog(self)
            if dlg.exec() != QDialog.Accepted:
                return
            apk = dlg.apk_path()
        except Exception as e:
            QMessageBox.warning(self, "错误", "选择安装包出错：%s" % e)
            return
        finally:
            if dlg is not None:
                try:
                    dlg.deleteLater()
                except Exception:
                    pass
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
        if not self._connected:
            QMessageBox.warning(self, "提示", "设备未连接")
            return
        choice = self._pick_client_log_app()
        if choice is None:
            return
        _name, dev_dir, local_name = choice
        self._busy_on = "download_logs"
        # 客户端日志可能需要 adb root；宽限一段时间，避免 adbd 重启被误判为设备断开
        try:
            self._monitor.ignore_disconnect_until = time.time() + 15
        except Exception:
            pass
        self._run_async(
            "download_logs",
            lambda dd=dev_dir, ln=local_name: DeviceManager.download_today_logs(dd, ln),
            self._on_download_logs_done)

    def _pick_client_log_app(self):
        """弹窗选择客户端日志来源 App（微影鱼探app / hikchart），取消返回 None"""
        dlg = QDialog(self)
        dlg.setWindowTitle("客户端日志下载")
        dlg.setMinimumWidth(400)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        title = QLabel("请选择要下载哪个 App 的当天日志")
        title.setStyleSheet("color:#94e2d5; font-size:15px; font-weight:bold;")
        lay.addWidget(title)
        tip = QLabel("日志将下载到桌面对应文件夹（按当天日期筛选）。")
        tip.setStyleSheet("color:#a6adc8; font-size:12px;")
        lay.addWidget(tip)
        chosen = {"v": None}
        for name, dev_dir, local_name in self.CLIENT_LOG_APPS:
            row = QHBoxLayout()
            b = QPushButton(name)
            b.setObjectName("BtnDlLogs")
            b.setMinimumHeight(40)
            b.clicked.connect(
                lambda checked=False, n=name, d=dev_dir, l=local_name:
                (chosen.__setitem__("v", (n, d, l)), dlg.accept()))
            row.addWidget(b, 1)
            lay.addLayout(row)
        btns = QHBoxLayout()
        btns.addStretch()
        b_cancel = QPushButton("取消")
        b_cancel.setObjectName("BtnShot")
        b_cancel.clicked.connect(dlg.reject)
        btns.addWidget(b_cancel)
        lay.addLayout(btns)
        accepted = (dlg.exec() == QDialog.Accepted)
        choice = chosen["v"]
        dlg.deleteLater()
        return choice if accepted else None

    def on_download_screen_logs(self):
        if not self._connected:
            QMessageBox.warning(self, "提示", "设备未连接")
            return
        self._busy_on = "download_screen_logs"
        try:
            self._monitor.ignore_disconnect_until = time.time() + 15
        except Exception:
            pass
        self._run_async(
            "download_screen_logs",
            lambda: DeviceManager.download_today_logs(
                "/storage/emulated/0/smlog/", "微影鱼探屏幕日志"),
            self._on_download_logs_done)

    def _on_download_logs_done(self, ok, result):
        # download_today_logs 返回 (ok, msg)；失败分支可能直接是字符串
        if isinstance(result, tuple):
            real_ok, msg = result
        else:
            real_ok, msg = ok, result
        if real_ok:
            QMessageBox.information(self, "完成", msg)
        else:
            QMessageBox.warning(self, "下载失败", msg)
