# -*- coding: utf-8 -*-
"""截取 scrcpy 嵌入预览窗口的实际显示画面并做质量分析"""
import ctypes
import ctypes.wintypes
import sys
import numpy as np
import cv2

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

def find_window(title):
    return user32.FindWindowW(None, title)

def find_child(main_title, child_title=None, child_class="SDL_app"):
    """在主窗口的子窗口中查找 SDL_app (scrcpy 嵌入)"""
    top = user32.FindWindowW(None, main_title)
    if not top:
        return None
    # 遍历子窗口
    found = [None]
    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, lparam):
        cls_buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls_buf, 64)
        if cls_buf.value == child_class:
            found[0] = hwnd
            return False
        return True
    user32.EnumChildWindows(ctypes.c_void_p(top), cb, 0)
    return found[0]

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]

def grab_window(hwnd):
    """抓取指定窗口客户区图像"""
    if not hwnd:
        return None
    r = ctypes.wintypes.RECT()
    user32.GetClientRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
    w, h = r.right, r.bottom
    if w <= 0 or h <= 0:
        return None
    hdc = user32.GetDC(ctypes.c_void_p(hwnd))
    memdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(memdc, bmp)
    gdi32.BitBlt(memdc, 0, 0, w, h, hdc, 0, 0, 0x00CC0020)  # SRCCOPY
    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0  # BI_RGB
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    img = np.frombuffer(buf, np.uint8).reshape(h, w, 4)
    img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(ctypes.c_void_p(hwnd), hdc)
    return img

def analyze(img, label):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    sharp = float(lap.var())
    median = cv2.medianBlur(gray, 5)
    noise = cv2.absdiff(gray, median)
    snr = 20*np.log10((float(gray.mean())+1e-6)/(float(noise.mean())+1e-6))
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    sat = float(hsv[:,:,1].mean())
    bh, bw = h//6, w//6
    bm=[]
    for i in range(6):
        for j in range(6):
            bm.append(float(gray[i*bh:(i+1)*bh, j*bw:(j+1)*bw].mean()))
    luma_std = float(np.std(bm))
    sobel_x = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
    sobel_y = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
    mag = cv2.magnitude(sobel_x, sobel_y)
    edge = float(np.sum(mag>50)/(h*w)*100)
    print(f"=== {label} ===")
    print(f"  窗口尺寸: {w}x{h}")
    print(f"  清晰度: {round(sharp,1)}")
    print(f"  信噪比dB: {round(snr,2)}")
    print(f"  色彩饱和度: {round(sat,1)}")
    print(f"  亮度均匀性: {round(luma_std,1)}")
    print(f"  边缘密度%: {round(edge,2)}")
    cv2.imwrite("snapshot_%s.png" % label, img)

if __name__ == "__main__":
    hwnd = find_child("设备控制台", child_class="SDL_app")
    if not hwnd:
        print("未找到 scrcpy 嵌入窗口")
        sys.exit(1)
    print("找到 scrcpy 窗口 hwnd:", hwnd)
    img = grab_window(hwnd)
    if img is None:
        print("抓取失败")
        sys.exit(1)
    analyze(img, "scrcpy_view")