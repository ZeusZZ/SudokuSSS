# zzdd.site 更新和回滚手册

按当前阿里云服务器的 Nginx 配置编写。操作前提是网站根目录为 `/var/www/sudokusss`，已有两个域名的 HTTPS 配置和证书，独立的 `/docstore` 代理到 `localhost:3000`。不要移动 `/var/www/docstore`，无需重启 Node 服务或处理 `.next`。

## 一键更新

Mac 一键更新需要 Python 3.9+、OpenSSH 和 shasum，手动上传才需要 scp。服务器使用系统 Nginx、Python 3.6+、curl、sha256sum，登录用户需要 root 或 sudo 权限。SSH 非默认端口可在 Mac 的 SSH 配置中设好主机别名，以别名替换下方登录地址。

在 Mac 进入网站仓库根目录。将服务器地址换成实际值。预检会打包上传、校验传输、检查线上配置和原有文件并列出差异。预检不改网站或 Nginx，正式发布才会测试新配置。两条命令按需分别执行。

```bash
cd /Volumes/Untitled/Code/test/Mirror/SudokuSSS
SERVER='root@你的阿里云公网IP'
bash scripts/publish.sh "$SERVER" --sync-pane --dry-run
bash scripts/publish.sh "$SERVER" --sync-pane
```

- `--sync-pane` 先测试并从同级 MirrorApp 构建。省略该选项使用网站仓库当前的 Pane 文件。
- 仅替换与增量包内容不同的文件。原有 SudokuSSS 三份正文、图标、其他上传文件、`.next` 及 `/var/www/docstore` 保持原样。更新 SudokuSSS 三份说明页时，先执行 `bash scripts/publish.sh "$SERVER" --with-pages --dry-run`，再执行 `bash scripts/publish.sh "$SERVER" --with-pages`。此选项可与 `--sync-pane` 一起使用，会覆盖并备份内容有差异的说明页，回滚命令不变。替换图标时使用下文的手动完整包流程。
- 自动查找 Nginx 当前加载的唯一 `docstore.conf`，识别原先提供的两个 server 块或现行模板。未知配置会停止。不会额外创建同域名站点。配置变化才执行 `nginx -t` 和重载。
- 自动检查本机 HTTPS 的证书、页面正文、静态资源、新旧短网址、重定向、404 和 `/docstore` 更新前后的响应码。检查使用 `127.0.0.1:443` 和域名 `zzdd.site`，不经过公网 DNS 或 CDN。建议发布后再用手机访问公网网址。
- 写入后出现错误会尝试自动恢复并校验文件。请保留输出的备份编号。自动恢复成功后不用再执行回滚，以免撤销前一次成功发布。

### 首次部署后的网站目录

```text
/var/www/sudokusss/
├── .next/             原样保留（如已有）
├── CNAME              包中有同名文件，与原始副本内容相同
├── app-ads.txt        包中有同名文件，与原始副本内容相同
├── icon.png           保留
├── index.html         更新主站首页，加入 Pane 入口
├── sudokusss.html     更新页脚，改用 /sudokusss/ 下的新地址
├── privacy.html       保留
├── terms.html         保留
├── support.html       保留
└── pane/              新增
```

无需新建内层 sudokusss 目录。DMG 由单独的下载域名提供，部署包中不包含安装包。

### 一键回滚

仅在成功发布后需要撤销时执行。回滚只上传恢复脚本，不需要重新构建 Pane 或找到旧 ZIP。

```bash
bash scripts/rollback.sh "$SERVER" --dry-run
bash scripts/rollback.sh "$SERVER"
```

默认指向最近一次有实际变更的成功发布。重复回滚相同编号会停止。备份在服务器 `/var/backups/zzdd-site/<编号>/`，`manifest.json` 记录文件和校验值。脚本会先校验备份及当前内容，只恢复该次覆盖的文件，移除该次新增且内容未变的文件，保留其他文件。遇到后续修改先人工核对。需要连续撤销多次发布时，按从新到旧的顺序逐次指定编号。

```bash
bash scripts/rollback.sh "$SERVER" 这里替换为备份编号 --dry-run
bash scripts/rollback.sh "$SERVER" 这里替换为备份编号
```

