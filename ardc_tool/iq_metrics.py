# -*- coding: utf-8 -*-
"""
图像质量客观评价工具
评估预览画质的 5 项指标基线：
1. 清晰度 (拉普拉斯方差)
2. 色彩丰富度/饱和度
3. 信噪比 (中值滤波噪声估计的 SNR)
4. 亮度均匀性 (分块亮度标准差)
5. 有效锐度 (边缘强度占比, SFR 近似)
"""
import sys
import subprocess
import numpy as np
import cv2

ADB = r"D:\Software\platform-tools\adb.exe"
CREATE_NO_WINDOW = 0x08000000


def grab_frame():
    """通过 adb 抓取设备当前屏幕帧 (原始 PNG)"""
    r = subprocess.run([ADB, "exec-out", "screencap", "-p"],
                       capture_output=True, creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        return None
    data = np.frombuffer(r.stdout, np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    return img


def analyze(img, label=""):
    if img is None:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    res = {}

    # 1. 清晰度: 拉普拉斯方差
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    res['sharpness_lapvar'] = round(float(lap.var()), 1)

    # 2. 信噪比: 用中值滤波分离噪声
    median = cv2.medianBlur(gray, 5)
    noise = cv2.absdiff(gray, median)
    noise_level = float(noise.mean())
    signal_level = float(gray.mean())
    snr_db = 20 * np.log10((signal_level + 1e-6) / (noise_level + 1e-6))
    res['snr_db'] = round(snr_db, 2)

    # 3. 色彩丰富度: HSV 饱和度均值
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    res['color_sat_mean'] = round(float(hsv[:, :, 1].mean()), 1)

    # 4. 亮度均匀性: 分成 6x6 块, 各块亮度均值标准差
    block_h, block_w = h // 6, w // 6
    block_means = []
    for i in range(6):
        for j in range(6):
            block = gray[i*block_h:(i+1)*block_h, j*block_w:(j+1)*block_w]
            block_means.append(float(block.mean()))
    res['luma_uniformity_std'] = round(float(np.std(block_means)), 1)

    # 5. 有效锐度/边缘强度: 高梯度像素占比 (Sobel)
    sobel_x = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
    sobel_y = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
    mag = cv2.magnitude(sobel_x, sobel_y)
    strong_edges = np.sum(mag > 50) / (h * w)
    res['edge_density'] = round(float(strong_edges * 100), 2)

    res['dims'] = f"{w}x{h}"
    return res


def report(img, tag):
    res = analyze(img, tag)
    if not res:
        return
    print(f"\n=== {tag} ===")
    print(f"  分辨率: {res['dims']}")
    print(f"  清晰度(拉普拉斯方差): {res['sharpness_lapvar']}")
    print(f"  信噪比(SNR dB): {res['snr_db']}")
    print(f"  色彩饱和度均值: {res['color_sat_mean']}")
    print(f"  亮度均匀性(块std): {res['luma_uniformity_std']}")
    print(f"  边缘密度(%): {res['edge_density']}")
    # 保存供后续对比
    cv2.imwrite("baseline_%s.png" % tag, img)


if __name__ == "__main__":
    img = grab_frame()
    if img is None:
        print("抓帧失败")
        sys.exit(1)
    report(img, "current")