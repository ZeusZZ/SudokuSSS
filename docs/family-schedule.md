# 在 zzdd.site 发布 FamilySchedule

入口为 https://zzdd.site/family-schedule 。首次从空库开始，默认关闭公开注册，在终端创建家长。日后更新只需在 Mac 上运行发布命令。此流程不执行 FamilySchedule 原有的 deploy.sh。

## 1. 在 Mac 上预检

```bash
cd /Volumes/Untitled/Code/test/Mirror/SudokuSSS
SERVER='root@你的阿里云公网IP'
bash scripts/family-schedule.sh "$SERVER" --dry-run
```

也可以使用有 sudo 权限的 SSH 用户或 SSH 别名。Mac 需要 Python 3.9+、Git、OpenSSH 和 shasum。自动识别 ../FamilySchedule 或 ../../FamilySchedule，取 Git HEAD。应用目录有未提交修改时停止。若移动过仓库，可提前执行 `export FAMILY_SOURCE=/实际路径/FamilySchedule`。

预检只上传临时包并检查服务器，未安装依赖、修改站点、创建账号或数据库。成功也不代表 npm 网络、构建和首次建表已经通过。首次清点时确认 /docstore 的响应状态与现网一致，如原来的 307。

**上线前注意**　当前项目锁定 Next.js 14.2.35，[官方支持列表](https://nextjs.org/support-policy)已不包含 14。建议公开上线前升级到受支持版本并复测登录。构建时 bcryptjs 有 Edge Runtime 警告，后续可把登录 Cookie 名单独放在不导入 bcryptjs 的模块中。

## 2. 首次准备服务器

如果预检提示缺少 psql 或本机套接字，查看同一次预检输出的 PostgreSQL 报告。它查询已装包、服务、常见数据目录、5432 监听和 DNF 可选版本。DNF 查询可能刷新软件源缓存。只有客户端缺失时无需初始化数据库。若已发现实例或数据，先核对现有版本和连接方式。报告不涵盖自定义数据目录。

若预检通过可直接进入第 3 步。

### Alibaba Cloud Linux 3 x86_64 首次安装

当前服务器预检显示系统源只有 PostgreSQL 13.23 和模块 11，均已结束[上游支持](https://www.postgresql.org/support/versioning/)。确认没有其他 PostgreSQL 实例、旧数据或自定义数据目录后，在 Mac 上执行以下命令。

```bash
bash scripts/family-schedule.sh "$SERVER" --setup-postgres
```

该命令参照[阿里云 Linux 3 使用 EL8 软件包的说明](https://help.aliyun.com/zh/ecs/user-guide/build-a-primary-or-secondary-postgresql-architecture)，通过 HTTPS 依次尝试[阿里云公共镜像](https://mirrors.aliyun.com/postgresql/repos/yum/17/)、阿里云 ECS 镜像和 [PostgreSQL 官方源](https://download.postgresql.org/pub/repos/yum/17/redhat/rhel-8-x86_64/)。只对本次命令启用 PGDG 17 和 common 两个仓库。每个候选源的元数据预下载最多等待 75 秒。失败时换源。进入安装事务后不会自动重试或重复确认。

保持 RPM 签名校验。安装时使用临时目录保存的 PGDG 公钥，有 GnuPG 时自动检查指纹。若 DNF 提示导入密钥，请对照 [PGDG 维护者确认的完整指纹](https://www.postgresql.org/message-id/3dfefa9b2fc6245a5e8f0897c67972c134788614.camel%40gunduz.org) `D4BF 08AE 67A0 B4C7 A1DB CCD2 40BC A2B4 08B4 0D20`。指纹不同或事务要移除、替换现有服务时选 n 停止。只在下载元数据阶段失败时可以直接重试同一条命令，无需清空全局 DNF 缓存。

脚本仅初始化全新的 /var/lib/pgsql/17/data，使用 peer 本机认证，启动 postgresql-17.service 并设置开机启动。已有数据会阻止重复初始化。安装不会修改 Nginx、发布应用或创建家长。若中途失败，软件包或新数据目录可能已经存在，先重新预检。安装成功后也需重新预检。

```bash
bash scripts/family-schedule.sh "$SERVER" --dry-run
```

临时软件源不会写入系统配置。后续需要单独安排 PostgreSQL 17 的小版本更新，不能用首次安装命令做升级。客户端命令位于 /usr/pgsql-17/bin，手工调用 psql、pg_dump 和 pg_restore 时可用绝对路径。

### 其他环境与手动检查

保留 DocStore 的 Node.js、进程管理方式、Supabase 连接和环境文件。服务器需要 systemd、Python 3.6+、Nginx、curl、runuser、useradd、Node.js、npm 和本机 PostgreSQL。需能下载 npm 依赖和 Prisma 引擎，并留足构建内存与磁盘空间。先在 Mac 登录服务器。

```bash
ssh "$SERVER"
```

在服务器上确认现状。

```bash
sudo nginx -t
sudo systemctl list-units --all 'postgresql*'
sudo ss -lntp | grep -E ':(3000|3001|5432)\b' || true
sudo ls -la /var/run/postgresql/ || true
sudo dnf list installed 'postgresql*' || true
sudo dnf module list postgresql
df -h /var/www
free -h
```

- Node.js 建议使用 22 或 24 LTS。脚本优先读取 /opt/family-schedule-node/bin 下的 node 和 npm，然后查找 /usr/local/bin 和 /usr/bin。机器只有个人 nvm 时，另装适合该服务器架构的 [Node.js 官方 Linux 包](https://nodejs.org/en/download)到 /opt/family-schedule-node，确保普通用户可执行。无需替换 DocStore 使用的 Node.js。
- 已有 PostgreSQL 时不要重新初始化。默认连接 /var/run/postgresql/.s.PGSQL.5432。需要 postgres 系统用户可以管理本机实例，fsapp 经同名系统账号的 [peer 认证](https://www.postgresql.org/docs/current/auth-peer.html)访问自己的库。脚本不会改 pg_hba.conf 或重启 PostgreSQL。不要为解决连接失败开启 trust 或对公网开放 5432。
- **仅限确认没有旧实例或数据，且系统源提供合适的 PostgreSQL 版本时**，可按下面的系统包示例安装。先检查 dnf 事务内容，避免替换现有软件。建议 PostgreSQL 16 或更高版本。若使用带版本号的 PGDG 包，按[阿里云说明](https://help.aliyun.com/zh/ecs/user-guide/build-a-primary-or-secondary-postgresql-architecture)对应的安装、初始化和启动命令准备单机实例即可，跳过复制、开放网络和主从配置。

```bash
# 仅全新服务器，且上面 module list 列出了 16 时选择该模块
sudo dnf module enable postgresql:16
sudo dnf install postgresql-server postgresql
sudo postgresql-setup --initdb
sudo systemctl enable --now postgresql
sudo -u postgres psql -X -h /var/run/postgresql -p 5432 -d postgres -c 'SHOW server_version;'
```

准备完成后执行 `exit` 回到 Mac，重新预检。无需配置新的域名、证书或公网端口，也无需提供 Supabase 密钥。

## 3. 发布与创建账号

先在 Mac 运行发布，确认验收成功后再执行创建账号命令。

```bash
bash scripts/family-schedule.sh "$SERVER"
```

```bash
bash scripts/family-schedule.sh "$SERVER" --create-parent
```

按提示输入用户名、可选昵称和两次密码。密码至少 12 个字符，最多 72 个 UTF-8 字节。使用浏览器登录 https://zzdd.site/family-schedule 并核对 https://zzdd.site/docstore 。以后每次更新只需重复发布命令。不会自动添加家长、导入本地数据或开启注册。

| 项目 | 发布后的状态 |
| --- | --- |
| 代码 | /var/www/FamilySchedule/releases/版本号，current 软链接指向当前版本 |
| 服务 | family-schedule.service，系统账号 fsapp，仅监听 127.0.0.1:3001 |
| 配置 | /etc/family-schedule/app.env，root 0600，首次自动生成 JWT 密钥 |
| 数据 | 本机 PostgreSQL 的 family_schedule 库，专用角色 fsapp，Prisma 连接池上限 5 |
| 代理 | 在现有 docstore.conf 的 Pane 引用后添加一行 include，指向 /etc/nginx/snippets/family-schedule.conf |
| 发布记录 | /var/backups/family-schedule，记录版本、数据库实例标识和配置备份 |

包中只包含部署工具、比对模板、代理片段和应用源码白名单。排除 .env、备份、node_modules 和 .next。服务器用 fsapp 执行 npm ci 和生产构建。[basePath](https://nextjs.org/docs/app/api-reference/config/next-config-js/basePath) 在构建时固定为 /family-schedule，[Nginx 转发](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_pass)保留该前缀。首次只对新空库建表。更新时检查结构差异，遇到差异停止并提示另行迁移。

脚本与官网发布共用互斥锁。首次增加代理时测试并重载 Nginx。常规更新只重启 FamilySchedule，期间该应用可能短暂不可用。脚本检查登录页、静态资源、注册开关和未登录跳转，并对比 /docstore、/、/pane 和 /sudokusss 的 HTTPS 状态和跳转。检测不到 DocStore 内部功能变化。构建和运行仍共享机器资源，建议低峰操作。

## 4. 回滚和排查

切换版本后验收失败会尝试自动恢复。手动撤销最近一次成功发布时，在 Mac 执行一次。

```bash
bash scripts/family-schedule.sh "$SERVER" --rollback
```

首次发布的回滚撤掉新增代理并停用应用。更新后的回滚切回上一版代码。均保留数据库、账号、环境文件和历史版本。发现配置冲突时停止，避免覆盖人工修改。旧版构建不会自动删除，需要定期关注磁盘空间。服务器排查命令如下。

```bash
sudo systemctl status family-schedule --no-pager
sudo journalctl -u family-schedule -n 80 --no-pager
sudo nginx -t
sudo ls -lt /var/backups/family-schedule
readlink -f /var/www/FamilySchedule/current
```

## 5. 将来迁移 DocStore

两套应用共用一个 PostgreSQL 实例，实例维护、磁盘故障或连接耗尽可以同时影响两边。DocStore 继续使用 Supabase，迁移时另建数据库和普通登录角色，分别设置环境文件。对 DocStore 库也应撤销 PUBLIC 的默认连接权限，按需授权给 DocStore 角色。详见 [PostgreSQL 权限说明](https://www.postgresql.org/docs/current/ddl-priv.html)。

DocStore 的导入和回传 Supabase 任务应指定自己的库、表和账号，不应使用 postgres 超级用户或整实例导出。迁移前先审查脚本，在测试库验证导入、重复执行、回传与恢复。本发布工具没有迁移或备份到 Supabase 的任务。

**代码回滚不恢复业务数据。** 单独备份 FamilySchedule 时可在服务器上执行以下命令，使用有读取权限的账号和与数据库版本匹配的 [pg_dump](https://www.postgresql.org/docs/current/app-pgdump.html)。输出文件保存在当前用户家目录，需妥善保护并另存异地。pg_restore --list 仅核对目录，仍需定期在单独的测试库演练恢复。

```bash
umask 077
backup="$HOME/family_schedule-$(date +%Y%m%d-%H%M%S).dump"
sudo -u fsapp pg_dump -h /var/run/postgresql -p 5432 -d family_schedule -Fc > "$backup" &&
  pg_restore --list "$backup" >/dev/null && echo "$backup"
```
