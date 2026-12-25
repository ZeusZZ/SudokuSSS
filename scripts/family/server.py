"""Linux entry point for the trusted FamilySchedule release ZIP."""
import argparse
import fcntl
import getpass
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

from site_helpers import (FAMILY_INCLUDE, PANE_INCLUDE, active_config, install, nginx,
                          request, require, retry, site_config)

ROOT = Path('/var/www/FamilySchedule')
CURRENT = ROOT / 'current'
STATE = Path('/var/backups/family-schedule')
ENV = Path('/etc/family-schedule/app.env')
SNIP = Path('/etc/nginx/snippets/family-schedule.conf')
UNIT = Path('/etc/systemd/system/family-schedule.service')
SOCK = '/var/run/postgresql'
USER = 'fsapp'
BASE = '/family-schedule'
DB = 'family_schedule'
SETTINGS = dict(NEXT_PUBLIC_BASE_PATH=BASE, NEXT_PUBLIC_APP_URL='https://zzdd.site' + BASE,
                ENABLE_REGISTRATION='false', NEXT_TELEMETRY_DISABLED='1', TZ='Asia/Shanghai',
                DATABASE_URL='postgresql://fsapp@localhost:5432/family_schedule?host=' + SOCK + '&schema=public&connection_limit=5')
BIN = '/opt/family-schedule-node/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'
PG17 = Path('/usr/pgsql-17/bin')
PG_PATH = ':'.join(['/usr/bin', '/usr/local/bin', '/usr/local/pgsql/bin', str(PG17)] +
                   [str(p) for p in sorted(Path('/usr').glob('pgsql-*/bin'), reverse=True)])
RUN = {'PATH': BIN, 'LANG': 'C', 'HOME': '/var/lib/fsapp'}


