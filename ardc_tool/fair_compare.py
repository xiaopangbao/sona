# -*- coding: utf-8 -*-
"""公平对比：scrcpy 预览窗口 vs 无损设备帧(缩放到同尺寸)"""
import ctypes
import ctypes.wintypes
import subprocess
import sys
import numpy as np
import cv2

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
ADB = r"D:\Software\platform-tools\adb.exe"


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


def grab_window(hwnd):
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
    gdi32.BitBlt(memdc, 0, 0, w, h, hdc, 0, 0, 0x00CC0020)
    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w; bmi.biHeight = -h; bmi.biPlanes = 1
    bmi.biBitCount = 32; bmi.biCompression = 0
    buf = ctypes.create_string_buffer(w*h*4)
    gdi32.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    img = np.frombuffer(buf, np.uint8).reshape(h, w, 4)
    img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    gdi32.DeleteObject(bmp); gdi32.DeleteDC(memdc)
    user32.ReleaseDC(ctypes.c_void_p(hwnd), hdc)
    return img


def grab_device():
    r = subprocess.run([ADB, "exec-out", "screencap", "-p"],
                       capture_output=True, creationflags=0x08000000)
    img = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR)
    return img


def analyze(img, label):
    if img is None:
        print(label, "None")
        return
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
    bm = [float(gray[i*bh:(i+1)*bh, j*bw:(j+1)*bw].mean()) for i in range(6) for j in range(6)]
    sobel_x = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
    sobel_y = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
    mag = cv2.magnitude(sobel_x, sobel_y)
    edge = float(np.sum(mag > 50)/(h*w)*100)
    print("%-18s %dx%d 清晰度=%8.1f SNR=%6.2f dB 饱和=%6.1f 均匀=%5.1f 边缘=%5.2f%%" %
          (label, w, h, sharp, snr, sat, np.std(bm), edge))
    return sharp


if __name__ == "__main__":
    # 找到 scrcpy
    top = user32.FindWindowW(None, "设备控制台")
    shwnd = [None]
    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(h, lp):
        buf = ctypes.create_unicode_buffer(32)
        user32.GetClassNameW(h, buf, 32)
        if buf.value == "SDL_app":
            shwnd[0] = h
            return False
        return True
    user32.EnumChildWindows(ctypes.c_void_p(top), cb, 0)

    scimg = grab_window(shwnd[0])
    print("scrcpy 预览 hwnd:", shwnd[0])
    if scimg is None:
        print("抓取 scrcpy 失败")
        sys.exit(1)
    analyze(scimg, "scrcpy预览(实际显示)")

    dev = grab_device()
    if dev is not None:
        # 公平: 把无损设备帧缩放到同尺寸
        dev_resized = cv2.resize(dev, (scimg.shape[1], scimg.shape[0]),
                                 interpolation=cv2.INTER_LANCZOS4)
        analyze(dev_resized, "无损帧-缩放同尺寸")
        # PSNR: 有损 vs 无损(同尺寸)
        psnr = cv2.PSNR(dev_resized, scimg)
        print("PSNR(scrcpy 预览 vs 无损帧) = %.2f dB" % psnr)