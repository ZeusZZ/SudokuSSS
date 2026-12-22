# zzdd.site 静态网站部署

只将包里的 `sudokusss/` 内容合并到服务器 `/var/www/sudokusss/`。配置和说明保留在网站目录外。无需上传仓库、.git 或 .next，也无需更改独立的 /docstore 服务。

- `zzdd-site-deploy.zip` 是增量包，保留服务器上的 `privacy.html`、`terms.html`、`support.html` 和 `icon.png`。
- `zzdd-site-pages.zip` 在增量包基础上加入三份 SudokuSSS 说明页。使用此包发布时，将下方命令中的文件名替换为 `zzdd-site-pages.zip`。图标仍保持原样。
- `zzdd-site-full.zip` 额外包含上述四个文件。首次建立网站或确实要替换它们时才上传这四个文件。

如果服务器已部署过同样的 Nginx 配置，仅更新 Pane 内容时，合并上传 `sudokusss/pane/` 即可。若配置发生变化，按下方说明检查并重载。

## 增量包一键部署

仅对自己构建并核对过的增量包或含说明页的更新包执行以下操作。将整个 ZIP 上传到 SSH 登录用户的家目录。需要系统 Nginx、Python 3.6+、curl 和 root 或 sudo 权限。无需解压。第一条命令预检，第二条实际发布。

```bash
sudo python3 -I "$HOME/zzdd-site-deploy.zip" --dry-run
sudo python3 -I "$HOME/zzdd-site-deploy.zip"
```

脚本从 `nginx -T` 定位唯一的 `docstore.conf`，只迁移已知的旧版站点配置。现有配置与模板不匹配时停止，请人工合并。脚本在 `/var/backups/zzdd-site/` 备份差异，按需重载 Nginx，使用本机 HTTPS 检查页面。部署或验收失败会尝试自动恢复。成功后无需再执行下方手动部署步骤。

仅在需要撤销最近一次成功发布时执行下方命令。可以先加 `--dry-run` 预览，也可在 `--rollback` 后填发布时输出的备份编号。脚本检测到发布后的其他修改或备份损坏时会停止。

```bash
sudo python3 -I "$HOME/zzdd-site-deploy.zip" --rollback
```

## 手动上传前

先把现有的域名配置、主站的 `index.html`、`sudokusss.html`、`CNAME`、`app-ads.txt` 和服务器上已有的同名 Pane 文件备份到网站目录外。确认线上两个 HTML 和网站仓库中预期的版本一致。若线上有更新，合并页面链接改动即可。

## 上传位置

| 解压后的内容 | 服务器上的目标位置 |
| --- | --- |
| `sudokusss/CNAME` | `/var/www/sudokusss/CNAME`，注意文件名大写，公开地址为 `https://zzdd.site/CNAME` |
| `sudokusss/app-ads.txt` | `/var/www/sudokusss/app-ads.txt`，公开地址为 `https://zzdd.site/app-ads.txt` |
| 整个 `sudokusss/pane/` 文件夹 | `/var/www/sudokusss/pane/`，首页为 `/var/www/sudokusss/pane/index.html` |
| `nginx/pane.conf` | `/etc/nginx/snippets/pane.conf`，按需执行 `sudo mkdir -p /etc/nginx/snippets` |
| `nginx/docstore.conf` | 用里面两个 server 块替换你贴出的这两个旧块。若使用面板，请在该域名的网站配置编辑器里替换。勿替换全局 nginx.conf，勿并存第二份相同域名配置。 |
| `sudokusss/index.html` | 规则生效后上传到 `/var/www/sudokusss/index.html`，主站首页将同时显示 SudokuSSS 和 Pane。保留原首页也可直接访问 /pane。 |
| `sudokusss/sudokusss.html` | 规则生效后上传到 `/var/www/sudokusss/sudokusss.html`，页脚的三条链接直接使用新的 `/sudokusss/...` 网址。 |

使用默认增量包时保留原有的 `privacy.html`、`terms.html`、`support.html` 和 `icon.png` 等文件。磁盘上的 HTML 文件保留扩展名。无需上传、删除或重新构建 `.next`。新配置阻止直接访问 `/.next/` 下的构建文件。独立应用的 `/docstore` 代理、端口和请求头沿用原值。

