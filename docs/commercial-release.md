# 商业发行指南（安装包、默认应用、许可合规与代码签名）

本文对应 **LuHui播放器 2.0.0**。所有许可结论由 `tools/audit_commercial_licenses.py` 对**实际便携包/安装目录**
读取包内 `.dist-info`、运行随包 `mpv.exe -version` / `ffmpeg.exe -version` 实测得出，不靠印象。本文是工程合规清单，不替代律师意见。

## 一、两条商业路线

### 路线 A：GPL-3.0 开源合规下收费销售 —— **现在就能卖**

GPL-3.0 明确允许收费分发（FSF 官方立场）。你卖的是「开箱即用的安装包、默认应用一键接入、持续维护与支持」；须履行：

1. **提供完整对应源码**：本包根目录 `SOURCE.txt` + `SOURCE-STAMP.json`（精确 git commit）+ `licenses/` 许可全文已随包分发；安装器把它们放进 `{app}`，源码仓公开可查同一 commit。
2. **第三方二进制如实披露**：随包 `mpv.exe`（`v0.41.0-1101-g5d85ba5fb`）与 `ffmpeg.exe`（`N-127213-g2da55bf59`）均为 **GPLv3** 构建（实测 `--enable-gpl --enable-version3`），`SOURCE.txt` 给出固定 commit 的源码归档与 `zhongfly/mpv-winbuild` 构建脚本仓库地址。**不得**把 GPL 二进制说成 LGPL。
3. **不加额外限制**：不能加 DRM/加密锁/禁止逆向或再分发条款。可对安装包/更新服务/支持收费，不能限制 GPL 授予的权利。
4. 不得未经授权使用 Dolby / DTS / HDR10 / Hi-Res 等认证金标；AAC-LC 核心专利多数已到期，全球销售前建议做一次目标国家 FTO 快速核查。

`python tools/audit_commercial_licenses.py "<包目录>"` 退出码 0 即上述随包交付义务全部满足；输出 Markdown 报告可直接入合规档案。

### 路线 B：闭源商业授权（卖授权码、不公开源码）—— **当前不能直接闭源**

`--strict-closed-source` 会列出必须处理的阻塞项（实测）：

| 阻塞项 | 现状 | 处理方案 |
|---|---|---|
| 项目自有代码 | `GPL-3.0-only` | 版权全部自有前提下可双许可/改闭源；混入第三方 GPL 片段须重写 |
| **PyQt5 5.15.10** | **GPL-3.0**（Riverbank 发行版） | 换 Riverbank 商业授权，或迁移到 LGPL 绑定（PySide6/Qt for Python LGPL-3.0）+ 动态链接合规（允许用户替换 Qt 库） |
| **Qt 5.15.2**（conda 构建） | LGPL-3.0/GPL-3.0 双许可 | 本包按 GPL-3.0 分支随整包分发；闭源路线须走 LGPL 合规（动态链接、附许可与源码获取方式、允许替换）或购买 Qt 商业授权 |
| **mpv.exe / ffmpeg.exe** | **GPLv3** 构建（链接 libx264/libx265 等 GPL 库） | 闭源版不得随包捆绑 GPL 构建；改为不捆绑（首次运行引导用户自行下载官方组件，许可主体变为用户）或取得各权利方商业授权/自研解码路线 |
| `psutil` | BSD-3-Clause | 可直接闭源（保留 Notice） |
| Noto 字体 | SIL OFL 1.1 | 可直接闭源（保留 OFL 文本，不单独售卖字体） |

## 二、Inno Setup 安装包（重要许可提示）

### 编译器版本必须注意

- **Inno Setup 6.5.4**（`jrsoftware/issrc` tag `is-6_5_4`，安装包经 Authenticode 校验为 `Pyrsys B.V.` 签名）为经典 Inno Setup License，明确允许 **including commercial applications**，且 ISCC 启动横幅**没有**非商用字样——本项目用它实测编译出可交付安装包。
- **Inno Setup 6.7.4**（2026-10）实测 ISCC 横幅打印 `Non-commercial use only`；虽然其 `license.txt` 仍保留旧版宽泛措辞，但为规避商业分发争议，**默认不要用 6.7+ 编译商业发布的安装器**；若已购买 Inno Setup 商业授权则可使用新版（`packaging/build_installer.ps1` 检测到横幅含 `Non-commercial use only` 时会拒绝编译并给出原因，除非显式改脚本）。

### 构建流程