如果通过阿里云面板手动上传增量 ZIP，也可直接在服务器执行 `sudo python3 -I "$HOME/zzdd-site-deploy.zip"`，末尾添加 `--dry-run` 可预检，添加 `--rollback` 可撤销。仅运行自己构建并核对过的部署包。

## 以下为手动部署的备选流程

一键发布成功后无需执行第 1 到 6 步。第 6 步只适用于第 3 步手工创建的备份。

本次使用 `zzdd-site-deploy.zip`。若已部署过上一版，也可以按同一流程更新。下列命令按顺序执行，遇到报错先停下。服务器端命令在同一个 Bash 会话执行，别在中途切换登录用户。

## 1. Mac 构建和上传

在 SudokuSSS 仓库根目录打开终端。若已经同步 Pane，直接从网站仓库打包。此操作不依赖 MirrorApp。

```bash
python3 scripts/site.py
```

若刚修改过 Pane 官网源码、配置或 App 名称，改用下面的命令。它会用同级的 MirrorApp 重新生成 Pane 发布页面、配套 Nginx 规则和增量包。检查变更并将 `pane/` 和 `nginx/pane.conf` 一起纳入网站仓库的版本管理。

```bash
python3 scripts/site.py --sync-pane
git status --short
```

下面的操作针对现有服务器的增量更新。要发布 SudokuSSS 原有的三个正文页面或图标，请使用 `python3 scripts/site.py --full`，从 `dist/zzdd-site-full.zip` 单独取出需要更新的文件，备份线上同名文件后再替换。

把登录名和公网 IP 换成自己的值。默认 SSH 端口为 22。非默认端口需给 ssh 加 `-p 端口`，给 scp 加 `-P 端口`。

```bash
cd dist
SERVER='root@你的阿里云公网IP'
shasum -a 256 zzdd-site-deploy.zip
scp zzdd-site-deploy.zip "${SERVER}:~/zzdd-site-deploy.zip"
ssh "$SERVER"
```

也可用阿里云文件管理工具上传到当前登录用户的家目录，再从服务器终端继续。

## 2. 服务器解压和检查

```bash
ZIP="$HOME/zzdd-site-deploy.zip"
WEB=/var/www/sudokusss
SNIP=/etc/nginx/snippets/pane.conf
WORK=$(mktemp -d "$HOME/zzdd-update.XXXXXX")
sha256sum "$ZIP"
command -v unzip || sudo dnf install -y unzip
unzip -q "$ZIP" -d "$WORK"
ls -l "$WORK/nginx/" "$WORK/sudokusss/"
sudo ls -l "$WEB"/{privacy.html,terms.html,support.html,icon.png}
sudo nginx -t
sudo nginx -T 2>&1 | awk '/^# configuration file / {file=$0} /^[[:space:]]*server_name[[:space:]]/ && /zzdd[.]site|your-domain[.]com/ {print file; print $0}'
```

服务器端的 SHA-256 应与本次上传前 Mac 显示的值一致。请确认四个原有文件都在且检查成功。若缺少文件，从 SudokuSSS 仓库根目录补齐缺失的文件再继续。保留线上已有的法律正文。

最后一条命令显示域名所在的配置文件。只取路径，不要复制末尾冒号。下文假设两个 server 块在同一个文件中。若分属不同文件，分别备份文件，分别编辑相应块，别重复创建站点。若使用宝塔自带 Nginx，请在该实例中执行测试与重载。

## 3. 服务器备份

把下面第一行替换为第 2 步查出的实际路径。若使用 sites-enabled 软链接，第二行会解析真实文件路径。先检查两个 server 块和下载包中的内容，再备份。

```bash
CONF=/etc/nginx/conf.d/docstore.conf
CONF=$(sudo realpath -e "$CONF")
sudo cat "$CONF"
cat "$WORK/nginx/docstore.conf"
```

确认当前配置包含要更新的站点后执行。备份目录位于网站外，请记录输出路径以备回滚。

