---
name: windows-system-font-customization
description: "Use when 改 Windows 系统/界面字体（如换苹方）或装用户级字体。"
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [windows]
metadata:
  hermes:
    tags: [windows, font, pingfang, system-ui, registry, macos-look]
---

# Windows 系统字体换装（苹方等，无需管理员）

## When to Use

- 用户问「Win 能不能把系统字体换成苹方/苹果字体」「字体怎么换了没效果」。
- 要把下载的字体装到当前用户（无管理员权限）并让 Windows 应用可见。
- 把 Windows 传统界面（标题栏/菜单/对话框）字体换成指定字体。

## 边界（先讲清楚）

- Windows 不自带苹方（PingFang，苹果专有字体）。想装可下 GitHub 上可在 Windows 用的 OTF 版（如 `ZWolken/PingFang` 仓库，`PingFangSC-*.otf` 6 字重）；raw 慢时用 `https://gh-proxy.com/https://raw.githubusercontent.com/...` 前缀加速（实测 MB/s 级）。提醒版权仅限本机自用。
- 系统 UI 字体修改只覆盖 **Win32 界面层**（标题栏、菜单、对话框、消息框、状态栏、大多数传统应用）。Win10/11 的**开始菜单、任务栏、设置、通知中心硬编码 Segoe UI，改不了**；UWP/WinUI 应用多数不受影响。要如实告知用户，不要承诺「全系统变苹方」。
- 苹方在 Windows 的 ClearType 下 9pt 偏细发灰；需要更粗可把 `lfWeight` 从 400 提到 500（同 family 会匹配到 Medium 字重）。

## 装字体（当前用户级，无需管理员）

1. 把字体文件拷到 `%LOCALAPPDATA%\Microsoft\Windows\Fonts\`。
2. 写注册表 `HKCU\Software\Microsoft\Windows NT\CurrentVersion\Fonts`，值名 `<Family> <Style> (OpenType)`，REG_SZ 值=字体文件的**完整路径**。
3. 广播 `WM_FONTCHANGE`（0x001D）到 `HWND_BROADCAST`（`SendMessageTimeoutW`）。
4. 验证（别用安装脚本进程里的 `EnumFontFamiliesExW` 当唯一依据，它可能仍不列新字体）：
   - WPF：`powershell -NoProfile -Command "Add-Type -AssemblyName PresentationCore; [System.Windows.Media.Fonts]::SystemFontFamilies | ? Source -like '*PingFang*'"` → `PingFang SC`。
   - Chromium：canvas `measureText` 对比 `"PingFang SC"` 与不存在的字体名，宽度不同即已解析。
   - 装前先校验字体真伪/名称：读 OTF `name` 表（sfnt 头 `OTTO`，nameID 1/2/4/6）确认 family 是 `PingFang SC`；下载后核对字节数完整（curl 超时可能留下半截文件，用 `-o` + 校验 size）。

## 改系统界面字体（HKCU WindowMetrics）

1. 备份 `HKCU\Control Panel\Desktop\WindowMetrics` 的 6 个 REG_BINARY 值到 JSON：`CaptionFont`、`SmCaptionFont`、`MenuFont`、`StatusFont`、`MessageFont`、`IconFont`。每项是 92 字节 LOGFONTW：5 个 LONG（lfHeight, lfWidth, lfEscapement, lfOrientation, lfWeight）+ 8 个 BYTE + 偏移 28..92 的 32 个 WCHAR 字体名。zh-CN Win10 默认全是 `Microsoft YaHei UI`，lfHeight=-12，lfWeight=400。
2. 保留字号/字重，只把偏移 28..92 替换为目标 family 名（UTF-16LE 补零到 64 字节）。
3. 写 `HKCU\Software\Microsoft\Windows NT\CurrentVersion\FontSubstitutes`：`Microsoft YaHei` → 目标字体、`Microsoft YaHei UI` → 目标字体（让显式请求雅黑的旧程序也映射过去）。
4. 让当前会话立即生效（不注销也生效）：
   - `SPI_GETNONCLIENTMETRICS`（0x29）取 `NONCLIENTMETRICSW`，把 lfCaptionFont/lfSmCaptionFont/lfMenuFont/lfStatusFont/lfMessageFont 换成步骤 2 的 LOGFONT，再 `SPI_SETNONCLIENTMETRICS`（0x2A）带 `SPIF_UPDATEINIFILE|SPIF_SENDCHANGE`（0x3）。
   - `IconFont`：`SPI_SETICONTITLELOGFONT`（0x22）。
   - **这个调用会同步广播给所有顶层窗口，遇到卡死窗口能阻塞数分钟（曾把 300s 的 execute_code 超时打死）；注册表其实已写入，调用放后台/短超时或直接靠注销生效，不要以为失败。**
5. 验证：新进程 `SPI_GETNONCLIENTMETRICS` 回读字体名；GDI `CreateFontIndirectW(lfFaceName="PingFang SC")` + `GetTextFaceW` 返回本地化名（如「苹方-简」）且 `GetGlyphIndicesW` 对中文返回非 0。
6. 已开窗口需重开；全部生效要注销重登（或重启 explorer.exe，任务栏会闪一下）。

## 回滚

- 用备份 JSON 恢复 6 个 REG_BINARY、删除新增的 FontSubstitutes 值，再重发 
  `SPI_SETNONCLIENTMETRICS` 或注销。
- 同类机制的现成 GUI 工具是 `Tatsu-syo/noMeiryoUI`（同样改 HKCU WindowMetrics）；但脚本化直接写注册表更可控，不必依赖它。

## 与 Hermes 配套

- 换完系统字体后，Hermes 桌面端字体另由 `desktop.font_family` 控制（见 hermes-agent 技能的 configuration 参考）；该配置只在其启动或 Settings 保存时读取，命令行改完需重启 Hermes 桌面端，且 Electron 进程启动时缓存系统字体表。
