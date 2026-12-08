# Foundation Sunshine — Windows ARM64 (骁龙 X Elite / WoA) 便携版使用说明

本版本基于 `AlkaidLab/foundation-sunshine` 最新主干原生编译（全 PE 文件均为 `ARM64 / 0xAA64`），并内置了针对高通骁龙平台优化的双硬件编码器与原生控制面板。

## 快速上手

1. 解压后先直接运行根目录的 **`sunshine.exe`**（首次调试建议在普通用户权限下运行，勿运行 `install_portable.bat` 里的 x64 驱动脚本）。
2. 如需桌面托盘与现代控制面板，再运行 **`assets\gui\sunshine-gui.exe`**（需系统已自带 Edge WebView2 Runtime）。
3. 浏览器访问 Web UI（默认 `https://localhost:47990`），进入 **显示 → 编码器与码率**：
   - 默认“自动”模式在 ARM64 上会自动优先探测并选用 **`Native MFT (mf_native)`**（低延迟异步 D3D11 Media Foundation，已内置高通 `CameraRecord` CFR 防丢帧修复，支持 H.264 与 HEVC SDR）。
   - 也可在网页编码器卡片中手动切换为 **`Media Foundation (mediafoundation)`**（FFmpeg MF）或 **`软件编码 (software)`**。

## 驱动与外设支持（不破系统签名）

本压缩包**不包含**任何需要关闭安全启动（Secure Boot）或开启 Windows 测试签名（`testsigning`）的内核驱动。虚拟显示器直接内置随包编译签名的原生 ARM64 组件：

- **内置虚拟显示器 (`ZakoVDD v0.18.2` ARM64 + 原生 `ARM64/nefconw.exe`)**：
  `ZakoVDD` 为 UMDF 2 (`IddCx`) 纯用户态驱动（无 `.sys` 内核模块），可直接与核心及 `sunshine-gui.exe` 控制面板联动：
  - 打开 **`assets\gui\sunshine-gui.exe`** → **虚拟显示器** 页面即可**一键安装 / 修复**（会自动将随包的 `ZakoVDD.cer` 公钥导入本机受信任根证书与受信任发布者存储），或以管理员身份运行根目录下的 `scripts\install-vdd.bat`。
  - 安装完成后支持串流动态建屏/销屏、自定义分辨率与刷新率下发，以及锁屏/UAC 共享纹理直采。
  - 若你是自建 Fork CI，建议生成一张自己的 10 年代码签名证书 Base64 写入仓库 Secrets（`SIGNING_CERT_PFX` 与 `SIGNING_CERT_PASSWORD`），以固定每次发版的公钥指纹：
    ```powershell
    $pwd = Read-Host -Prompt 'PFX Password' -AsSecureString
    $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject 'CN=My Foundation WoA ZakoVDD' -KeyExportPolicy Exportable -KeyAlgorithm RSA -KeyLength 2048 -HashAlgorithm SHA256 -CertStoreLocation 'Cert:\CurrentUser\My' -NotAfter (Get-Date).AddYears(10)
    $pfx = Join-Path $env:TEMP 'zako-vdd-cert.pfx'
    Export-PfxCertificate -Cert $cert -FilePath $pfx -Password $pwd | Out-Null
    [Convert]::ToBase64String([IO.File]::ReadAllBytes($pfx)) | Set-Clipboard
    Write-Host 'Copied SIGNING_CERT_PFX Base64 to clipboard. Remember to clean up TEMP PFX and Cert:\CurrentUser\My.'
    ```
- **模拟手柄 (`ViGEmBus`) & DualSense 原生 USB/IP (`usbip-win2`)**：
  以管理员身份打开 PowerShell，运行本目录下的安装助手（脚本会自动从上游下载官方签名 ARM64 安装包，并校验 SHA-256 与 Authenticode 数字签名）：
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\drivers\install-signed-arm64-drivers.ps1 -All
  ```
- **虚拟鼠标**：未包含 x64 的 `ZakoVirtualMouse`，Sunshine 会自动回退到系统原生 `SendInput` 路径，桌面与常规游戏可直接使用。
