"""Server entry point. Only a switch changes DB_PRIMARY, only a code release changes the app tree."""
import argparse
import fcntl
import gzip
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
from zipfile import ZipFile

import database as db
from database import Connection, atomic, require
from site_helpers import request

APP = Path('/var/www/docstore')
ENV = APP / '.env.local'
STATE = Path('/var/backups/zzdd-docstore')
CONFIG = STATE / 'local.json'
RELEASES = APP.parent / '.docstore-releases'
UNIT = Path('/etc/systemd/system/zzdd-docstore-backup.service')
TIMER = UNIT.with_suffix('.timer')
TOOL = STATE / 'backup.zip'
DB_KEYS = ('DATABASE_URL', 'DATABASE_URL_REMOTE', 'DATABASE_URL_LOCAL', 'DB_PRIMARY')
LOG = 'docstore'
DB_ASSIGNMENT = re.compile(r'^\s*(?:export\s+)?(' + '|'.join(DB_KEYS) + r')\s*(?:=|:\s)')


def settings(raw):
    # Accept plain and quoted dotenv values; never source shell code.
    values = {}
    for line in raw.decode().splitlines():
        match = re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.*?)\s*$', line)
        if not match:
            continue
        k, val = match.groups()
        if k not in DB_KEYS + ('JWT_SECRET', 'NEXT_PUBLIC_APP_URL', 'NEXT_PUBLIC_BASE_PATH'):
            continue
        require(k not in values, '环境文件中有重复配置 ' + k)
        if val.startswith(('"', "'")):
            require(len(val) > 1 and val[-1] == val[0], '配置格式不支持 ' + k)
            val = val[1:-1]
        else:
            val = val.split('#', 1)[0].strip()
        if k in DB_KEYS:
            require(not any(c in val for c in '$\\\n"'), '连接串特殊字符需要 URI 编码。')
        values[k] = val
    return values


def read_config():
    require(APP.is_dir() and APP.resolve() == APP and ENV.is_file() and not ENV.is_symlink(),
            '需要真实目录 /var/www/docstore 和 .env.local。')
    raw = ENV.read_bytes()
    values = settings(raw)
    require(values.get('DATABASE_URL'), '.env.local 需要明确指定 DATABASE_URL。')
    # next start loads .env.production.local before .env.local, then .env.production and .env.
    # Only the legacy DATABASE_URL is guaranteed to stay explicit across both switch directions.
    for name in ('.env.production.local', '.env.production', '.env'):
        other = APP / name
        require(not other.is_symlink(), name + ' 为软链接，请先核对配置。')
        if other.exists():
            matches = (DB_ASSIGNMENT.match(line) for line in
                       other.read_text(encoding='utf-8-sig').splitlines())
            keys = {match[1] for match in matches if match}
            if name != '.env.production.local' and 'DATABASE_URL' in keys:
                keys.remove('DATABASE_URL')
                print(name + ' 的 DATABASE_URL 已由 .env.local 覆盖，忽略旧值。')
            require(not keys, name + ' 另有数据库配置 ' + ', '.join(sorted(keys)) + '，请先核对。')
    require(values.get('JWT_SECRET'), '未找到 JWT_SECRET，请先核对现有环境。')
    mode = values.get('DB_PRIMARY', 'remote')
    require(mode in ('remote', 'local') and ('DB_PRIMARY' in values or not values.get('DATABASE_URL_LOCAL')),
            '主库选择存在歧义。')
    remote = Connection(values.get('DATABASE_URL_REMOTE') or values.get('DATABASE_URL', ''), True)
    active = remote if mode == 'remote' else Connection(values.get('DATABASE_URL_LOCAL', ''), False)
    require(values.get('DATABASE_URL') == active.url, 'DATABASE_URL 和当前主库不一致，请先人工确认。')
    return raw, values, active, remote


def new_env(raw, target, remote):
    keep = [line for line in raw.decode().splitlines() if not re.match(
        r'^\s*(?:export\s+)?(' + '|'.join(DB_KEYS) + r')\s*=', line)]
    keep += ['DB_PRIMARY=' + ('remote' if target.remote else 'local'),
             'DATABASE_URL="' + target.url + '"',
             'DATABASE_URL_REMOTE="' + (target.url if target.remote else remote.url) + '"']
    if not target.remote:
        keep.append('DATABASE_URL_LOCAL="' + target.url + '"')
    return ('\n'.join(keep) + '\n').encode()


