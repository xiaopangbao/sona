"""对话框：设备路径选择、APK 安装选择。"""
import os
import shlex

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout,
)

from winutil import adb_cmd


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
            parts = raw.split(None, 7)
            if len(parts) < 8 or not parts[0].startswith(("d", "l", "-")):
                continue
            perms = parts[0]
            name = parts[7].strip()  # 保留带空格的文件名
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
            base = self._normalize(self._cwd)
            self._cwd = self._normalize((base.rstrip("/") + "/" + name) or "/")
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
            base = self._normalize(self._cwd)
            return (base.rstrip("/") + "/" + item.data(0x0100)) or "/"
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
