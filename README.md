# 设备控制台 2.0

面向 Android 设备（瑞芯微 RK3588 等设备）的 Windows 桌面调试控制台，基于 **Python 3.8 + PySide6** 开发，使用 PyInstaller 打包为免安装绿色版。

集成了 **scrcpy 实时预览与录屏、串口日志终端、TFTP 固件传输、日志解析工具嵌入** 等常用功能，一个软件完成设备日常调试与测试工作。

---

## 功能一览

导航栏共 4 个页面：

### 1. 设备-预览界面
- 自动检测设备连接（USB / adb），连接后自动启动并**嵌入 scrcpy 实时预览**（按画面比例居中缩放，自适应窗口大小）
- **全屏预览**（Esc / F11 / 双击退出）
- **开始/停止录屏**（独立第二个 scrcpy 进程，不影响预览，MP4 输出到桌面）
- **一键安装**：选择 APK 文件后 `adb install -r` 安装到设备
- **客户端日志下载**：弹窗选择 App，下载当天日志到桌面文件夹
  - 微影鱼探app：`/storage/emulated/0/Android/data/com.hikvision.hikmicromultiaSonar/files/logs/`
  - hikchart：`/storage/emulated/0/Android/data/com.hikvision.hikmicromultiaSonarOverSea/files/logs/`
- **屏幕日志下载**：下载 `/storage/emulated/0/smlog/` 当天日志
- **宏命令栏 + 宏管理**：常用命令组合成一键宏按钮

### 2. 设备-日志打印
- **串口终端**（MobaXterm 风格）：
  - 端口选择/刷新、波特率（9600~921600）、编码（GBK / UTF-8 / ASCII / HEX）
  - 打开/关闭串口、本地回显开关
  - 支持 `Ctrl+C`（有选中文本=复制，无选中=发送 `0x03` 中断）、`Ctrl+V`（粘贴到串口，单行不带回车、多行逐行发送）、`Ctrl+Shift+C`/`Ctrl+Insert` 复制、`Shift+Insert` 粘贴、右键菜单
  - 命令历史记录（↑/↓）、终端最多保留 20000 行
- **常用命令**按钮：弹窗选择「清屏 / prtHardInfo / ls / ifconfig」，点中即下发
- **欧盟法案**：交互式认证（自动识别 User/Password 提示并发送）
- **进入 debug 模式**：发送 `debug` 并自动捕获 5 行回显复制到剪贴板；弹窗中粘贴密码到输入框，停顿约 0.4 秒自动发送并关闭窗口
- **进入 uboot 模式**：发送 `reboot` 后连续发送 Ctrl+U（最长 90 秒），检测到 `HKVS` 自动停止；再次点击可取消
- **配置网路**：设置 u-boot 的 `serverip / ipaddr / gatewayip`（`setenv` + `saveenv`），自动记忆上次配置
- **升级**：弹窗选择升级命令（`go` / `update` / `updateb` / `upf` 或自定义），每次只发一条
- **显示日志下载**：把当前终端内容另存为 txt 文件
- **运行日志下载**：依次下发日志打包/上传命令（命令可在弹窗中修改并记忆）
- **宏命令栏**：动态显示宏按钮，点击即按行发送；宏管理可增删改

### 3. 固件-TFTP传输
- 内置 **TFTP 服务器**（tftpy，双向传输）：
  - RRQ：设备从 PC 下载文件（下载目录）
  - WRQ：设备上传文件到 PC（上传目录，默认桌面 `TFTP接收`）
- 支持选择监听地址、端口（默认 69），显示传输进度与日志
- 首次启动会请求添加 Windows 防火墙规则（UDP 入站），需要时弹一次 UAC
- 推荐并自动纠正设备侧 `serverip`（与设备同网段的本机 IP）

### 4. 日志-解析
- 内嵌日志解析工具 `mars_xlog_decoder_gui.exe`（随软件打包，无需另装）
- 首次进入页面自动启动并嵌入，支持浏览指定 exe 路径、启动/停止

---

## 系统要求

