# 第三方组件与许可

LuHui播放器 以 **GNU General Public License v3.0** 发布（见根目录 `LICENSE` 与 `licenses/GPL-3.0.txt`）。
下列许可结论由实测读取打包二进制的 `-version` / 编译配置与本机 `.dist-info` 核对得出，不是通用模板话术。

## 运行时 / 库

| 组件 | 版本（实测） | 许可 | 说明 |
|---|---|---|---|
| PyQt5（含 SIP） | 5.15.10 | **GPL-3.0**（Riverbank Computing） | 外壳 UI。GPL 版 PyQt5 要求衍生作品同样以 GPL 发布，本项目整体以 GPL-3.0 发布。许可文本见 `licenses/GPL-3.0.txt` 与包内 `.dist-info`。 |
| Qt 5 | 5.15.2（conda 构建） | **GPL-3.0** / LGPL-3.0 双许可（本项目选 GPL-3.0 分支） | 随 PyQt5 运行；与 GPLv3 整包授权一致，未修改 Qt 源码。标准许可文本见 `licenses/LGPL-3.0.txt` 与 `licenses/GPL-3.0.txt`；源码见 `SOURCE.txt`。 |
| Python | 3.12（开发机 3.12.3） | PSF License | 解释器与标准库（vendored `libbz2`/`xz`/`zlib` 等子组件许可随各自目录/包内许可证文件）。文本见 `licenses/PSF-Python.txt`。 |
| psutil（可选，资源采样用） | 本机 dist-info 实测 | BSD-3-Clause | 只在「统计页采样资源」功能里 import，未装时不影响播放。文本见 `licenses/BSD-3-Clause.txt`。 |

## 播放与处理内核（不进入 Git 仓库，但**会进入本地构建出的便携包/安装包**）

| 组件 | 精确版本（`--version` 实测） | 本二进制实测许可 | 源码与构建脚本获取 |
|---|---|---|---|
| mpv | `v0.41.0-1101-g5d85ba5fb`（commit `5d85ba5fb314c34e9b959380265a462b87625c8c`） | mpv 本体 **GPL-2.0-or-later**；因该构建静态链入 `--enable-gpl --enable-version3` 的 FFmpeg 与 GPL 库，**随包分发的 `mpv.exe` 整体按 GPL-3.0-or-later 分发** | 源码归档与构建仓库链接见 `SOURCE.txt`；许可文本见 `licenses/GPL-2.0.txt`、`licenses/GPL-3.0.txt` |
| FFmpeg（内核内置库 + 独立 `ffmpeg.exe`） | `N-127213-g2da55bf59`（commit `2da55bf59a68801a8157ab141a487196ce3416a8`） | 实测配置含 **`--enable-gpl --enable-version3`**（含 libx264/libx265 等 GPL 组件），**`ffmpeg.exe` 整体为 GPL-3.0-or-later**（不是 LGPL！） | 精确 commit 源码归档链接见 `SOURCE.txt`；许可文本见 `licenses/GPL-3.0.txt` |
| libass / FreeType / fontconfig / HarfBuzz 等（内置于 mpv/ffmpeg） | 随 mpv 构建 | 各自宽松许可证（MIT/ISC/FreeType 等，均由 GPL 兼容许可组成） | 许可与源码信息随 mpv 上游源码归档一并提供（见 `SOURCE.txt`） |

- 调用方式：mpv 是**独立子进程**（通过 `--input-ipc-server` 命名管道与本机外壳通信，命名管道 DACL 已实测仅允许当前用户 SID 与当前登录会话 SID 访问）；`ffmpeg.exe` 也只在截图缩略图与 GIF 导出时作为独立子进程执行。
- GPL 合规要点（GPLv3 下收费销售是允许的）：随包附带 `LICENSE`、`licenses/` 许可全文、`SOURCE.txt` 精确对应源码 URL 与 `SOURCE-STAMP.json` 精确构建 commit；不加 DRM/逆向限制；不改 `UserChoice`。
- 闭源商业路线：**当前组合不能闭源**（PyQt5 GPL-3.0 + mpv/FFmpeg GPLv3）。若要闭源商用，需同时解决：自有代码改许可（版权全部自有前提下）、替换 PyQt5 为 Qt 官方商业授权（并处理 Qt GPL 模块如 QtNetwork 边界）或改 LGPL Qt 搭配动态链接、以及不捆绑 GPL 构建的 mpv/ffmpeg（改为运行时引导用户自行安装官方组件并由用户承担许可），具体见 `docs/commercial-release.md`。

## 字体（随仓库与便携版分发）

| 组件 | 许可 | 许可全文 |
|---|---|---|
| Noto Sans SC（Regular / Medium / Bold） | SIL Open Font License 1.1 | `packaging/assets/fonts/OFL.txt`（包内同时附于 `licenses/OFL-1.1.txt`） |
| Noto Serif SC（Regular / Medium） | SIL Open Font License 1.1 | `packaging/assets/fonts/OFL.txt`（同上） |

## 画质增强 GLSL 着色器

`packaging/assets/shaders/*.glsl`（双边引导细节增强）为本项目原创代码，按 GPL-3.0 随项目发布。

## 商标

mpv、FFmpeg、Qt、Python、Noto 均为各自权利人的商标或注册商标。
本项目与上述项目没有隶属或背书关系。