def command(*args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def system(*args):
    command('systemctl', *args, timeout=90)


def write(path, data):
    require(not path.is_symlink(), '拒绝覆盖软链接 ' + str(path))
    install(path, data, path if path.exists() else None)


def configured(text, template):
    require(site_config(text, template) == text and text.count(PANE_INCLUDE) == 1,
            '需要已经部署 Pane 的 docstore.conf，请先核对站点配置。')
    if FAMILY_INCLUDE in text:
        require(text.count(FAMILY_INCLUDE) == 1, '重复的 FamilySchedule 引用')
        return text
    return text.replace(PANE_INCLUDE, PANE_INCLUDE + '\n    ' + FAMILY_INCLUDE)


def baseline():
    result = {}
    for route in ('/docstore', '/', '/pane', '/sudokusss'):
        code, _, redirect = request(route)
        require(200 <= code < 400, '{} 更新前状态异常 {}'.format(route, code))
        result[route] = [code, redirect]
    return result


def check_site(before):
    require(baseline() == before, '原站点或 /docstore 状态或跳转发生变化')


def check_web(before):
    code, _, url = request(BASE)
    require(code == 307 and url == 'https://zzdd.site' + BASE + '/login', '家庭课表入口跳转异常')
    code, html, _ = request(BASE + '/login')
    assets = re.findall(rb'(?:src|href)="(/family-schedule/_next/static/[^"]+)"', html)
    require(code == 200 and assets, '登录页或 basePath 异常')
    require(request(assets[0].decode())[0] == 200, '静态资源异常')
    code, flags, _ = request(BASE + '/api/public/flags')
    require(code == 200 and json.loads(flags.decode()).get('registrationEnabled') is False,
            '注册开关异常')
    code, _, dest = request(BASE + '/parent')
    require(code in (302, 307) and dest == 'https://zzdd.site' + BASE + '/login', '未登录跳转异常')
    check_site(before)


def unit(node):
    return '''[Unit]
Description=FamilySchedule
After=network.target postgresql.service postgresql-17.service
[Service]
User=fsapp
WorkingDirectory=/var/www/FamilySchedule/current
Environment=NODE_ENV=production
EnvironmentFile=/etc/family-schedule/app.env
ExecStart={} node_modules/next/dist/bin/next start -H 127.0.0.1 -p 3001
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
[Install]
WantedBy=multi-user.target
'''.format(node).encode()


def as_user(user, args, cwd='/', env=None, **kw):
    return command('runuser', '-u', user, '--', *args, cwd=str(cwd),
                   env=env if env is not None else {'PATH': BIN, 'LANG': 'C'}, **kw)


def sql(query, user='postgres', db='postgres'):
    psql = shutil.which('psql', path=PG_PATH)
    require(psql, '没有安装 PostgreSQL 客户端')
    result = as_user(user, [psql, '-X', '-w', '-Aqt', '-v', 'ON_ERROR_STOP=1',
                            '-h', SOCK, '-p', '5432', '-d', db, '-c', query],
                     stdout=subprocess.PIPE, timeout=15)
    return result.stdout.decode().strip()


def inspect_db(managed):
    # Pin the instance so a later PostgreSQL replacement cannot silently start an empty app.
    cluster = sql('SELECT system_identifier FROM pg_control_system()')
    require(cluster.isdigit(), '无法识别 PostgreSQL 实例')
    if managed:
        require((STATE / 'cluster').read_text() == cluster,
                'PostgreSQL 实例已改变，请核对数据库和备份。')
    require(not sql("SELECT 1 FROM pg_hba_file_rules WHERE auth_method='trust' OR error IS NOT NULL LIMIT 1"),
            'PostgreSQL 认证规则包含 trust 或错误，请先核对 pg_hba.conf。')
    role = sql("""SELECT rolcanlogin AND NOT (rolsuper OR rolcreaterole OR rolcreatedb
                  OR rolreplication OR rolbypassrls OR EXISTS (
                    SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid))
                  FROM pg_roles r WHERE rolname='fsapp'""")
    owner = sql("SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname='family_schedule'")
    if not managed:
        require(not role and not owner, '已有 fsapp 角色或 family_schedule 库，拒绝接管。')
    require(role in ('', 't') and owner in ('', USER), '数据库属主或角色权限异常。')
    if (STATE / 'initialized').exists():
        require(role and owner, '已初始化的数据库或角色丢失，请先恢复备份。')
    return cluster, role, owner


def ensure_db(role, owner):
    if not role:
        sql('CREATE ROLE fsapp LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE')
    if not owner:
        sql("CREATE DATABASE family_schedule OWNER fsapp TEMPLATE template0 ENCODING 'UTF8'")
    if not (STATE / 'initialized').exists():
        sql('REVOKE ALL ON DATABASE family_schedule FROM PUBLIC')
        sql('REVOKE CREATE ON SCHEMA public FROM PUBLIC; GRANT USAGE, CREATE ON SCHEMA public TO fsapp',
            db=DB)
    require(sql('SELECT current_user', USER, DB) == USER, '无法以 fsapp 访问独立数据库')


def init_env():
    ENV.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not ENV.exists():
        values = dict(SETTINGS, JWT_SECRET=secrets.token_hex(48))
        with open(os.open(str(ENV), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as out:
            for key, value in values.items():
                print(key + '=' + value, file=out)
    validate_env()


def validate_env():
    require(not ENV.is_symlink() and ENV.stat().st_uid == 0 and not ENV.stat().st_mode & 0o077,
            'app.env 必须为 root 所有，权限 0600')
    lines = ENV.read_text().splitlines()
    values = dict(line.split('=', 1) for line in lines)
    require(len(lines) == len(values) and set(values) == set(SETTINGS) | {'JWT_SECRET'} and
            all(values.get(k) == v for k, v in SETTINGS.items()) and
            re.fullmatch('[0-9a-f]{96}', values.get('JWT_SECRET', '')),
            '独立环境配置已改变，未覆盖。')


def build(bundle, release):
    release.mkdir()
    for member in bundle.namelist():
        if not member.startswith('source/'):
            continue
        rel = Path(member[7:])
        require(not rel.is_absolute() and '..' not in rel.parts and
                not rel.name.startswith('.env'), '非法的发布路径')
        dest = release / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(bundle.read(member))
    command('chown', '-R', USER, release)
    env = dict(RUN, CIRCLE_NODE_TOTAL='2', **SETTINGS)
    def run(*args):
        as_user(USER, args, cwd=release, env=env)
    run('npm', 'ci', '--include=dev', '--no-audit', '--no-fund')
    run('npm', 'run', 'build')
    manifest = json.loads((release / '.next/routes-manifest.json').read_text())
    require(manifest.get('basePath') == BASE, 'Next.js basePath 不匹配')
    prisma = './node_modules/.bin/prisma'
    tables = sql("SELECT count(*) FROM pg_tables WHERE schemaname='public'", USER, DB)
    if tables == '0' and not (STATE / 'initialized').exists():
        run(prisma, 'db', 'push', '--skip-generate')
    else:
        # Never mutate an existing schema on an application-only release.
        try:
            run(prisma, 'migrate', 'diff', '--from-schema-datasource', 'prisma/schema.prisma',
                '--to-schema-datamodel', 'prisma/schema.prisma', '--exit-code')
        except subprocess.CalledProcessError as error:
            if error.returncode == 2:
                raise RuntimeError('检测到数据库结构变化。请先备份并单独审核迁移，本次未切换版本。')
            raise
    sql('SELECT 1 FROM fs_users LIMIT 1', USER, DB)
    (STATE / 'initialized').touch()


def create_parent():
    require(CURRENT.is_symlink() and ENV.exists(), '请先成功发布 FamilySchedule')
    require(sys.stdin.isatty(), '请从交互式终端创建家长账号')
    validate_env()
    name = input('家长用户名：').strip()
    nickname = input('昵称（可留空）：').strip()
    password = getpass.getpass('密码（至少 12 个字符）：')
    require(name and password.strip() and len(password) >= 12 and len(password.encode()) <= 72 and
            password == getpass.getpass('确认密码：'), '用户名为空、密码长度不合适或两次输入不一致')
    # Never put the password in shell history or process arguments.
    js = """
const [username,displayName,password]=JSON.parse(require('fs').readFileSync(0, 'utf8'));
const db = new (require('@prisma/client').PrismaClient)();
(async () => {
  const passwordHash=await require('bcryptjs').hash(password, 10);
  await db.user.create({data:{username,displayName:displayName || null,passwordHash,role:'PARENT'}});
})().catch(e=>{console.error(e.code==='P2002'?'用户名已存在':'创建失败');process.exitCode=1})
.finally(()=>db.$disconnect());
"""
    as_user(USER, ['node', '-e', js], cwd=CURRENT, env=dict(RUN, **SETTINGS),
            input=json.dumps([name, nickname, password]).encode())
    print('已创建家长账号，注册仍关闭。')


PG_MIRRORS = (
    'https://mirrors.aliyun.com/postgresql/repos/yum',
    'https://mirrors.cloud.aliyuncs.com/postgresql/repos/yum',
    'https://download.postgresql.org/pub/repos/yum',
)
PG_FINGERPRINT = 'D4BF08AE67A0B4C7A1DBCCD240BCA2B408B40D20'


def pg_repo_args(base, key):
    # Keep all repository overrides local to the two DNF invocations.
    options = ['dnf', '--setopt=assumeyes=False']
    for stream in ('common', '17'):
        repo = 'zzdd-pgdg-' + stream
        url = base + '/' + stream + '/redhat/rhel-8-x86_64/'
        options.append('--repofrompath={},{}'.format(repo, url))
        for setting in ('gpgcheck=1', 'gpgkey=' + key.as_uri(), 'module_hotfixes=1',
                        'skip_if_unavailable=False', 'timeout=12', 'retries=1'):
            options.append('--setopt={}.{}'.format(repo, setting))
    return options


def pg_signing_key(key):
    # DNF imports the same file that was checked. Never turn off RPM verification.
    for base in PG_MIRRORS:
        try:
            result = command('curl', '-q', '-fsSL', '--proto', '=https', '--connect-timeout', '5',
                             '--max-time', '12', '--max-filesize', '65536',
                             base + '/keys/' + key.name, stdout=subprocess.PIPE)
        except subprocess.CalledProcessError:
            continue
        if not result.stdout.startswith(b'-----BEGIN PGP PUBLIC KEY BLOCK-----'):
            continue
        key.write_bytes(result.stdout)
        gpg = shutil.which('gpg') or shutil.which('gpg2')
        if gpg:
            info = command(gpg, '--no-options', '--homedir', key.parent, '--batch',
                           '--with-colons', '--show-keys', key, stdout=subprocess.PIPE)
            lines = info.stdout.decode(errors='replace').splitlines()
            fingerprints = [line.split(':')[9] for line in lines if line.startswith('fpr:')]
            require(sum(line.startswith('pub:') for line in lines) == 1 and fingerprints
                    and fingerprints[0] == PG_FINGERPRINT, 'PGDG 签名公钥指纹不符，已停止。')
            print('PGDG 签名公钥指纹校验通过。', flush=True)
        else:
            print('请在 DNF 导入密钥时核对完整指纹 ' + PG_FINGERPRINT, flush=True)
        return
    raise RuntimeError('无法获取 PGDG 签名公钥，未执行安装。')


def install_postgres():
    with tempfile.TemporaryDirectory(prefix='zzdd-pgdg-') as folder:
        key = Path(folder) / 'PGDG-RPM-GPG-KEY-RHEL'
        pg_signing_key(key)
        for base in PG_MIRRORS:
            print('检查 PostgreSQL 17 仓库元数据 ' + base, flush=True)
            options = pg_repo_args(base, key)
            try:
                command(*options, '--repo=zzdd-pgdg-common', '--repo=zzdd-pgdg-17',
                        '--refresh', 'makecache', cwd='/', timeout=75)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                print('此源元数据下载失败或超时。', flush=True)
                continue
            # Never retry an installation transaction or a user's cancellation.
            print('请核对 DNF 事务，若有意外替换请选 n。', flush=True)
            try:
                command(*options, 'install', 'postgresql17', 'postgresql17-server', cwd='/')
            except subprocess.CalledProcessError:
                raise RuntimeError('DNF 安装失败或已取消。请检查上方输出，未执行 initdb。')
            return
    raise RuntimeError('所有候选源的元数据检查均未通过，未执行安装。')


def check_empty_host(root):
    require(not (STATE / 'cluster').exists(), '已有部署记录，请核对原数据库，禁止新建实例。')
    require(not any(root.glob('*/data/PG_VERSION')) and not (root / 'data/PG_VERSION').exists(),
            '检测到已有数据库，请勿重复初始化。')
    data = root / '17/data'
    require(data.resolve() == data and (not data.exists() or not any(data.iterdir())),
            '数据目录非空或含软链接，停止初始化。')
    require(not any(Path(folder, '.s.PGSQL.5432').exists() for folder in (SOCK, '/tmp')),
            '已有 PostgreSQL 套接字，停止初始化。')
    require(not command('ss', '-H', '-lnt', 'sport = :5432', stdout=subprocess.PIPE).stdout.strip(),
            '5432 已被占用，停止初始化。')
    services = command('systemctl', 'list-unit-files', '--no-legend', '--no-pager',
                       'postgresql*.service', stdout=subprocess.PIPE).stdout.splitlines()
    require(all(line.split()[0] in (b'postgresql-17.service', b'postgresql-17@.service')
                for line in services if line.strip()),
            '发现其他 PostgreSQL 服务，请核对现有实例。')
    return data


def setup_postgres():
    release = dict(line.split('=', 1) for line in Path('/etc/os-release').read_text().splitlines()
                   if '=' in line)
    require(release.get('ID', '').strip('"') == 'alinux' and
            release.get('VERSION_ID', '').strip('"').split('.')[0] == '3'
            and os.uname().machine == 'x86_64', '此安装步骤仅适用于 Alibaba Cloud Linux 3 x86_64。')
    require(sys.stdin.isatty(), '请从交互式终端执行安装')
    root = Path('/var/lib/pgsql')
    check_empty_host(root)
    install_postgres()
    data = check_empty_host(root)
    require((PG17 / 'initdb').is_file() and (PG17 / 'psql').is_file(), '安装未完成')
    if not data.exists():
        data.mkdir(mode=0o700)
        shutil.chown(str(data), 'postgres', 'postgres')
    as_user('postgres', [PG17 / 'initdb', '-D', data, '--encoding=UTF8', '--locale=C',
                         '--auth-local=peer', '--auth-host=scram-sha-256'])
    system('enable', '--now', 'postgresql-17.service')
    require(sql('SHOW data_directory') == str(data) and sql('SHOW server_version').startswith('17.')
            and sql('SHOW listen_addresses') in ('localhost', '127.0.0.1', ''),
            '实例路径、版本或监听范围与预期不符，请检查 postgresql-17.service。')
    print('PostgreSQL 17 已启动，本机连接正常。请重新执行 --dry-run。')


def postgres_report():
    print('PostgreSQL 预检（不安装软件、不初始化数据库）')
    print('系统架构', os.uname().machine)
    print('psql', shutil.which('psql', path=PG_PATH) or '未找到，已检查 ' + PG_PATH)
    for folder in (SOCK, '/tmp'):
        if Path(folder, '.s.PGSQL.5432').is_socket():
            print('发现 5432 套接字', folder)
    for marker in ('data/PG_VERSION', '*/data/PG_VERSION'):
        for path in Path('/var/lib/pgsql').glob(marker):
            print('已有数据目录，请勿重新初始化', path.parent)
    for label, argv in [
        ('已装软件包', ['rpm', '-qa', 'postgresql*']),
        ('已注册服务', ['systemctl', 'list-unit-files', '--no-pager', '--no-legend', 'postgresql*']),
        ('TCP 5432 监听', ['ss', '-H', '-lnt', 'sport = :5432']),
        ('软件源模块', ['dnf', '-q', 'module', 'list', 'postgresql']),
        ('软件源服务端包', ['dnf', '-q', 'list', '--available', 'postgresql*server']),
    ]:
        if not shutil.which(argv[0], path=BIN):
            continue
        print(label, flush=True)
        try:
            result = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=20, env={'PATH': BIN, 'LANG': 'C'})
            print(result.stdout.decode(errors='replace').strip() or
                  ('查询未成功或无匹配项' if result.returncode else '未发现'))
        except (OSError, subprocess.TimeoutExpired):
            print('查询未完成')


def prerequisites(dry_run=False):
    missing = [name for name in ('nginx', 'curl', 'systemctl', 'runuser', 'useradd', 'chown',
                                 'node', 'npm') if not shutil.which(name, path=BIN)]
    if not shutil.which('psql', path=PG_PATH):
        missing.append('psql')
    has_socket = Path(SOCK, '.s.PGSQL.5432').is_socket()
    if dry_run and ('psql' in missing or not has_socket):
        postgres_report()
    require(not missing, '缺少系统命令 ' + ', '.join(missing) + '，请见 docs/family-schedule.md')
    node = shutil.which('node', path=BIN)
    version = command(node, '--version', stdout=subprocess.PIPE).stdout.decode().strip()
    print('Node.js {}，{}'.format(version, node))
    match = re.match(r'^v([0-9]+)\.([0-9]+)\.', version)
    require(match and tuple(map(int, match.groups())) >= (18, 17), '需要 Node.js 18.17 以上，建议 22 或 24。')
    if match[1] not in ('22', '24'):
        print('建议为 FamilySchedule 单独配置 Node.js 22 或 24 LTS。')
    require(has_socket,
            '未找到本机 PostgreSQL 套接字 /var/run/postgresql/.s.PGSQL.5432，请先确认服务。')
    return unit(node)


def check_service(service):
    if not UNIT.exists():
        return
    old = service.replace(b'After=network.target postgresql.service postgresql-17.service',
                          b'After=network.target postgresql.service')
    require(UNIT.read_bytes() in (old, service), '已有服务配置与预期不符，未覆盖')


def preflight(service, snippet, enabled):
    managed = (STATE / 'cluster').is_file()
    paths = [ROOT, ROOT / 'releases', STATE, ENV.parent, ENV, UNIT, SNIP, Path(RUN['HOME'])]
    for path in paths:
        require(not path.is_symlink(), '目标是软链接 ' + str(path))
        require(managed or not path.exists(), '发现未托管的文件或目录 ' + str(path))
    try:
        account = pwd.getpwnam(USER)
    except KeyError:
        account = None
    if account:
        require(managed and account.pw_uid != 0 and account.pw_dir == RUN['HOME']
                and account.pw_shell.endswith('/nologin'), 'fsapp 系统用户冲突')
    if ENV.exists():
        validate_env()
    check_service(service)
    if CURRENT.is_symlink():
        require(CURRENT.resolve(strict=True).parent == ROOT / 'releases' and
                enabled and account and UNIT.exists() and ENV.exists(), '当前版本或配置不完整')
    else:
        require(not CURRENT.exists() and not enabled, '入口或 current 已存在，拒绝接管')
    require(SNIP.exists() == enabled and (not enabled or SNIP.read_bytes() == snippet),
            'FamilySchedule 代理片段与预期不符')
    with socket.socket() as sock:
        sock.settimeout(2)
        if sock.connect_ex(('127.0.0.1', 3001)) == 0:
            require(enabled and subprocess.call(['systemctl', 'is-active', '--quiet', UNIT.name]) == 0,
                    '端口 3001 正被其他服务使用，已停止')
    return account, inspect_db(managed)


def switch(release):
    link = ROOT / ('.current-' + secrets.token_hex(4))
    link.symlink_to(release)
    link.replace(CURRENT)
    system('restart', UNIT.name)
    for _ in range(30):
        response = subprocess.run(['curl', '-q', '-s', '--max-time', '3', '--noproxy', '*',
                                   '-o', '/dev/null', '-w', '%{http_code}',
                                   'http://127.0.0.1:3001/family-schedule/login'], stdout=subprocess.PIPE)
        if response.stdout == b'200':
            system('is-active', '--quiet', UNIT.name)
            return
        time.sleep(1)
    raise RuntimeError('服务未就绪，请查看 journalctl -u family-schedule -n 80')


def restore(backup, before):
    record = json.loads((backup / 'release.json').read_text())
    previous = record['previous']
    require(CURRENT.is_symlink() and CURRENT.resolve() == ROOT / 'releases' / backup.name,
            '当前版本已改变，停止回滚')
    if previous:
        old = Path(previous)
        require(old.is_dir() and old.resolve().parent == ROOT / 'releases', '旧版本不可用')
        switch(old)
        retry(lambda: check_web(before))
    else:
        conf = Path(record['conf'])
        original = (backup / 'before.conf').read_bytes()
        deployed = (backup / 'after.conf').read_bytes()
        require(conf.read_bytes() in (original, deployed) and
                (not SNIP.exists() or SNIP.read_bytes() == (backup / 'snippet').read_bytes()),
                '配置另有修改，请手工核对 ' + str(backup))
        if conf.read_bytes() != original:
            write(conf, original)
            nginx('-t')
            nginx('-s reload')
        if SNIP.exists():
            SNIP.unlink()
        system('disable', '--now', UNIT.name)
        CURRENT.unlink()
        retry(lambda: check_site(before))
    (backup / 'restored').touch()
    print('已回滚，数据库、账号和密钥均保留。')


def activate(release, conf, original, target, snippet, before):
    previous = str(CURRENT.resolve(strict=True)) if CURRENT.is_symlink() else None
    backup = STATE / release.name
    backup.mkdir(mode=0o700)
    (backup / 'release.json').write_text(json.dumps(dict(previous=previous, conf=str(conf))))
    (backup / 'before.conf').write_bytes(original)
    (backup / 'after.conf').write_bytes(target)
    (backup / 'snippet').write_bytes(snippet)
    require(conf.read_bytes() == original, '构建期间站点配置有变化，未切换')
    check_site(before)
    try:
        system('enable', UNIT.name)
        switch(release)
        if target != original:
            require(conf.read_bytes() == original and not SNIP.exists(), '代理配置发生变化')
            write(SNIP, snippet)
            write(conf, target)
            nginx('-t')
            nginx('-s reload')
        retry(lambda: check_web(before))
        write(STATE / 'latest', release.name.encode())
    except BaseException:
        if CURRENT.is_symlink() and CURRENT.resolve() == release:
            print('验收失败，尝试恢复，备份目录 ' + str(backup), file=sys.stderr)
            restore(backup, before)
        raise
    print('发布及验收完成 https://zzdd.site/family-schedule，版本 ' + release.name)


def publish(bundle, dry_run):
    require(bundle.testzip() is None and 'source/prisma/schema.prisma' in bundle.namelist(),
            '发布包不完整')
    revision = bundle.read('revision').decode()
    require(re.fullmatch('[a-f0-9]{40,64}', revision), '无效的 Git 版本')
    service = prerequisites(dry_run)
    conf = active_config()
    original = conf.read_bytes()
    target = configured(original.decode(), bundle.read('docstore.conf').decode()).encode()
    snippet = bundle.read('family-schedule.conf')
    before = baseline()
    print('站点 {}，/docstore 状态 {}，{}重载 Nginx'.format(
        conf, before['/docstore'][0], '无需' if target == original else '需要'))
    account, (cluster, role, owner) = preflight(service, snippet, target == original)
    print('{} family_schedule，角色 fsapp，注册关闭。'.format('复用' if owner else '新建空库'))
    if dry_run:
        print('预检完成，未构建、建库、发布或重载服务。')
        return
    STATE.mkdir(parents=True, mode=0o700, exist_ok=True)
    if not (STATE / 'cluster').exists():
        write(STATE / 'cluster', cluster.encode())
    (ROOT / 'releases').mkdir(parents=True, exist_ok=True)
    if not account:
        command('useradd', '--system', '--create-home', '--home-dir', RUN['HOME'],
                '--shell', '/sbin/nologin', USER)
    init_env()
    ensure_db(role, owner)
    release = ROOT / 'releases' / (time.strftime('%Y%m%d-%H%M%S-') + revision[:12] + '-' + secrets.token_hex(3))
    print('构建 ' + str(release), flush=True)
    build(bundle, release)
    check_service(service)
    if not UNIT.exists() or UNIT.read_bytes() != service:
        write(UNIT, service)
    system('daemon-reload')
    activate(release, conf, original, target, snippet, before)


def interrupted(*_):
    raise KeyboardInterrupt()


def main():
    parser = argparse.ArgumentParser(description='FamilySchedule 独立发布')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true')
    mode.add_argument('--rollback', action='store_true')
    mode.add_argument('--create-parent', action='store_true')
    mode.add_argument('--setup-postgres', action='store_true', help='仅首次安装 PostgreSQL 17')
    args = parser.parse_args()
    require(os.geteuid() == 0, '请使用 sudo')
    os.umask(0o022)
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    with open('/run/zzdd-site-deploy.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.setup_postgres:
            setup_postgres()
        elif args.rollback:
            require((STATE / 'latest').is_file(), '尚无发布记录')
            backup = STATE / (STATE / 'latest').read_text().strip()
            require(backup.parent == STATE and not (backup / 'restored').exists(), '已回滚或版本无效')
            restore(backup, baseline())
        elif args.create_parent:
            inspect_db(True)
            create_parent()
        else:
            with ZipFile(sys.argv[0]) as bundle:
                publish(bundle, args.dry_run)


if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        if '--dry-run' in sys.argv:
            sys.exit('预检未通过，未发布。{}'.format(error))
        if '--setup-postgres' in sys.argv:
            sys.exit('PostgreSQL 准备未完成。{}'.format(error))
        sys.exit('操作未完成，请检查上述输出和 /var/backups/family-schedule。{}'.format(error))