- **Windows 10 (1809) / Windows 11，64 位**（Qt 6 不支持 Windows 7/8）
- 无需安装 Python、VC++ 运行库、adb、scrcpy——**均已随包携带**
- 设备需开启「USB 调试」（adb 可正常识别）

---

## 快速开始（发布包）

1. 将 `设备控制台2.0.zip` **完整解压** 到任意目录（不要直接在压缩包里双击运行，`设备控制台2.0.exe` 需要同目录的 `_internal` 文件夹）。
2. 双击 `设备控制台2.0\设备控制台2.0.exe` 运行（普通权限即可，不需要管理员）。
3. 首次运行时的提示：
   - Windows SmartScreen「已保护电脑」→ 点「更多信息」→「仍要运行」（程序未签名）；
   - 首次启动 TFTP 时会弹一次 UAC 请求添加防火墙规则，点「是」即可；点「否」也不影响其他功能。
4. 用 USB 线连接设备，软件底部状态栏/预览页会自动显示已连接并拉起预览。

> 如需发给他人：把整个 `设备控制台2.0.zip` 发过去即可；**不要只发 exe 文件**。

---

## 使用教程

### 1. 预览与录屏
- 打开软件，默认进入「设备-日志打印」；点击「设备-预览界面」即可看到设备实时画面。
- 点击「● 开始录屏」→ 选择保存路径（默认桌面）→ 录制中按钮变为「■ 停止录屏」，再次点击结束并保存 mp4。
- 「⛶ 全屏预览」进入全屏，按 `Esc`/`F11` 或双击退出。
- 预览窗口支持鼠标操作（scrcpy 默认控制模式，点击画面等于点击设备屏幕）。

### 2. 安装 APK
- 点击「📲 一键安装」→ 选择 APK 文件（支持扫描设备已安装/目录选择）→ 确定安装。

### 3. 下载日志文件
- 点击「📥 客户端日志下载」→ 选择 `微影鱼探app` 或 `hikchart` → 日志下载到桌面以 App 命名的文件夹（按当天日期筛选）。
- 若目录受 Android 11+ 限制，会自动尝试 `adb root`（需要 userdebug/eng 版本）。
- 点击「📥 屏幕日志下载」下载 `/storage/emulated/0/smlog/` 当天日志。

### 4. 串口日志打印
1. 选择串口号、波特率（默认 115200）、编码（默认 GBK）→ 点击「打开串口」。
2. 在终端中直接键盘输入，回车发送；`Ctrl+C` 无选区时发送 `0x03` 中断设备命令；`Ctrl+V` 粘贴发送。
3. 「常用命令」：点击后选择 清屏 / prtHardInfo / ls / ifconfig。
4. 「升级」：选择 go/update/updateb/upf 或输入自定义命令。
5. 「配置网路」：设置 serverip / ipaddr / gatewayip 并保存到设备 u-boot。
6. 「进入 debug 模式」：自动执行 `debug` 并捕获输出到剪贴板 → 将密码粘贴到弹窗输入框，停顿 0.4 秒自动发送并关闭窗口。
7. 「进入 uboot 模式」：点击后发送 `reboot` 并持续发送 Ctrl+U；检测到 `HKVS` 自动停止，再点一次按钮可手动停止。
8. 「运行日志下载」：默认执行日志打包上传命令（可在弹窗中修改并自动记忆）。
9. 「宏管理」：新增/编辑/删除宏命令（支持多行），宏按钮显示在预览页和日志页，点击即按行发送。

### 5. TFTP 传输
1. 在「固件-TFTP传输」页设置「下载目录（设备←PC）」「上传目录（设备→PC）」、监听地址（0.0.0.0=全部网卡）和端口。
2. 点击「启动 TFTP」开始监听；设备端执行 `tftp` 命令从该目录拉取或上传文件。
3. 传输过程与日志会实时显示在页面中。

### 6. 日志解析
- 点击「日志-解析」页，工具会自动启动并嵌入页面；也可另行选择 `mars_xlog_decoder_gui.exe` 路径后启动/停止。

---

## 配置文件

