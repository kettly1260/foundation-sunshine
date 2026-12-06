# Foundation Sunshine — Windows ARM64 (骁龙 X Elite / WoA) 便携版使用说明

本版本基于 `AlkaidLab/foundation-sunshine` 最新主干原生编译（全 PE 文件均为 `ARM64 / 0xAA64`），并内置了针对高通骁龙平台优化的双硬件编码器与原生控制面板。

## 快速上手

1. 解压后先直接运行根目录的 **`sunshine.exe`**（首次调试建议在普通用户权限下运行，勿运行 `install_portable.bat` 里的 x64 驱动脚本）。
2. 如需桌面托盘与现代控制面板，再运行 **`assets\gui\sunshine-gui.exe`**（需系统已自带 Edge WebView2 Runtime）。
3. 浏览器访问 Web UI（默认 `https://localhost:47990`），进入 **显示 → 编码器与码率**：
   - 默认“自动”模式在 ARM64 上会自动优先探测并选用 **`Native MFT (mf_native)`**（低延迟异步 D3D11 Media Foundation，已内置高通 `CameraRecord` CFR 防丢帧修复，支持 H.264 与 HEVC SDR）。
   - 也可在网页编码器卡片中手动切换为 **`Media Foundation (mediafoundation)`**（FFmpeg MF）或 **`软件编码 (software)`**。

## 驱动与外设支持（不破系统签名）

本压缩包**不包含**任何未签名或 x64 驱动，因此不会修改你的系统签名策略。如需要模拟手柄或虚拟显示器，可使用以下官方原厂签名 ARM64 驱动：

- **模拟手柄 (`ViGEmBus`) & DualSense 原生 USB/IP (`usbip-win2`)**：
  以管理员身份打开 PowerShell，运行本目录下的安装助手：
  ```powershell
  .\drivers\install-signed-arm64-drivers.ps1 -All
  ```
  （脚本会自动从上游下载对应 ARM64 官方安装包，并校验 SHA-256 与 Authenticode 数字签名。）
- **虚拟显示器**：
  由于上游 `ZakoVDD` 尚未发布签名 ARM64 版，如需虚拟屏幕且不想开启系统测试模式，请单独下载社区带 ARM64 签名的 [Virtual-Display-Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver/releases)（选择 ARM64 版本）。
- **虚拟鼠标**：未包含 x64 的 `ZakoVirtualMouse`，Sunshine 会自动回退到系统原生 `SendInput` 路径，桌面与常规游戏可直接使用。