```bash
BACKUP=$(sudo mktemp -d /var/backups/zzdd-site.XXXXXX 2>/dev/null || sudo mktemp -d /var/tmp/zzdd-site.XXXXXX)
echo "备份路径 $BACKUP"
printf '%s\n' "$CONF" | sudo tee "$BACKUP/config-path" >/dev/null
sudo cp -a "$CONF" "$BACKUP/site.conf"
if sudo test -e "$SNIP"; then sudo cp -a "$SNIP" "$BACKUP/pane.conf"; fi
sudo mkdir "$BACKUP/web"
for name in index.html sudokusss.html CNAME app-ads.txt pane; do
    if sudo test -e "$WEB/$name"; then sudo cp -a "$WEB/$name" "$BACKUP/web/"; fi
done
sudo ls -la "$BACKUP" "$BACKUP/web"
```

如果线上首页、SudokuSSS 主页、CNAME 或 app-ads.txt 比本地版本新，先合并差异。下面的发布命令将更新这四个文件。

## 4. 服务器更新

先把 Pane 静态文件和配置片段放到位。下面使用合并复制，不会清空网站目录，也不会新建 `/var/www/sudokusss/sudokusss/`。

```bash
sudo mkdir -p /etc/nginx/snippets "$WEB/pane"
sudo install -m 0644 "$WORK/nginx/pane.conf" "$SNIP"
sudo cp -R "$WORK/sudokusss/pane/." "$WEB/pane/"
sudo install -m 0644 "$WORK/sudokusss/CNAME" "$WORK/sudokusss/app-ads.txt" "$WEB/"
sudo ls -l "$WEB/pane/index.html" "$WEB/pane/terms/index.html" "$SNIP"
```

### 更新域名配置，只选一种方式

**已上线 FamilySchedule 时使用方式 B**，保留 Pane 引用后的 `include /etc/nginx/snippets/family-schedule.conf;`。自动发布脚本会保留这一行。FamilySchedule 的单独更新见[发布手册](family-schedule.md)。

**A.** 如果 `$CONF` 是 zzdd.site 独立文件，且文件仅包含你提供的两个 server 块，可以执行下面这条命令。若另有证书管理或自定义设置，请用方式 B。

```bash
sudo cp "$WORK/nginx/docstore.conf" "$CONF"
```

**B.** 如果站点写在全局 `nginx.conf`、混合配置文件或面板中，只更新 zzdd.site 对应的 server 块，保留全局设置和其他网站。先打印模板，再用编辑器打开实际文件。可使用 `vi`（按 i 编辑，Esc 后输入 :wq 回车保存），也可使用面板编辑器。若 80 端口旧块仍写着 `your-domain.com`，请先确认它确实属于本网站。保留线上现有证书路径和 `/docstore` 代理。不要将模板追加到原有两个块之后。

```bash
cat "$WORK/nginx/docstore.conf"
sudo vi "$CONF"
```

### 检查、重载、更新主页

```bash
sudo nginx -t && sudo nginx -s reload
```

只有检查及重载都成功之后才执行下面的命令。配置有错时先修正或按第 6 步恢复。

```bash
sudo install -m 0644 "$WORK/sudokusss/index.html" "$WORK/sudokusss/sudokusss.html" "$WEB/"
```

## 5. 服务器验收

```bash
for route in / /sudokusss /sudokusss/privacy /sudokusss/terms /sudokusss/support /privacy /terms /support /CNAME /app-ads.txt /pane /pane/privacy /pane/terms /pane/support /pane/zh/terms /pane/assets/site.css /sudokusss.html /privacy.html /pane/ '/pane/terms/index.html?from=app' /pane/missing /docstore; do
    curl -sS -o /dev/null -w '%{http_code}  %{url_effective}  %{redirect_url}\n' "https://zzdd.site$route"
done
```

- 新旧 SudokuSSS 短网址、Pane 短网址、首页、CSS 和两个文本文件应返回 200。
- `/sudokusss.html`、`/privacy.html`、`/pane/` 和 `/pane/terms/index.html?from=app` 应分别 301 到 `/sudokusss`、`/sudokusss/privacy`、`/pane` 和 `/pane/terms?from=app`。
- `/pane/missing` 应为 404。`/docstore` 应保持原应用的响应，可能有自己的登录跳转。

再核对公开文件与原始正文。每项都应显示 OK。