```powershell
# 1) 便携目录 + 哈希 + SBOM +（可选）确定性 ZIP
python packaging\build_portable.py --zip
# 2) 编译安装器（自动找 ISCC.exe，或 -Iscc 指定 6.5.4 路径）
powershell -ExecutionPolicy Bypass -File packaging\build_installer.ps1 -PythonExe <你的Python>\python.exe -Iscc <tools>\inno654\ISCC.exe
# 有代码签名证书时（强烈建议商业发布使用 OV/EV 证书 + RFC3161 时间戳）：
#   -CertificatePath <安全路径>\cert.pfx（密码放环境变量或证书存储，绝不入库）
```

产物：`dist\LuHuiPlayer-Setup-2.0.0.exe`（LZMA2/ultra64 固实压缩）+ `.sha256`。

### 安装器行为（`packaging/installer.iss`）

- **按用户安装免管理员**：默认装到 `%LOCALAPPDATA%\Programs\LuHuiPlayer`（用户可写，便携数据 `data\` 与 `截图\` 正常落在程序旁）。
- **官方默认应用接入**：写入 `HKCU\Software\Classes\Applications\LuHui播放器.exe\Capabilities`（`FileAssociations` 覆盖 25 种视频/播放列表格式）、`HKCU\Software\RegisteredApplications`（值名 `LuHuiPlayer`）、各扩展名 `OpenWithProgids` 与 ProgID `LuHuiPlayer.Media`；**绝不写 `UserChoice`**，不改任何扩展名的默认值——用户在「设置 → 应用 → 默认应用」里搜 LuHui播放器 自行勾选（设置页内置「Windows 默认应用设置…」按钮直达）。
- **不把音频格式抢走**：只登记视频与 `.m3u/.m3u8/.pls` 本地播放列表，不登记 `.mp3/.flac` 等音频格式。
- **卸载保留用户资产**：卸载器只删除安装时写入的程序文件与上述 HKCU 注册项；`{app}\data\`（设置/进度/媒体库）与 `{app}\截图\` 以及用户导出的 GIF 不受影响。脚本中**不存在** `[UninstallDelete]` 删 `{app}` 的条目。
- **简中向导不依赖第三方安装包**：`packaging/lang/ChineseSimplified.isl`（官方 6.7.4 标签的社区维护简体中文翻译，UTF-8 + BOM）已随仓库提交，`.iss` 用 `#if FileExists` 兜底到英文；干净机器无需另下语言文件。

### 代码签名（降低 SmartScreen 拦截）

未签名的安装器会触发 SmartScreen 蓝色警告，直接影响付费转化。建议购买 OV/EV 代码签名证书（或 Azure Trusted Signing），签名安装器后再签名 `LuHui播放器.exe` 与 `ISCC` 产出的卸载器（或让 ISCC 编译时注入签名工具），并 `signtool verify /pa` 复验。SmartScreen 信誉按证书累积，持续用同一证书签名发布 1–2 个版本后拦截显著减少；**不要用自签名证书对外售卖**。

## 三、运行与安全边界

- **本地播放**：命令行/拖放/资源管理器参数经 `main.resolve()` → `player.expand()` → `open_files()` 三次校验 `os.path.exists`，`http(s)://` 等网络 URI 自然不成立，不联网、不抓源、不碰 DRM。
- **内核 IPC 安全（实测）**：`mpv.exe` 以独立子进程运行，`--input-ipc-server=\\.\pipe\luhui-<pid>` 的命名管道 DACL 实测仅为「当前用户 SID + 当前登录会话 SID」可访问；当前 mpv 0.41 的 JSON IPC `command-list` 中 `run`/`subprocess`/`load-script` 已不可用，且 `--no-config` 不加载用户脚本。
- **单实例管道**：`main.listen()` 在 `listen()` 之前设置 `QLocalServer.UserAccessOption`，只允许同 Windows 用户连接；转交协议按长度分帧、丢弃半截帧、nonce 去重。
- **GLSL shader 白名单**：`app/engine/shaders.py` 只接受内置档位 id，路径做 realpath 前缀约束，配置文件里写任意路径只会回退关闭，不会把外部文件递给 mpv `glsl-shaders`。

## 四、常见 FAQ

- **Q：设置页「注册到系统默认应用候选」和安装器重复吗？** 不重复：便携版/免安装用户也能用按钮登记 HKCU Capabilities 与打开方式；安装器负责已安装用户的首次登记与卸载清理。两者都不碰 `UserChoice`。
- **Q：为什么 `mpv.exe` 能在 `--no-config` 下被外部客户端连接？** 不能：管道 DACL 限本用户与登录会话 SID；此外 `run`/`load-script` 命令已不在 IPC 命令表（见上）。
- **Q：`torrent`/在线流？** 明确不做：本产品只播放本地文件。