配置保存在当前用户目录下（不随包分发）：

| 文件 | 内容 |
|---|---|
| `~/.device_console_net.json` | 配置网路记忆值（serverip/ipaddr/gatewayip） |
| `~/.device_console_serial.json` | 上次成功打开的串口号/波特率 |
| `~/.device_console_macros.json` | 宏命令列表 |
| `~/.device_console_decode.json` | 日志解析工具路径 |
| `~/.device_console_logcmds.json` | 运行日志下载命令 |

---

## 故障排查

- **启动崩溃 / 闪退**：
  - 确认已将 zip 完整解压，且 `设备控制台2.0.exe` 与 `_internal` 在同一目录；
  - 查看 `%TEMP%\设备控制台2.0_error.log`（启动阶段 + Python 异常）与 `%TEMP%\设备控制台2.0_crash.log`（原生崩溃）；
  - 确认系统为 Windows 10 1809 及以上。
- **预览看不到画面**：确认设备 USB 调试已开启、`adb devices` 能识别；首次连接点设备上的「允许 USB 调试」。
- **客户端日志下载失败**：`/Android/data` 目录在 Android 11+ 需要 `adb root`；或改用屏幕日志下载。
- **首次 TFTP 失败**：需在防火墙放行 UDP 69 入站（首次启动会弹 UAC），或手动添加规则。
- **关闭很快、进程消失**：正常设计——关闭窗口后程序立即退出，并清理本程序启动的 scrcpy 进程。
- **串口 Ctrl+C**：有选中文本时是复制，无选中时才发送中断符；要复制请先选中日志文本再按 `Ctrl+C`。

---

## 注意事项（设备侧影响）

- 本软件不会在后台执行危险设备操作；自动行为只有 `adb get-state` 轮询、scrcpy 预览（以及可选录屏）、日志读取/安装。
- 「进入 uboot 模式」「升级」「配置网路」「运行日志下载」等会直接操作设备（重启/固件/网络配置），**请确认后再点击**。
- 预览窗口默认开启 scrcpy 控制，误触预览等于点击设备屏幕；如只需观看请注意不要点击画面。
- 预览默认使用设备硬件编码器且码率较高（50M），设备负载较大时可关闭预览以释放资源。

---

## 目录结构

```
ardc_tool/
├── app.py                     # 程序入口（启动日志、崩溃日志、main）
├── main_window.py             # 主窗口：四个页面的界面与交互逻辑
├── theme.py                   # 深色主题样式
├── winutil.py                 # Win32/进程/路径辅助（API 签名、窗口探测、进程终止等）
├── core.py                    # 设备管理与后台线程（连接监视、安装/日志下载）
├── serial_console.py          # 串口终端控件、串口读取线程、uboot 发送线程
├── tftp_server.py             # 内置 TFTP 服务器（tftpy 懒加载）
├── embeds.py                  # scrcpy 预览与外部工具窗口嵌入、全屏预览窗口
├── dialogs.py                 # 对话框（设备路径选择、APK 安装选择）
├── 设备控制台2.0.spec          # PyInstaller 打包配置
├── mars_xlog_decoder/         # 内置日志解析工具（Flutter）
├── platform-tools/            # 内置 adb
└── scrcpy/                    # 内置 scrcpy（含 scrcpy-server 与依赖 DLL）
```

打包产物目录（`dist/`、`build/`）不纳入版本管理。

---

## 从源码构建

环境：Windows 64 位 + Python 3.8

```powershell
pip install PySide6==6.6.3.1 pyinstaller==6.22.2 pyserial tftpy
cd ardc_tool
python -m PyInstaller --noconfirm "设备控制台2.0.spec"
```

构建结果位于 `ardc_tool\dist\设备控制台2.0\`（onedir 模式，`设备控制台2.0.exe` + `_internal\`）。

---

## 版本

- **v2.0**：移除 SADP 模块；移除程序级管理员权限需求；启动/关闭提速；内存与稳定性加固；完善崩溃日志；USB 串口终端、TFTP、预览、日志解析功能整合。