```bash
set -o pipefail
for file in CNAME app-ads.txt; do
    curl -fsS "https://zzdd.site/$file" | cmp - "$WEB/$file" && echo "$file OK"
done
for page in privacy terms support; do
    for prefix in "" /sudokusss; do
        curl -fsS "https://zzdd.site$prefix/$page" | cmp - "$WEB/$page.html" && echo "$prefix/$page OK"
    done
done
```

## 6. 仅在需要回滚时执行

如果已重新登录，请将第一行替换为第 3 步记录的备份路径。在同一个会话中也可以沿用已有的 BACKUP 变量。下面的操作会把更新后的五项移至备份目录并恢复旧版。适用于更新后立即回滚，若期间还有其他发布，应先合并这些更改。

```bash
BACKUP=/var/backups/zzdd-site.请填实际后缀
WEB=/var/www/sudokusss
SNIP=/etc/nginx/snippets/pane.conf
sudo ls -la "$BACKUP" "$BACKUP/web"
```

确认路径无误且有 site.conf 和 config-path 后执行。下列子进程遇错会停止。

```bash
(
    set -eu
    CONF=$(sudo cat "$BACKUP/config-path")
    sudo test -f "$BACKUP/site.conf"
    sudo test -d "$BACKUP/web"
    sudo mkdir "$BACKUP/after"
    sudo cp -a "$BACKUP/site.conf" "$CONF"
    if sudo test -e "$SNIP"; then sudo mv "$SNIP" "$BACKUP/after/pane.conf"; fi
    if sudo test -e "$BACKUP/pane.conf"; then sudo cp -a "$BACKUP/pane.conf" "$SNIP"; fi
    sudo nginx -t
    for name in index.html sudokusss.html CNAME app-ads.txt pane; do
        if sudo test -e "$WEB/$name"; then sudo mv "$WEB/$name" "$BACKUP/after/"; fi
        if sudo test -e "$BACKUP/web/$name"; then sudo cp -a "$BACKUP/web/$name" "$WEB/"; fi
    done
    sudo nginx -s reload
)
```

## 7. 以后再停用旧的 SudokuSSS 地址

本次更新不要操作此项。确认 App Store 和其他入口已使用新地址后，在域名配置的「SudokuSSS 旧地址」段，把 `# return 404;` 改为 `return 404;`，再执行 `sudo nginx -t && sudo nginx -s reload`。保留 `privacy.html`、`terms.html` 和 `support.html`，新地址继续使用这些文件。

## 8. Pane 配置还没有填完时

`MirrorApp/website/config.json` 中的下载项留空时，按钮会提示即将上线。运营主体留空时会显示 App Store 所列开发者。使用团队称呼时，发布前请确认法律页面能识别实际运营主体，并核实下载链接、联系邮箱、生效日期和政策正文。

- 计划先展示预告页时，将尚未开放的下载项留空，按第 1 至 5 步发布。之后按第 9 步更新。
- 首次部署时若暂时不想公开 Pane，先安装 `pane.conf` 供 Nginx 引用，但跳过第 4 步复制 `pane/.` 的命令，保留服务器原来的 `index.html`。在第 4 步重载后单独使用 `sudo install -m 0644 "$WORK/sudokusss/sudokusss.html" "$WEB/"` 更新 SudokuSSS。此时 Pane 的地址暂时返回 404，等配置完成再按第 9 步发布。此方式仅适用于服务器尚未有 Pane 静态文件的情况。
- 如果暂时不公开 Pane 并且上面保留了原首页，等 Pane 页面验证正常后，再从第 2 步解压目录上传主站 `sudokusss/index.html` 到 `/var/www/sudokusss/index.html`，或在当前主站首页手动加入 `/pane` 入口。无需覆盖其他内容。

## 9. 以后只更新 Pane，路径仍为 /pane

网站发布的是构建后的 HTML。仅把 config.json 放上服务器不会生效。第一次部署以后，旧整站包不会自动同步，勿反复用它覆盖新版本。

### Mac 修改、构建和上传

修改 `MirrorApp/website/config.json` 后保存。例子中的链接和名称都要换成真实值，未确定的下载地址可以继续留空。

