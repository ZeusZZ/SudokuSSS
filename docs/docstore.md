# DocStore 迁移、备份与发布

以下命令在 Mac 的 SudokuSSS 仓库根目录执行。预检、迁移和备份仅上传管理工具，适用于原来用 rsync 部署的 /var/www/docstore。无需在服务器上建立 Git 仓库或先发布新版。当前工具适配 DocStore 的 v1.1 和 e15901d 使用的三张表。若服务器有其他自定义表、存储桶、视图或外部写入方，请先单独清点。

## 1. 白天先预检

```bash
cd /Volumes/Untitled/Code/test/Mirror/SudokuSSS
SERVER='root@你的阿里云公网IP'
bash scripts/docstore.sh "$SERVER" --dry-run
```

当前电脑可复用已经设置好的 SERVER。另一台电脑可在自己的 SudokuSSS 目录执行，使用 SSH 别名也可以。服务器需要 root 或 sudo、现有 PM2、Python 3.6+ 和 /usr/pgsql-17/bin/psql。用原来管理 docstore 的 PM2 用户连接。脚本检查 root 和 sudo 调用者默认的 ~/.pm2，发现多个或找不到运行中的 PM2 时停止。

预检会读取三张表，打印数量并检查字段、主键、关联关系、备份权限、已有 PostgreSQL 实例和 PM2 工作目录。应用运行时还会检查 HTTPS 登录页和公开内容查询接口。预检不会停服、建库、改配置或打印业务内容。预检未通过时保留输出，勿发送 .env、密码、连接串、备份文件或 PM2 的完整环境。

