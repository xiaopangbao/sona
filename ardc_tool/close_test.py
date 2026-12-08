import os, sys, time, subprocess, signal
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PySide6.QtWidgets import QApplication
import app as appmod

def count_scrcpy():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq scrcpy.exe"],
                       capture_output=True, text=True,
                       creationflags=appmod.CREATE_NO_WINDOW)
    return r.stdout.count("scrcpy.exe")

a = QApplication([])
w = appmod.MainWindow()

# 手动启动一次预览（等价于设备连接后监控触发）
print("启动前 scrcpy 数:", count_scrcpy())
w._scrcpy.start()
for _ in range(20):
    if count_scrcpy() > 0:
        break
    time.sleep(0.5)
print("启动后 scrcpy 数:", count_scrcpy())

# 触发真正的 window close（走 closeEvent 全流程）
w.close()
time.sleep(2.5)  # 等 taskkill + temp dir 释放
print("关闭后 scrcpy 数:", count_scrcpy())
print("RESULT:", "PASS" if count_scrcpy() == 0 else "FAIL")