| 字段 | 填写内容 |
| --- | --- |
| `brandName` | 官网站点名，App 显示名另从 `MirrorApp/Base.xcconfig` 读取 |
| `macURL` | 已上传的签名安装包 HTTPS 直链，或 `files/Pane.dmg` 等相对路径 |
| `iosURL` | 数字 Apple ID（如 `"6849564069"`），构建时自动生成 App Store 链接。也可提供完整 HTTPS 地址 |
| `operator` | 品牌团队名（如 `Pane Team`）按页面语言显示。填写其他姓名或公司全称时保留原文 |
| `supportEmail` | 联系邮箱 |
| `effectiveDate` | 实际条款及政策生效日期，使用 YYYY-MM-DD |
| `basePath` | 保持 `/pane/`。要改路径请先阅读第 10 步 |

在 Mac 终端回到 SudokuSSS 仓库根目录执行。构建、预览和同步均成功后再继续。

```bash
python3 scripts/site.py --sync-pane && python3 ../MirrorApp/website/build.py && open ../MirrorApp/website/preview/pane/index.html
git status --short
```

预览确认无误后，另打一个仅包含 Pane 的更新包。若 macURL 填了 `files/Pane.dmg`，将对应 DMG 另外上传到服务器 `/var/www/sudokusss/pane/files/Pane.dmg`。填外部 HTTPS 地址时，请先保证该链接可以下载。

```bash
SERVER='root@你的阿里云公网IP'
COPYFILE_DISABLE=1 tar -czf "$HOME/pane-update.tar.gz" --exclude='.DS_Store' --exclude='._*' -C . pane
scp "$HOME/pane-update.tar.gz" "${SERVER}:~/pane-update.tar.gz"
ssh "$SERVER"
```

### 服务器合并更新

在服务器终端执行。备份留在网站根目录之外。只复制 `pane` 内的网页和资源，保留其他应用及已有下载文件。此步骤不更改 Nginx。

```bash
PANE=/var/www/sudokusss/pane
STAGE=$(mktemp -d "$HOME/pane-update.XXXXXX")
tar -xzf "$HOME/pane-update.tar.gz" -C "$STAGE"
ls -l "$STAGE/pane/index.html" "$STAGE/pane/zh/terms/index.html"
SAVE=$(sudo mktemp -d /var/tmp/pane-before.XXXXXX)
echo "Pane 备份路径 $SAVE"
if sudo test -d "$PANE"; then sudo cp -a "$PANE" "$SAVE/pane"; fi
sudo mkdir -p "$PANE"
sudo cp -R "$STAGE/pane/." "$PANE/"
for route in /pane /pane/privacy /pane/terms /pane/support /pane/zh; do
    curl -fsS -o /dev/null -w '%{http_code} %{url_effective}\n' "https://zzdd.site$route"
done
```

浏览器刷新首页并点击两个下载按钮，检查隐私政策与条款的运营主体。只修改文案、下载地址、运营主体、日期和同名静态资源，不用重新加载 Nginx，不用更新整个 SudokuSSS 网站。

## 10. 改语言、页面清单或路径

如果增减了语言、页面或修改了 `basePath`，需重新同步并同时替换 `nginx/pane.conf`。同步工具只对当前站点的 `/pane/` 目录写入，改前缀时先调整 `scripts/site.py` 和主站入口。先备份旧规则和文件。若前缀改变，第 9 步的预览、打包、上传目标和验收网址都要用新前缀。还要修改主站首页的 Pane 链接及图标路径、Base.xcconfig 中的隐私政策和条款链接，以及 App Store Connect 资料。已发布 App 引用的旧网址需保留跳转。删减页面时单独核对不再公开的旧文件，合并上传不会自动删除它们。

在 Mac 上从 SudokuSSS 仓库根目录执行。

```bash
SERVER='root@你的阿里云公网IP'
scp nginx/pane.conf "${SERVER}:~/pane.conf.new"
ssh "$SERVER"
```

服务器上执行。若 nginx -t 失败，请先恢复备份或修正配置，不要重载错误配置。

```bash
SNIP=/etc/nginx/snippets/pane.conf
SAVE=$(sudo mktemp -d /var/tmp/pane-config.XXXXXX)
echo "规则备份路径 $SAVE"
sudo cp -a "$SNIP" "$SAVE/pane.conf"
sudo install -m 0644 "$HOME/pane.conf.new" "$SNIP"
sudo nginx -t && sudo nginx -s reload
```