def write_env(raw, uid, dest=None):
    dest = dest or ENV
    atomic(dest, raw)
    os.chown(str(dest), uid, -1)


def run(*args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def pm2(*args, **kwargs):
    # Interact with the existing daemon only. Never start a second PM2 under sudo.
    candidates = {'root', os.environ.get('SUDO_USER') or 'root'}
    owners = [pwd.getpwnam(n) for n in candidates if
              (Path(pwd.getpwnam(n).pw_dir) / '.pm2/rpc.sock').is_socket()]
    require(len(owners) == 1, '请用管理 docstore 的 PM2 用户连接，需唯一的运行中 PM2。')
    owner = owners[0]
    prefix = ['runuser', '-u', owner.pw_name, '--'] if owner.pw_uid else []
    env = {'PATH': os.environ['PATH'], 'HOME': owner.pw_dir, 'PM2_HOME': owner.pw_dir + '/.pm2'}
    return run(*prefix, 'pm2', *args, cwd='/', env=env, timeout=60, **kwargs)


def process():
    rows = json.loads(pm2('jlist', stdout=subprocess.PIPE).stdout)
    matches = [r['pm2_env'] for r in rows if r['name'] == LOG]
    require(len(matches) == 1, '需要唯一的 PM2 docstore 进程。')
    item = matches[0]
    require(item.get('pm_cwd') == str(APP) and item.get('status') in ('online', 'stopped'),
            'PM2 工作目录或进程状态与预期不符。')
    require((item.get('NODE_ENV') or (item.get('env') or {}).get('NODE_ENV') or 'production')
            == 'production', 'PM2 未使用生产环境，请核对 NODE_ENV。')
    require(not any(key in item or key in (item.get('env') or {}) for key in DB_KEYS),
            'PM2 直接注入了数据库配置，可能覆盖 .env.local，请先核对。')
    return item


def app_uid(item):
    # A world-readable rsync copy may have been owned by root even if PM2 is not.
    identity = item.get('uid')
    if identity is None:
        identity = item.get('username')
    if identity is None:
        return ENV.stat().st_uid
    if str(identity).isdigit():
        return pwd.getpwuid(int(identity)).pw_uid
    return pwd.getpwnam(identity).pw_uid


def stop():
    if process()['status'] != 'stopped':
        pm2('stop', LOG)
    require(process()['status'] == 'stopped', 'PM2 未停止 DocStore。')
    for _ in range(15):
        if not run('ss', '-H', '-lnt', 'sport = :3000', stdout=subprocess.PIPE).stdout.strip():
            return
        time.sleep(1)
    raise RuntimeError('3000 端口仍有进程写入风险，未切换。')


def check_http():
    require(request('/docstore/login')[0] == 200, '登录页验收失败')
    code, body, _ = request('/docstore/api/view/check-' + secrets.token_hex(16))
    require(code == 404 and '内容不存在'.encode() in body, '业务 API 查询验收失败')


def start():
    pm2('restart', LOG)
    for attempt in range(12):
        try:
            check_http()
            require(process()['status'] == 'online', 'PM2 未就绪')
            return
        except (RuntimeError, subprocess.CalledProcessError):
            if attempt == 11:
                raise
            time.sleep(1)


def state_dir():
    require(not STATE.is_symlink(), '备份路径异常')
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(STATE.stat().st_uid == 0 and not STATE.stat().st_mode & 0o077, '备份目录必须由 root 独占')


def local_state(remote, active):
    state = json.loads(CONFIG.read_bytes()) if CONFIG.exists() else {}
    require(not state or state['project'] == remote.project, 'Supabase 项目与原记录不符')
    if not active.remote:
        require(state and state.get('ready') and Connection(state['url'], False).pg == active.pg,
                '当前本机连接不属于本工具管理的库。')
    db.inspect_cluster(state)


def save(blob, label):
    filename = time.strftime('%Y%m%d-%H%M%S-') + label + '-' + secrets.token_hex(4) + '.json.gz'
    atomic(STATE / filename, gzip.compress(blob))
    print('本地快照', STATE / filename, flush=True)


def backup(active, remote):
    require(not active.remote, '当前主库是 Supabase，已禁止反向备份。')
    local_state(remote, active)
    blob = db.snapshot(active)
    save(blob, 'scheduled')
    ident = secrets.token_hex(12)
    db.archive(remote, blob, ident)
    for old in sorted(STATE.glob('*-scheduled-*.json.gz'), reverse=True)[28:]:
        if old.stat().st_mtime < time.time() - 7 * 86400:
            old.unlink()
    print('Supabase 快照回读一致，编号', ident)


def switch(raw, active, remote, ddl, mode, restore_id=None):
    if mode == 'migrate_local':
        require(active.remote, '当前已是本机主库，不重复导入。')
    elif mode == 'switch_remote':
        require(not active.remote, '当前已是 Supabase 主库。')
    else:
        require(mode == 'restore_local' and restore_id, '恢复需要指定快照编号')
    local_state(remote, active)
    target = (remote if mode == 'switch_remote' else db.provision(CONFIG, remote.project)).fresh()
    restored = db.read_archive(remote, restore_id) if restore_id else None
    # Make sure the source and the existing service are recognizable before downtime.
    db.snapshot(active)
    if restore_id:
        require(input('恢复历史数据会切换线上版本，请再次输入快照编号确认：').strip() == restore_id,
                '已取消恢复')
    item = process()
    was_online = item['status'] == 'online'
    if was_online:
        check_http()
    uid = app_uid(item)
    require(ENV.read_bytes() == raw, '配置在准备期间发生变化')
    atomic(STATE / (time.strftime('%Y%m%d-%H%M%S-before-') + secrets.token_hex(8) + '.env'), raw)
    changed = False
    try:
        stop()
        source = db.snapshot(active)
        save(source, 'before-switch')
        blob = restored or source
        db.import_snapshot(target, blob, ddl)
        ident = secrets.token_hex(12)
        db.archive(remote, source, ident)
        print('切换前 Supabase 快照编号', ident, flush=True)
        require(db.snapshot(active) == source, '停机期间源数据变化，已中止。')
        require(ENV.read_bytes() == raw, '环境文件被其他进程修改')
        changed = True
        write_env(new_env(raw, target, remote), uid)
        start()
    except BaseException:
        if changed:
            stop()
            require(db.snapshot(target) == blob, '新库可能已有写入，保留新配置并停机，需人工核对。')
            write_env(raw, uid)
        if was_online:
            start()
        print('切换失败，已恢复原配置及原服务状态。', file=sys.stderr)
        raise
    print('切换和验收完成，主库', 'Supabase' if target.remote else '本地 PostgreSQL',
          'schema', target.schema)


def schedule(enable):
    if not enable:
        require(TIMER.exists() and b'zzdd-docstore-backup' in TIMER.read_bytes(), '没有托管定时器')
        run('systemctl', 'disable', '--now', TIMER.name)
        return
    files = {
        UNIT: ("""[Unit]
Description=zzdd-docstore-backup
After=network-online.target postgresql-17.service
[Service]
Type=oneshot
UMask=0077
ExecStart=/usr/bin/python3 -I {} --scheduled
""".format(TOOL)).encode(),
        TIMER: b"""[Unit]
Description=zzdd-docstore-backup every six hours
[Timer]
OnCalendar=*-*-* 00,06,12,18:00:00
Persistent=true
[Install]
WantedBy=timers.target
"""}
    for path, body in files.items():
        require(not path.is_symlink() and (not path.exists() or path.read_bytes() == body),
                '发现其他定时配置，拒绝覆盖 ' + str(path))
    atomic(TOOL, Path(sys.argv[0]).read_bytes())
    for path, body in files.items():
        atomic(path, body)
    run('systemctl', 'daemon-reload')
    run('systemctl', 'enable', '--now', TIMER.name)
    run('systemctl', 'is-active', '--quiet', TIMER.name)


def build(bundle, values):
    revision = bundle.read('revision').decode()
    require(re.fullmatch('[0-9a-f]{40,64}', revision) and bundle.testzip() is None, '非法发布包')
    stage = RELEASES / (revision[:12] + '-' + secrets.token_hex(5))
    stage.mkdir(mode=0o755)
    for member in bundle.namelist():
        if member.startswith('source/'):
            rel = Path(member[7:])
            require(not rel.is_absolute() and '..' not in rel.parts and
                    not rel.name.startswith('.env'), '非法源码路径')
            dest = stage / rel
            dest.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            dest.write_bytes(bundle.read(member))
            dest.chmod(0o644)
    require(db.digest((stage / 'prisma/schema.prisma').read_bytes()) == db.SCHEMA_HASH,
            'DocStore 模型有变更，停止发布。')
    builder = 'docstorebuild'
    home = '/var/lib/docstorebuild'
    try:
        user = pwd.getpwnam(builder)
    except KeyError:
        require(not Path(home).exists(), '构建账号目录已存在')
        run('useradd', '--system', '--create-home', '--home-dir', home, '--shell', '/sbin/nologin', builder)
        user = pwd.getpwnam(builder)
    require(user.pw_dir == home and user.pw_shell.endswith('/nologin') and user.pw_uid != 0, '构建用户冲突')
    run('chown', '-R', builder, stage)
    env = dict(PATH=os.environ['PATH'], HOME=home, LANG='C', NEXT_TELEMETRY_DISABLED='1',
               NEXT_PUBLIC_BASE_PATH='/docstore', CIRCLE_NODE_TOTAL='2',
               NEXT_PUBLIC_APP_URL=values.get('NEXT_PUBLIC_APP_URL') or 'https://zzdd.site',
               DATABASE_URL='postgresql://build@127.0.0.1:1/no_database', JWT_SECRET=secrets.token_hex(32))
    for args in [('ci', '--include=dev', '--no-audit', '--no-fund'), ('run', 'build')]:
        run('runuser', '-u', builder, '--', 'npm', *args, env=env, cwd=str(stage))
    manifest = json.loads((stage / '.next/routes-manifest.json').read_bytes())
    require(manifest.get('basePath') == '/docstore', '发布目录不符')
    run('chown', '-R', 'root:root', stage)
    (stage / '.zzdd-revision').write_text(stage.name)
    return stage


def legacy_files():
    """Carry shadowed URL-only files through a code release without losing other settings."""
    result = {}
    for name in ('.env.production.local', '.env.production', '.env'):
        path = APP / name
        if not path.exists():
            continue
        content = path.read_bytes()
        for line in content.decode('utf-8-sig').splitlines():
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            require(name != '.env.production.local' and
                    re.match(r'^\s*(?:export\s+)?DATABASE_URL\s*=', line),
                    name + ' 包含额外设置，请在代码发布前核对。')
        result[name] = content
    return result


def replace_tree(target, raw):
    require(target.parent == RELEASES and target.is_dir() and not target.is_symlink(), '版本目录异常')
    old = RELEASES / ('old-' + secrets.token_hex(10))
    uid = app_uid(process())
    require(ENV.read_bytes() == raw, '构建期间配置发生变化')
    # The current database choice and the JWT secret always follow the running app.
    write_env(raw, uid, target / '.env.local')
    try:
        stop()
        APP.rename(old)
        target.rename(APP)
        start()
    except BaseException:
        if old.exists():
            if APP.exists():
                stop()
                APP.rename(target)
            old.rename(APP)
        start()
        raise
    return old


def publish(bundle, raw, values, rollback=False):
    item = process()
    require(item['status'] == 'online' and Path(item.get('pm_exec_path', '')).name in
            ('npm', 'npm-cli.js', 'next', 'next-server'), '仅支持现有 PM2 npm/next 启动方式。')
    require(not os.path.ismount(str(APP)) and not RELEASES.is_symlink(), '不支持挂载点或软链接发布目录')
    RELEASES.mkdir(mode=0o711, exist_ok=True)
    require(RELEASES.stat().st_uid == 0 and not RELEASES.stat().st_mode & 0o022, '版本目录权限不符')
    check_http()
    record = STATE / 'latest.json'
    if rollback:
        plan = json.loads(record.read_bytes())
        require((APP / '.zzdd-revision').read_text() == plan['current'], '代码已另行变动')
        target = RELEASES / plan['previous']
    else:
        legacy = legacy_files()
        target = build(bundle, values)
        require(legacy_files() == legacy, '构建期间其他环境配置发生变化。')
        for name, content in legacy.items():
            write_env(content, app_uid(item), target / name)
    previous = replace_tree(target, raw)
    if rollback:
        record.unlink()
    else:
        atomic(record, json.dumps(dict(previous=previous.name, current=target.name)).encode())
    print('DocStore 代码切换完成，保留原目录', previous)


def main():
    parser = argparse.ArgumentParser(description='DocStore 发布、迁移及快照管理')
    actions = parser.add_mutually_exclusive_group()
    for name in ('dry-run', 'rehearse', 'migrate-local', 'switch-remote', 'backup', 'list-backups',
                 'rollback', 'enable-backups', 'disable-backups', 'scheduled'):
        actions.add_argument('--' + name, action='store_const', const=name.replace('-', '_'), dest='mode')
    actions.add_argument('--restore-local', metavar='ID')
    args = parser.parse_args()
    mode = 'restore_local' if args.restore_local else args.mode
    require(os.geteuid() == 0, '请使用 sudo')
    os.umask(0o022)
    def interrupt(*_):
        raise KeyboardInterrupt()
    signal.signal(signal.SIGHUP, interrupt)
    signal.signal(signal.SIGTERM, interrupt)
    with open('/run/zzdd-site-deploy.lock', 'a') as lock, ZipFile(sys.argv[0]) as bundle:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if mode == 'disable_backups':
            return schedule(False)
        raw, values, active, remote = read_config()
        if mode == 'scheduled' and active.remote:
            print('Supabase 为主库，跳过回传。')
            return
        if mode == 'list_backups':
            rows = db.sql(remote, db.START + 'SELECT id,created_at,octet_length(payload) FROM ' +
                          db.VAULT + ' ORDER BY created_at DESC LIMIT 100; COMMIT;')
            print(rows.decode())
            return
        if mode != 'dry_run':
            state_dir()
        if mode in ('scheduled', 'backup', 'enable_backups'):
            require(not Path('/etc/cron.d/docstore-backup').exists(), '请先停用旧的覆盖式 cron 任务')
            backup(active, remote)
            if mode == 'enable_backups':
                schedule(True)
            return
        model = APP / 'prisma/schema.prisma'
        if model.exists():
            require(db.digest(model.read_bytes()) == db.SCHEMA_HASH, '线上 Prisma 模型与审核版本不同')
        if mode in ('dry_run', 'rehearse', 'migrate_local', 'switch_remote', 'restore_local'):
            require(not Path('/etc/cron.d/docstore-backup').exists(), '请先停用旧的覆盖式 cron 任务')
            status = process()['status']
            print('PM2 docstore', status, '主库', 'Supabase' if active.remote else '本地')
            if status == 'online' and mode in ('dry_run', 'rehearse'):
                check_http()
            local_state(remote, active)
            ddl = bundle.read('schema.sql').decode()
            if mode == 'dry_run':
                db.snapshot(active)
                require(db.sql(remote, "SELECT has_database_privilege(current_database(),'CREATE');") == b't',
                        'Supabase 账号无法创建备份 schema')
                print('预检完成，未停服、建库或修改数据。')
            elif mode == 'rehearse':
                require(active.remote, '仅在首次迁移前演练')
                blob = db.snapshot(active)
                target = db.provision(CONFIG, remote.project).fresh()
                db.import_snapshot(target, blob, ddl, rehearse=True)
                db.archive(remote, blob, secrets.token_hex(12), rehearse=True)
                print('演练通过，已回滚导入和远端备份事务，保留独立空库和角色。')
            else:
                switch(raw, active, remote, ddl, mode, args.restore_local)
        else:
            publish(bundle, raw, values, mode == 'rollback')


if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        # Avoid exposing dotenv, row data or credentials in SSH and systemd logs.
        message = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        if isinstance(exc, subprocess.CalledProcessError):
            message = '{} 退出码 {}'.format(Path(str(exc.cmd[0])).name, exc.returncode)
        sys.exit('DocStore 操作未完成。' + message)
