"""深色主题（Catppuccin Mocha 风格）。"""

DARK_STYLE = """
QMainWindow, QWidget#Root { background-color: #1e1e2e; color: #cdd6f4; }
QLabel#Title { color: #94e2d5; font-size: 18px; font-weight: bold; }
QLabel#SubTitle { color: #a6adc8; font-size: 11px; }
QLabel#StatusText { color: #a6e3a1; font-size: 12px; }
QLabel#StatusText.off { color: #f38ba8; }
#PreviewBg { background-color: #11111b; border: 1px solid #313244; border-radius: 10px; }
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
            color: #cdd6f4; selection-background-color: #89b4fa; selection-color: #11111b;
            padding: 6px 8px; font-size: 12px; }
QLineEdit:focus { border-color: #89b4fa; background-color: #11111b; }
QLabel { color: #cdd6f4; }
QLabel#DevLabel { color: #cdd6f4; font-weight: bold; }
QCheckBox { color: #cdd6f4; font-size: 12px; spacing: 6px; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #89b4fa; border-radius: 3px; background: #11111b; }
QCheckBox::indicator:checked { background: #89b4fa; }
QStatusBar { background-color: #181825; color: #a6adc8; }
QProgressBar { background-color: #11111b; border: none; border-radius: 6px; height: 10px; text-align: center; }
QProgressBar::chunk { background-color: #89b4fa; border-radius: 6px; }
QComboBox { background-color: #313244; border: 1px solid #45475a; border-radius: 6px;
            color: #cdd6f4; padding: 5px 10px; font-size: 12px; min-height: 20px; }
QComboBox:hover { border-color: #89b4fa; }
QComboBox:focus { border-color: #89b4fa; }
QComboBox QAbstractItemView { background-color: #1e1e2e; color: #cdd6f4; border: 1px solid #45475a;
                              selection-background-color: #89b4fa; selection-color: #1e1e2e; outline: 0; }

QListWidget { background-color: #11111b; border: 1px solid #45475a; border-radius: 6px; color: #cdd6f4; }
QListWidget::item { padding: 5px 8px; }
QListWidget::item:hover { background-color: #313244; }
QListWidget::item:selected { background-color: #89b4fa; color: #1e1e2e; }

QMenu { background-color: #181825; color: #cdd6f4; border: 1px solid #45475a; padding: 4px; }
QMenu::item { padding: 6px 20px; border-radius: 4px; }
QMenu::item:selected { background-color: #313244; }
QMenu::separator { height: 1px; background: #313244; margin: 4px 8px; }

QToolTip { background-color: #181825; color: #cdd6f4; border: 1px solid #45475a; padding: 4px 6px; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #45475a; border-radius: 4px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #585b70; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #45475a; border-radius: 4px; min-width: 24px; }
QScrollBar::handle:horizontal:hover { background: #585b70; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QPushButton#BtnShot { background-color: #45475a; border-color: #585b70; color: #cdd6f4; }
QPushButton#BtnShot:hover { background-color: #585b70; }

/* ---- 弹窗（QMessageBox / QDialog）：统一深色，避免与主界面割裂 ---- */
QMessageBox { background-color: #1e1e2e; }
QMessageBox QLabel { color: #cdd6f4; font-size: 13px; }
QMessageBox QPushButton { background-color: #313244; color: #cdd6f4; border: 1px solid #45475a;
                          border-radius: 6px; padding: 6px 16px; font-size: 13px; min-width: 64px; }
QMessageBox QPushButton:hover { background-color: #45475a; }
QMessageBox QPushButton:pressed { background-color: #585b70; }
QDialog { background-color: #1e1e2e; }
QDialog QLabel { color: #cdd6f4; font-size: 13px; }
QDialog QLineEdit { background-color: #11111b; color: #cdd6f4; border: 1px solid #45475a;
                    border-radius: 6px; padding: 6px 10px; font-size: 13px;
                    selection-background-color: #89b4fa; selection-color: #11111b; }
QDialog QLineEdit:focus { border-color: #89b4fa; }
QDialog QPushButton { background-color: #313244; color: #cdd6f4; border: 1px solid #45475a;
                      border-radius: 6px; padding: 6px 16px; font-size: 13px; min-width: 64px; }
QDialog QPushButton:hover { background-color: #45475a; }
QDialog QPushButton:pressed { background-color: #585b70; }
"""