- 现有 PM2 单进程名称应为 docstore，工作目录 /var/www/docstore，端口 3000。不要手动删除 PM2 进程。
- 服务器的 .env.local 需有原 DATABASE_URL 和 JWT_SECRET。如已有 DB_PRIMARY 和 DATABASE_URL_REMOTE，需与实际主库一致。不要提前切换 DB_PRIMARY。[Next.js 生产环境按变量加载](https://nextjs.org/docs/14/app/building-your-application/configuring/environment-variables#environment-variable-load-order)。.env 和 .env.production 中旧的 DATABASE_URL 会被 .env.local 的同名变量覆盖，预检会提示并忽略旧值。PM2 直接注入、.env.production.local 的数据库配置或其他文件中的主库选择变量仍会阻止切换。不要直接在应用目录运行 Prisma 数据库写入命令，Prisma CLI 可能读取旧 .env。
- 支持 Supabase 的 db.项目名.supabase.co 直连和共享 pooler 地址，数据库名 postgres。连接串中的密码需进行 URI 编码。管理命令保留原主机和账号，使用 5432 端口的直连或 [Session 模式](https://supabase.com/docs/guides/database/connecting-to-postgres)，通过 TLS 连接。Prisma 原有参数保留给应用。若主机仅支持 IPv4，请确认能连接项目的共享池。
- 先确认没有旧的定时回传、其他应用写入同一套表或外部 rsync 任务。不要再运行 DocStore 原来的 deploy.sh、scripts/backup-db.sh、switch-db.sh 和 migrate-from-supabase.sh。特别是旧回传可能覆盖 Supabase 上的对象。工具会拦截已知的 /etc/cron.d/docstore-backup 文件，但无法识别所有自定义定时任务。
- 与 FamilySchedule 共用 PostgreSQL 17，但仅为 DocStore 创建 docstore 库和 docstore_app 普通账号。若已有同名的未托管库或账号，工具会停止。不会改动 PostgreSQL 全局配置、Nginx、FamilySchedule、系统 Node.js 或其他 PM2 应用。

## 2. 白天在线演练

```bash
bash scripts/docstore.sh "$SERVER" --rehearse
```

这一步会在本机建立专属的空库、角色和受保护的管理记录。演练会读取 Supabase 的真实数据，在本地新 schema 里建表、导入、核对完整内容并回滚事务。还会在 Supabase 演练私有快照的创建、写入和校验并回滚。保留本机空库和角色，原主库继续服务。演练不切换连接，不产生可用的正式备份。

## 3. 晚上切换

确认演练成功，暂停其他写入来源。原 PM2 进程保持在线即可，脚本会负责停服和重启。若已在 PM2 中手动停止，迁移成功后同样会启动。

```bash
bash scripts/docstore.sh "$SERVER" --migrate-local
```

1. 复检连接，备份 .env.local。停止 PM2 的 docstore 并确认 3000 端口释放。
2. 从一致的数据库快照读出 users、templates、contents 全部字段，保存本地压缩副本。拒绝空用户表、字段不符和损坏的关联。快照按未压缩 JSON 计限 64 MiB，记录条数不代表字节数。
3. 在全新 docstore_ 开头的 schema 建表，按用户、模板、内容顺序写入，保留所有外键。事务内比较完整 JSONB，提交后重新读取比对。原表和历史 schema 保留。
4. 另存一份 Supabase 私有备份并回读。再次检查源内容没有变化，更新 .env.local 的 DATABASE_URL、DB_PRIMARY 等数据库变量，保留 JWT_SECRET 和其他设置。v1.1 使用 DATABASE_URL，新版也能使用相同配置。
5. 重启 DocStore，验证 PM2、登录页和业务 API。验收失败时若新库无新写入，恢复原配置和原进程状态。若检测到新写入或无法验证，保留现场并停止自动回切，先人工核对两边的数据。

完成后登录 https://zzdd.site/docstore ，抽查旧文档、模板、子账号和既有二维码，再创建一条测试数据验证写入。此过程会短暂停服，耗时还取决于网络和 Supabase 状态。不要同时运行其他部署任务。如果 SSH 中断，请先核对 PM2 状态和预检输出，再决定下一步。

## 4. 开启备份

确认使用本机主库后执行一次。脚本先实际备份并回读，成功后才启用定时器。

```bash
bash scripts/docstore.sh "$SERVER" --enable-backups
bash scripts/docstore.sh "$SERVER" --list-backups
```

使用服务器时区的 00、06、12、18 点定时执行。可随时手动备份，也可关闭定时器。

```bash
bash scripts/docstore.sh "$SERVER" --backup
bash scripts/docstore.sh "$SERVER" --disable-backups
```

- 先写 /var/backups/zzdd-docstore 下的 .json.gz，再写 Supabase 的 docstore_vault.snapshots，使用随机编号、完整压缩内容和 SHA-256 校验值。原 Supabase 业务表停留在迁移时的状态。请勿把 docstore_vault 或其他业务 schema 添加到 [Data API 暴露列表](https://supabase.com/docs/guides/api/securing-your-api)。
- 每次备份均回读验证。成功后清理超过 7 天的常规本地快照。云端保留 7 天内所有快照，以及至少最近 28 份。切换前本地快照、环境备份和历史业务 schema 不自动删除。定期检查磁盘和 Supabase 容量。远端写入失败时仍保留本地快照。
- Supabase 和本地快照保存业务数据和密码哈希。压缩不等于加密。目录只允许 root 访问，不要提交 Git 或放进网站目录。建议再定期将一份 .json.gz 通过 SSH 下载到启用了磁盘加密的 Mac 或离线硬盘，并单独保管 JWT 密钥和服务器配置。无需另租服务器。
- 若切回 Supabase，定时任务会自动跳过。代码和备份工具以后可独立更新，重新执行 --enable-backups 会刷新定时任务使用的工具包。

服务器检查命令如下。

```bash
sudo systemctl list-timers zzdd-docstore-backup.timer
sudo journalctl -u zzdd-docstore-backup.service -n 50 --no-pager
sudo ls -lh /var/backups/zzdd-docstore
```

## 5. 回切与恢复

**切回 Supabase 并保留当前数据**。这会停服，从当前本机主库复制最新内容到 Supabase 新 schema，再修改连接并重启。原 public 表保持原样。之后可再次使用 --migrate-local。

```bash
bash scripts/docstore.sh "$SERVER" --switch-remote
```

**恢复历史快照到新的本机 schema**。先列出最新 100 份快照，再用实际编号替换示例。需要再次输入完整编号确认。当前数据会单独保存，切换后使用历史内容。

```bash
bash scripts/docstore.sh "$SERVER" --list-backups
bash scripts/docstore.sh "$SERVER" --restore-local 0123456789abcdef01234567
```

上述操作要求当前主库可读取。若整台主机损坏，先在新机恢复运行环境和旧版 DocStore，用原 Supabase 连接及 JWT_SECRET 启动，确认原业务表仍可用，再从备份编号恢复。不要把旧的 local.json 复制到新实例。客户数据、环境文件和定时器各有作用，云端业务快照不包含完整服务器配置。

## 6. 后续发布代码

只有不带参数的发布命令需要本机 DocStore 源码。默认识别 ../DocStore 和 ../../DocStore，也可设置 DOCSTORE_SOURCE。发布读取本机已提交的 Git HEAD，检查应用目录没有未提交更新。数据库模型变化时停止，需先审核新结构和快照格式。部署包排除 .env、数据、旧部署脚本和 Git 目录。

```bash
bash scripts/docstore.sh "$SERVER"
```

只适用于 PM2 通过 npm 或 Next 启动、代码和运行配置分离的项目。首次替换旧 rsync 目录之前，确认其中没有需要继续提供的自定义文件、上传内容或其他配置。新版本先由独立构建账号 npm ci 和构建，完成后短暂停服、切换应用目录、带入当前 .env.local、重启并验收。保留旧目录 /var/www/.docstore-releases/old-*。现有 PM2 配置不重建。若 .env、.env.production 只含被覆盖的 DATABASE_URL 和注释，构建完成后随同当前配置保留。其他额外设置需要先核对。首次代码发布前先做好备份，停止使用原 rsync 更新命令。

```bash
bash scripts/docstore.sh "$SERVER" --rollback
```

该命令只撤销最近一次代码发布，沿用当前数据库和环境设置。它不回退业务数据。定期检查历史构建目录占用。
