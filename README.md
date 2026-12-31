<p align="center"><img src="docs/logo.svg" width="64" alt="SparkMate"></p>

# SparkMate 火花助手

Windows 桌面上的抖音火花管理工具。可以查看最近会话与重燃进度，给多个好友安排提醒或定时消息，再从任务列表展开会话核对结果。

[下载 Windows x64 安装包](https://github.com/sunchang06/SparkMate/releases/latest) · [项目主页和公告](https://sunchang06.github.io/SparkMate/) · [反馈问题](https://github.com/sunchang06/SparkMate/issues)

![SparkMate 的任务与会话界面，均为模拟数据](docs/tasks.png)

## 开始使用

1. 使用 Windows 10 或 11 x64，准备好 [Microsoft Edge WebView2 运行时](https://developer.microsoft.com/microsoft-edge/webview2/)。从 Releases 下载 `SparkMate-Setup-版本号-x64.exe`。当前安装包未签名，可使用 PowerShell 的 `Get-FileHash` 与同一发布中的 `SHA256SUMS.txt` 对照。
2. 退出运行中的 SparkMate，再运行安装程序。可以浏览或输入安装目录，选择是否创建桌面快捷方式。默认位置为 `%LOCALAPPDATA%\Programs\SparkMate`，仅当前用户可用。
3. 从首页登录抖音，在「消息预设」组合文字与表情。到「续火花」选择好友、预设、执行时间和提醒或自动发送方式。首次使用可先设置提醒。
4. 电脑需要保持唤醒，定时执行需要客户端运行并登录。错过的计划不会补发。网页状态和网络可能影响执行，看到「待核实」时请先检查对应会话，避免重复发送。

**沿用源码版数据**　先退出原程序并备份 `private_data`，再从开始菜单打开「SparkMate → 选择原数据目录」。选择「是」并指定包含 `tasks.db` 的原文件夹。客户端会直接读写该目录，并恢复原有定时计划。请保留此目录。选择「否」可切回默认目录 `%LOCALAPPDATA%\SparkMate\UserData`。升级与卸载均保留用户数据。

**安装选项**　请选择当前用户可写的空文件夹或原安装位置。升级时会自动填入原目录。首次安装默认勾选桌面快捷方式，取消勾选后仍可从开始菜单打开程序。若 Windows 限制写入卸载注册项，可从开始菜单打开「卸载 SparkMate」，也可运行安装目录中的 `Uninstall.exe`。

## 功能

- **首页**　查看登录状态、当日安排、七日趋势、火花状态、版本提示和公告。分别统计已发出和已提醒的任务，区分自动发送与手动发送。
- **定时任务**　批量编辑、暂停、检索任务。将今天已提醒的任务改为稍后自动发送时，默认从明天开始，也可确认今天执行。已发送或结果待核实的任务不会因此重发。
- **消息会话**　展开会话后，点击好友分享的视频可在独立窗口播放。最近会话异常时会保留缓存并尝试恢复。网页有变化时请以抖音官方客户端为准。
- **消息预设**　组合多条文字与表情，使用当前账号可读取的表情列表和本机预览缓存。
- **运行日志**　按时间、类别和关键字查询执行细节，折叠重复记录或同一批任务。
- **版本与更新**　启动后在后台检查，之后约每 4 小时检查一次，失败后约 30 分钟再试。可在设置中手动检查、关闭自动检查或修改更新源。选择「跳过此版本」后不再主动提示该版，手动检查仍可查看。

从 1.0.x 升级需要先退出旧版，运行一次 1.1.0 或更新版本的安装包。之后，使用官方更新源的安装版可在更新卡片点击「立即更新」。助手从项目 Releases 下载安装包，核对 SHA-256 后在原目录准备新版，退出、替换程序文件、自检并重启。安装时不修改数据目录或快捷方式。新版自检失败会尝试恢复旧版。安装包目前没有代码签名。

收起下载窗口后不会自行重启，回到首页或设置点击「安装并重启」即可。任务正在执行、即将到点或登录和聊天窗口仍打开时，请稍后再安装。源码运行及自定义更新源仅支持查看发布页。

![首页仪表盘，均为模拟数据](docs/dashboard.png)

## 隐私与使用边界

这是独立开源项目，与抖音官方无关。程序通过本机 WebView2 与抖音网页交互，需遵守平台规则，并尊重收件人的意愿。请勿用于骚扰或发送未经同意的批量消息。平台更新可能导致部分功能暂时不可用。

登录资料、任务、头像、表情与会话缓存位于本机数据目录。更新检查只请求公开的 JSON 文件，不附带任务、账号或聊天内容。清理缓存可在设置中完成。提交 Issue 前请移除真实昵称、二维码、聊天内容、日志、数据库和登录信息。

## 从源码运行

在 Windows x64 安装带 Tk 的 Python 3.13 和 Go 1.22 或更高版本。在仓库根目录执行以下 PowerShell 命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Push-Location go_core
go build -trimpath -buildvcs=false -ldflags="-s -w" -o sparkcore.exe .
Pop-Location
.\.venv\Scripts\python.exe main.py
```

源码启动入口为 `main.py`，数据保存在仓库内被忽略的 `private_data`。安装版入口为 `client_entry.py`。两个入口共用单实例锁。Go 进程负责计时与部分图像处理，平台会话操作按顺序执行。

## 构建安装包

安装支持 Unicode 的 NSIS 3，将 `makensis.exe` 所在目录加入 PATH。使用 64 位 Python 和 Go 执行以下命令。

```powershell
.\.venv\Scripts\python.exe -m pip install PyInstaller==6.22.3
.\.venv\Scripts\python.exe installer/build.py
```

构建脚本编译 Go 辅助进程，并通过 PyInstaller 和 NSIS 生成 `release` 目录中的安装包与校验文件。可分别使用 `--app-only` 和 `--setup-only`。运行 `dist\SparkMate\SparkMate.exe --self-test` 可进行隔离启动自检，成功退出码为 0。

## 发布更新和公告

GitHub Pages 使用 `main` 分支的 `/docs` 目录。网站和客户端共用 [docs/feed.json](docs/feed.json)。

- **发公告**　在 `notices` 添加一项，填写唯一的 `id`、日期 `date`、标题 `title` 和正文 `body`。使用纯文本，日期格式为 YYYY-MM-DD。只发公告无需改版本号，提交后等待 Pages 部署和客户端下次检查即可。
- **发新版**　同步修改 `release_feed.py` 中的 `VERSION` 与 `docs/feed.json` 中的三段式版本号，更新日期、标题、说明和 `url`。可在 `changes` 中按组填写 `title` 和纯文本数组 `items`。用本仓库的构建脚本打包，在正式版标签（例如 `v1.1.0`）下上传 `SparkMate-Setup-1.1.0-x64.exe` 与 `SHA256SUMS.txt`，核对后再上线新版 feed。应用内下载只使用 `update_download.py` 中指定的官方仓库。
- **自行托管**　设置中可改用自己的 HTTPS 地址。也可清空地址，仅显示内置公告。开发测试支持本机回环 HTTP。JSON 文件最大 128 KiB，最多 40 条公告。

## 许可证

项目代码使用 [MIT License](LICENSE)。允许修改、商用及闭源分发衍生版本，须保留版权和许可声明。第三方组件适用各自的许可证，WebView2 Loader 的声明见 [LICENSE.txt](webview/LICENSE.txt) 和 [NOTICE.txt](webview/NOTICE.txt)。
