# windows-pingfang-font

把 Windows（10/11，无需管理员权限）的字体换成 **苹方 / PingFang SC**（苹果平方字体）：

- 下载并安装苹方 SC 的 6 个字重（OTF，当前用户级安装）
- 把 Windows 传统界面字体（标题栏 / 菜单 / 对话框 / 状态栏 / 消息框 / 图标文字）从微软雅黑换成苹方
- 把 `Microsoft YaHei` / `Microsoft YaHei UI` 做字体替换映射，让显式请求雅黑的旧程序也用苹方
- 一键回滚到改动前的字体设置

全部是纯 Python 标准库脚本，改的是 `HKCU` 注册表，不需要管理员、不替换系统文件。

## 用法

```bash
# 1) 安装苹方 SC 字体（默认 6 个字重；只装常用可加 --styles Regular Medium Semibold）
python scripts/install_pingfang.py

# 2) 把 Win32 界面字体换成苹方（先自动备份原始设置到 %LOCALAPPDATA%\windows-system-font\backup.json）
python scripts/apply_system_font.py
python scripts/apply_system_font.py --face "PingFang SC" --weight 500   # 觉得细就用 Medium 字重

# 3) 回滚
python scripts/revert_system_font.py
```

可选参数：

- `install_pingfang.py`：`--styles`, `--family`, `--dest`, `--workdir`, `--no-broadcast`
- `apply_system_font.py`：`--face`, `--weight`（400/500/600）, `--backup`, `--no-live`
- `revert_system_font.py`：`--backup`, `--no-live`

## 适用范围与限制（先看清楚，别期待「全系统变苹方」）

| 区域 | 是否生效 |
|---|---|
| 传统 Win32 程序的标题栏、菜单、对话框、状态栏、消息框 | ✅ 生效（重开窗口后） |
| 显式请求 `Microsoft YaHei` / `Microsoft YaHei UI` 的旧程序 | ✅ 通过 FontSubstitutes 映射到苹方 |
| 开始菜单、任务栏、设置、通知中心（Win10/11 硬编码 Segoe UI） | ❌ 改不了 |
| UWP / WinUI / 打包商店应用 | ❌ 多数不受影响 |
| 浏览器网页里的中文 | 一般仍按网页/浏览器自己的字体设置走 |

注意：

- 已打开的窗口需要重新打开；要让资源管理器/所有窗口都刷新，注销重登最稳妥（或重开 `explorer.exe`）。
- 苹方在 Windows ClearType 渲染下 9pt 会偏细、发灰；如果觉得细，用 `--weight 500`（会匹配同家族的 Medium）甚至 `600`。
- 字体是苹果专有字体（苹方），本仓库**不附带字体文件**，脚本从第三方 GitHub 镜像（`ZWolken/PingFang`，Windows 可直接安装的 OTF 版）下载。仅供个人本机使用，请不要把字体文件再分发或用于商业素材打包。

## 原理

1. **装字体**：字体文件拷到 `%LOCALAPPDATA%\Microsoft\Windows\Fonts\`，在 `HKCU\Software\Microsoft\Windows NT\CurrentVersion\Fonts` 添加值（名字 `<Family> <Style> (OpenType)`，数据是完整路径），然后广播 `WM_FONTCHANGE`。
   - 下载后校验 `OTTO` sfnt 头、`name` 表 family 名和字节数，防止拿到半截文件或冒名文件。
2. **改系统界面字体**：`HKCU\Control Panel\Desktop\WindowMetrics` 里 6 个 `REG_BINARY` 值是 92 字节的 `LOGFONTW`（28 字节头 + 32 个 UTF-16LE WCHAR）。只替换偏移 28..92 的字体名、保留字号和字重。
3. **让当前会话立即生效**：`SystemParametersInfo(SPI_SETNONCLIENTMETRICS)` + `SPI_SETICONTITLELOGFONT`，再发 `WM_SETTINGCHANGE("WindowMetrics")`。
   - 坑：`SPI_SETNONCLIENTMETRICS` 会**同步**通知所有顶层窗口，遇到卡死窗口能阻塞几分钟（实测 >300s，注册表/会话其实已经改完）。脚本把它放在 daemon 线程里执行，轮询回读确认字体已生效就退出，不等待广播结束。

## 验证

- `apply_system_font.py` 运行后会回读当前会话字体并打印 `[live] menu='PingFang SC' caption='PingFang SC'`。
- `install_pingfang.py` 运行后会通过 GDI 实际加载字体，打印 `GDI resolved 'PingFang SC' -> '苹方-简'`（本地化名），并逐字重打印注册表条目和字节数。

## 回滚

```bash
python scripts/revert_system_font.py
```

备份文件是首次 `apply_system_font.py` 时自动保存的原始 `WindowMetrics` + `FontSubstitutes`，脚本不会覆盖已有备份。也可以直接到 `%LOCALAPPDATA%\windows-system-font\backup.json` 查看/保存。

## 相关

- 同类 GUI 工具：[Tatsu-syo/noMeiryoUI](https://github.com/Tatsu-syo/noMeiryoUI)（同样改 WindowMetrics，可作对照）
- 字体下载源：[ZWolken/PingFang](https://github.com/ZWolken/PingFang)
- Hermes 桌面端自己的界面字体由 `desktop.font_family` 控制（`hermes config set desktop.font_family "PingFang SC"`），改完需要重启桌面端；详见 `docs/SKILL.md`。