## SudokuSSS 地址迁移

| 页面 | 新网址，供官网和 App Store 使用 | 旧网址，过渡期保留 | 服务器文件，相对于网站根目录 |
| --- | --- | --- | --- |
| 隐私政策 | https://zzdd.site/sudokusss/privacy | https://zzdd.site/privacy | `privacy.html` |
| 使用条款 | https://zzdd.site/sudokusss/terms | https://zzdd.site/terms | `terms.html` |
| 技术支持 | https://zzdd.site/sudokusss/support | https://zzdd.site/support | `support.html` |

新旧网址会直接返回相同正文，均为 200。每个页面只维护一份根目录下的 HTML，无需再建一层 `sudokusss/` 目录。带有 `.html` 或尾斜杠的页面地址会 301 到对应新网址。

确认 App Store 和其他入口已换用新网址后，在域名配置中找到「SudokuSSS 旧地址」，将该段唯一的 `# return 404;` 改成 `return 404;`，再检查并重载。此时旧的三个短网址及其 `.html` 和尾斜杠形式都会返回 404。新网址仍读取原有三个 HTML 文件，请保留这些文件。恢复注释并重载即可重新启用兼容。不要删除整段配置，否则通用静态文件规则会重新提供旧的 `.html` 地址。

## 检查并重载

在服务器上执行。若服务器由面板管理，请使用同一实例的配置检查和重载功能。

```sh
sudo nginx -t && sudo nginx -s reload
```

若检查报错，先根据报错修正或恢复旧配置，检查通过后再重载。若要确认当前域名配置位于哪个文件，可在服务器执行下面的命令，查看域名所在行上方最近的配置文件路径。

```sh
sudo nginx -T 2>&1 | grep -E '^# configuration file|server_name .*zzdd[.]site'
```

## 验收

用浏览器打开各个入口并刷新。主站首页和 SudokuSSS 的页面文件在根目录，Pane 的页面在单独的 pane 目录。

| 请求 | 预期结果 |
| --- | --- |
| `/`、`/sudokusss`、`/privacy`、`/terms`、`/support` | 200，主站原有页面 |
| `/sudokusss/privacy`、`/sudokusss/terms`、`/sudokusss/support` | 200，对应 SudokuSSS 正文 |
| `/index.html`、`/sudokusss.html`、`/terms.html` | 301 到 `/`、`/sudokusss`、`/sudokusss/terms` |
| `/pane`、`/pane/terms`、`/pane/zh/privacy` | 200，Pane 的不同页面 |
| `/pane/`、`/pane/terms/index.html?from=app` | 301 到 `/pane`、`/pane/terms?from=app` |
| `/CNAME`、`/app-ads.txt` | 200，文本类型 `text/plain`，内容与上传文件一致 |
| `/pane/assets/site.css` | 200 |
| `/pane/missing` | 404 |
| `/docstore` | 保持原应用的响应 |

也可以在终端检查状态码和重定向目标。

```sh
for route in / /index.html /sudokusss /sudokusss.html /sudokusss/privacy /sudokusss/terms /sudokusss/support /privacy /terms /support /terms.html /CNAME /app-ads.txt /pane /pane/ /pane/terms '/pane/terms/index.html?from=app' /pane/zh/privacy /pane/assets/site.css /pane/missing; do
    curl -sS -o /dev/null -w '%{http_code} %{content_type} %{url_effective} %{redirect_url}\n' "https://zzdd.site$route"
done
```

在服务器上可以继续核对两个文本文件和新旧页面的内容。旧链接停用后只需核对文本文件。

```sh
set -o pipefail
for file in CNAME app-ads.txt; do
    curl -fsS "https://zzdd.site/$file" | cmp - "/var/www/sudokusss/$file" && echo "$file OK"
done
for page in privacy terms support; do
    for prefix in "" /sudokusss; do
        curl -fsS "https://zzdd.site$prefix/$page" | cmp - "/var/www/sudokusss/$page.html" && echo "$prefix/$page OK"
    done
done
```

以后仅更新 Pane 文案或下载链接，上传更新后的 pane 目录即可。修改部署路径或语言、页面清单时，同步更新由官网构建生成的 `pane.conf`，测试后重载 Nginx。更改前缀时也记得调整主站首页链接和图标地址。
