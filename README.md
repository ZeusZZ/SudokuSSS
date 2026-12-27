# zzdd.site 官网

仓库名保留为 SudokuSSS。本站使用 Nginx 直接提供静态页面，网站根目录为 `/var/www/sudokusss`。主站文件沿用现有路径。服务器上的独立应用 `/docstore` 继续由原代理处理。

| 内容 | 维护位置 |
| --- | --- |
| 主站、站点域名和广告声明 | 本仓库的 `index.html`、`CNAME`、`app-ads.txt` |
| SudokuSSS 介绍、隐私、条款、支持和图标 | 本仓库的 `sudokusss.html`、`privacy.html`、`terms.html`、`support.html`、`icon.png` |
| Pane 官网页面、翻译、下载地址 | [MirrorApp](https://github.com/ZeusZZ/MirrorApp) 的 `website/` |
| Pane 发布文件和对应规则 | 此处的 `pane/` 和 `nginx/pane.conf`，由同步脚本生成并提交 |
| DocStore 迁移、Supabase 备份、发布与回滚 | [迁移和恢复手册](docs/docstore.md) |
| FamilySchedule 发布、创建家长账号和回滚 | [独立发布手册](docs/family-schedule.md) |
| 域名配置 | [nginx/docstore.conf](nginx/docstore.conf) |
| 上传、备份、验收、回滚 | [操作手册](docs/zzdd-site-update.md) |

## 在另一台电脑上使用

建议把 SudokuSSS、MirrorApp、FamilySchedule 和 DocStore 放在同一目录。在 SudokuSSS 仓库根目录执行命令。脚本也能从上一级目录找到原有的两层布局。无需移动仓库或修改 SourceTree。若有多份同名仓库，脚本会停止，可在当前终端指定绝对路径。只需指定有歧义或放在其他位置的仓库。

```bash
export MIRROR_SOURCE="$HOME/Code/MirrorApp"
export FAMILY_SOURCE="$HOME/Code/FamilySchedule"
export DOCSTORE_SOURCE="$HOME/Code/DocStore"
```

无需同步本地 .env、密钥、构建目录和 dist。各电脑单独配置 SSH，应用发布读取指定仓库已提交的 HEAD。

## SSH 登录与连接提示

官网、FamilySchedule、DocStore 的上传与执行通过 [OpenSSH 连接复用](https://man.openbsd.org/ssh_config#ControlMaster)共享一次登录。每次命令单独创建私有控制目录，退出时关闭该连接，异常中断时主连接空闲 60 秒后自动退出。不会保存密码，也不会修改用户 SSH 配置。已有 SSH 密钥或主机别名仍可使用。sudo、双因素认证和新建家长账号的密码可能另行提示。

遇到 post-quantum 警告可以在 Mac 上执行以下只读检查。使用实际 SSH 地址或别名。

```bash
bash scripts/check-ssh.sh "$SERVER"
```

检查只显示本机版本、该主机的客户端混合密钥交换选项、服务器 RPM 版本和 sshd 配置中的混合密钥交换选项。sshd -T 读取磁盘配置，可能与当前运行的服务不同。参见 [OpenSSH 官方说明](https://www.openssh.com/pq.html)。如无共同选项，先确认系统支持的 OpenSSH 更新和配置，再另行安排维护。不要为消除提示直接覆盖或重启远程 sshd。

## 一键发布与回滚

在 Mac 上进入 SudokuSSS 仓库根目录，将服务器地址换成自己的 SSH 登录地址。首次发布建议先预检。

```bash
SERVER='root@你的阿里云公网IP'
bash scripts/publish.sh "$SERVER" --sync-pane --dry-run
bash scripts/publish.sh "$SERVER" --sync-pane
```

只发布网站仓库中已有的内容时，省略 `--sync-pane`。如需一起更新 SudokuSSS 的隐私、条款和支持页面，加上 `--with-pages`。该选项会用仓库中的三份 HTML 覆盖线上对应文件，默认保留它们。服务器会备份差异、合并更新、按需检查及重载 Nginx，并从服务器本机验收 HTTPS。验收失败会尝试恢复备份。

需要撤销最近一次成功发布时，单独执行下面的命令。

```bash
bash scripts/rollback.sh "$SERVER"
```

预检、按编号回滚、适用范围及手动上传 ZIP 的用法见[操作手册](docs/zzdd-site-update.md)。脚本仅处理自己创建的备份。运行 `python3 -m unittest discover -s scripts` 可在本地模拟发布和回滚。

## 更新 Pane

使用 Python 3.9 或更高版本，无需安装依赖。将 MirrorApp 和 SudokuSSS 放在同一父目录。修改 `MirrorApp/website/config.json` 或对应文案后，从 SudokuSSS 仓库根目录运行以下命令。

```sh
python3 scripts/site.py --sync-pane
git status --short
```

脚本先运行 Pane 官网测试，再从同级仓库的当前工作区构建并同步，最后生成增量 ZIP。若发现已经废弃的文件，脚本会列出文件名，请确认后单独处理。不要手改 `pane/`，也不要把 DMG 或本机配置放入该目录。安装包由下载域名单独托管。

在 MirrorApp 提交源码变更，在 SudokuSSS 提交发布结果。同步与打包不会执行 Git 提交、推送或服务器操作。

## 只更新主站或 SudokuSSS

本仓库保存了最新同步的 Pane，因此单独检出本仓库也能打包。下列命令按需选择。

```sh
python3 scripts/site.py
python3 scripts/site.py --full
```

- 默认生成 `dist/zzdd-site-deploy.zip`，与现有增量部署流程兼容。
- `--with-pages` 生成 `dist/zzdd-site-pages.zip`，包含三份说明页，可一键发布和回滚。
- `--full` 生成 `dist/zzdd-site-full.zip`，额外包含根目录的三份 SudokuSSS 正文和图标。更新图标时使用完整包。

部署时只把包内 `sudokusss/` 的内容合并到网站根目录。`nginx/` 放在网站目录之外。若规则未改，无需重载 Nginx。新旧 SudokuSSS 网址共用一份正文，旧链接的停用步骤见操作手册第 7 节。

运行 `python3 scripts/test_site.py` 可以在临时目录中验证独立打包、三种 ZIP 的文件清单和 Pane 页面的 Nginx 路径。

## 日芽与衣格 · 2026-12-26

主站新增 DaySprout 和 FoldNest，随首页语言进入对应子站。中文显示「日芽」「衣格」，其他语言使用英文名。各子站与 Pane 使用相同的 14 种语言路径，英语使用应用根路径，简体用 zh，繁体用 zh-Hant。每种语言均有首页、support、privacy、terms。下载按钮在配置 App Store ID 后生成。订阅和广告仅在隐私政策与使用条款中说明，通用条款在 `scripts/showcase/locales.json` 中维护。首页演示读取各应用 `website/content` 内的 `demo` 文案、应用本地化标签、`website/demo.js` 和 `website/assets/demo-*.png`。插画变更后可先单独运行 `bash scripts/showcase/render.sh ../DaySprout --demo` 或 `bash scripts/showcase/render.sh ../FoldNest --demo` 重绘素材，再按下方步骤构建站点。

### 只更新日芽和衣格的网站

生成器根据 `site.css` 和 `demo.js` 的内容分别生成网址版本参数。更新样式或交互时请重建并一并提交 HTML 和相应资源，避免浏览器在新页面沿用旧缓存。离线预览使用相对文件路径。

在 SudokuSSS 仓库根目录执行。前两步在本地生成两站及离线预览并检查素材，保留 AppStore 文案。已同步最新提交且未修改应用输入时，可以直接预检发布。预检会发送 ZIP 到服务器并显示差异，核对后再执行最后一行。

```bash
python3 scripts/showcase/build.py --site-only
python3 scripts/showcase/validate.py
SERVER='root@你的阿里云公网IP'
bash scripts/publish.sh "$SERVER" --dry-run
bash scripts/publish.sh "$SERVER"
```

发布脚本会打包本仓库的整站增量，包含已提交的 Pane 静态文件。仅更新这两款应用时省略 `--sync-pane`。核对 [日芽](https://zzdd.site/daysprout/zh)、[衣格](https://zzdd.site/foldnest/zh)、各自的隐私与支持页及 [app-ads.txt](https://zzdd.site/app-ads.txt)。回滚流程见上文。下载按钮读取各应用 website/config.json 的 appId，未填写时隐藏。

### 重建官网和商店资料

应用仓库的 website/content、website/assets、website/config.json 是输入。完整生成会覆盖两个应用的 metadata 和预览，并保留已有 release.json 的联系人、订阅及首发状态等设置。商店文案使用各应用根目录的 `bash AppStore/upload.sh` 单独校验和上传。本仓库 scripts/showcase 中的 locales.json、site.css、build.py、Render.swift 和 gallery.html 负责公共文案、页面与素材构建。修改这两套站点时，在本仓库执行下列命令。若仓库不在同一层，可分别设置 DAYSPROUT_SOURCE 和 FOLDNEST_SOURCE。

```sh
# 仅在需要更新商店图片和插画时执行这两行
bash scripts/showcase/render.sh ../DaySprout
bash scripts/showcase/render.sh ../FoldNest
python3 scripts/showcase/build.py
python3 scripts/showcase/validate.py
python3 scripts/site.py
python3 -m unittest discover -s scripts
```

请分别提交两套应用的输入、商店资料、离线预览，以及本站的 daysprout 和 foldnest。独立打包不需要应用仓库。打包时将两个新站的路由合并进 ZIP 内的 nginx/pane.conf，原始 nginx/pane.conf 仍由 Pane 独立生成。手动部署也应使用 ZIP 内的合并文件。脚本会检查页面、插画与样式，继续沿用原有备份和回滚流程。此次没有更改服务器。
