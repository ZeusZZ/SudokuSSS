"""DocStore only. No shell evaluation of environment files, SQL dumps or connection URLs."""
import base64
import gzip
import hashlib
import json
import os
import io
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
from urllib.parse import parse_qsl, unquote, urlsplit, urlencode

PSQL = '/usr/pgsql-17/bin/psql'
SOCKET = '/var/run/postgresql'
COLUMNS = {
    'users': 'id username password displayName parentUserId deletedAt createdAt updatedAt',
    'templates': 'id userId name isDefault description fields primaryFieldId createdAt updatedAt',
    'contents': 'id userId templateId title data slug createdByUsername createdByDisplayName createdAt updatedAt',
}
TABLES = ('users', 'templates', 'contents')
SCHEMA_HASH = '0b0a67a6083ec23fc879217568778efa6b98c997287b63a9fe99157a36aaf777'
MAX_SIZE = 64 * 1024 * 1024
START = """BEGIN;
SET LOCAL timezone='UTC';
SET LOCAL statement_timeout='90s';
SET LOCAL lock_timeout='5s';
SET LOCAL row_security=off;
SET LOCAL search_path=pg_catalog;
"""


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            tmp.replace(path)
        finally:
            if tmp.exists():
                tmp.unlink()


class Connection:
    def __init__(self, url, remote):
        self.url, self.remote = url, remote
        u = urlsplit(url)
        require(u.scheme in ('postgres', 'postgresql') and u.username and u.password and
                not u.fragment and not any(c.isspace() for c in url), '数据库连接串不完整，请按 URI 编码。')
        user, host = unquote(u.username), u.hostname or ''
        opts = parse_qsl(u.query, keep_blank_values=True)
        require(len(dict(opts)) == len(opts) and not set(dict(opts)).intersection(
            {'host', 'hostaddr', 'port', 'user', 'dbname', 'options', 'service', 'socket'}),
            '连接串含重复参数或覆盖目标的参数。')
        self.schema = dict(opts).get('schema', 'public')
        require(re.fullmatch('public|docstore_[0-9a-f]{16}', self.schema), '不支持的 DocStore schema')
        if remote:
            direct = re.fullmatch(r'db\.([a-z0-9]+)\.supabase\.co', host)
            pool = re.fullmatch(r'[a-z0-9-]+\.pooler\.supabase\.com', host)
            require((direct or pool) and u.path == '/postgres' and (u.port or 5432) in (5432, 6543),
                    '备份目标必须是 Supabase postgres 数据库，使用直连或共享池。')
            self.project = direct[1] if direct else user.rsplit('.', 1)[-1]
            require(re.fullmatch('[a-z0-9]+', self.project) and (direct or '.' in user),
                    '无法确认 Supabase 项目。')
        else:
            require((host, u.port, user, u.path) == ('127.0.0.1', 5432, 'docstore_app', '/docstore'),
                    '拒绝访问其他本地数据库。')
        # PG tools use direct or session mode. Keep Prisma options only in the application URL.
        tls = dict(opts).get('sslmode')
        self.pg = dict(PGHOST=host, PGPORT='5432', PGUSER=user, PGPASSWORD=unquote(u.password),
                       PGDATABASE=u.path[1:], PGSSLMODE=(tls if tls in ('verify-ca', 'verify-full') else 'require')
                       if remote else 'disable')

    def fresh(self):
        u = urlsplit(self.url)
        opts = dict(parse_qsl(u.query, keep_blank_values=True))
        opts['schema'] = 'docstore_' + secrets.token_hex(8)
        return Connection(u._replace(query=urlencode(opts)).geturl(), self.remote)


def sql(conn, statement):
    env = dict(PATH='/usr/bin:/bin:/usr/sbin:/sbin', LANG='C', PGCONNECT_TIMEOUT='12',
               PGCLIENTENCODING='UTF8', PGAPPNAME='docstore-deploy')
    args = [PSQL, '-X', '-qAtw', '-v', 'ON_ERROR_STOP=1', '-v', 'VERBOSITY=sqlstate', '-f', '-']
    if conn is None:
        args = ['runuser', '-u', 'postgres', '--'] + args + ['-h', SOCKET, '-p', '5432', '-d', 'postgres']
        label = '本机 PostgreSQL 17'
    else:
        env.update(conn.pg)
        label = 'Supabase' if conn.remote else 'docstore'
    # Never put row data, SQL or credentials on the command line or in a failure message.
    result = subprocess.run(args, input=statement.encode(), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, cwd='/', env=env, timeout=180)
    if result.returncode:
        code = re.search(rb'ERROR:\s+([0-9A-Z]{5})\b', result.stderr)
        raise RuntimeError('{} 操作失败，{}。'.format(label, 'SQLSTATE ' + code[1].decode()
                           if code else '请检查网络、连接配置、权限及表结构'))
    return result.stdout.strip()


def inspect_cluster(state):
    ident = sql(None, "SELECT system_identifier FROM pg_control_system() WHERE current_setting('server_version_num')::int / 10000=17;")
    require(ident.isdigit(), '需要现有 PostgreSQL 17。')
    if state:
        require(state['cluster'] == ident.decode(), 'PostgreSQL 实例变化，请先核对。')
    role = sql(None, """SELECT rolcanlogin AND NOT (rolsuper OR rolcreaterole OR rolcreatedb OR
        rolreplication OR rolbypassrls OR EXISTS(SELECT 1 FROM pg_auth_members WHERE member=r.oid))
        FROM pg_roles r WHERE rolname='docstore_app';""")
    owner = sql(None, "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname='docstore';")
    require((state or not (role or owner)) and role in (b'', b't') and owner in (b'', b'docstore_app'),
            '发现未托管的 docstore 库、角色或授权不符，拒绝接管。')
    if state and state.get('ready'):
        require(owner and role, '本地角色或库丢失，停止操作。')
    return ident.decode(), role, owner


def provision(file, project):
    state = json.loads(file.read_bytes()) if file.exists() else {}
    cluster, role, owner = inspect_cluster(state)
    if not state:
        state = dict(cluster=cluster, project=project,
                     url='postgresql://docstore_app:' + secrets.token_hex(32) +
                         '@127.0.0.1:5432/docstore?connection_limit=5')
        atomic(file, json.dumps(state).encode())
    require(state['project'] == project, 'Supabase 项目已变化。')
    local = Connection(state['url'], False)
    if not role:
        password = local.pg['PGPASSWORD']
        require(re.fullmatch('[a-f0-9]{64}', password), '本地配置异常')
        sql(None, "SET password_encryption='scram-sha-256'; CREATE ROLE docstore_app LOGIN "
            "NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '" + password + "';")
    if not owner:
        sql(None, 'CREATE DATABASE docstore OWNER docstore_app TEMPLATE template0 ENCODING \'UTF8\';')
    if not state.get('ready'):
        sql(None, 'REVOKE ALL ON DATABASE docstore FROM PUBLIC;')
        require(sql(local, 'SELECT current_user;') == b'docstore_app', '本机连接异常')
        atomic(file, json.dumps(dict(state, ready=True)).encode())
    return local


def counts(blob):
    require(0 < len(blob) <= MAX_SIZE, '快照为空或超过 64 MiB。')
    data = json.loads(blob)
    require(set(data) == set(TABLES), '快照表不完整')
    ids = {}
    for name in TABLES:
        rows = data[name]
        keys = set(COLUMNS[name].split())
        require(isinstance(rows, list) and all(set(r) == keys and r['id'] for r in rows),
                name + ' 字段不符，请先审核数据库结构')
        ids[name] = {r['id'] for r in rows}
        require(len(ids[name]) == len(rows), name + ' 主键重复')
    require(ids['users'], '拒绝迁移或备份没有用户的库。')
    require(all(r['parentUserId'] is None or r['parentUserId'] in ids['users'] for r in data['users'])
            and all(r['userId'] in ids['users'] for name in TABLES[1:] for r in data[name])
            and all(r['templateId'] in ids['templates'] for r in data['contents']), '业务外键不完整')
    return tuple(len(ids[n]) for n in TABLES)


def expression(schema):
    # One SELECT gives all three tables the same PostgreSQL snapshot.
    return "jsonb_build_object(" + ','.join(
        "'{0}', (SELECT COALESCE(jsonb_agg(to_jsonb(t) ORDER BY id COLLATE \"C\"),'[]'::jsonb) "
        "FROM {1}.{0} t)".format(table, schema) for table in TABLES) + ')'


def snapshot(conn):
    # Check even the columns of empty tables. Never turn a query error into an empty result.
    columns = sql(conn, "SELECT jsonb_object_agg(table_name, names) FROM (SELECT table_name, "
                  "jsonb_agg(column_name) names FROM information_schema.columns WHERE table_schema='" +
                  conn.schema + "' AND table_name IN ('users','templates','contents') GROUP BY table_name) t;")
    existing = json.loads(columns or b'{}') or {}
    require(all(set(existing.get(name, [])) == set(COLUMNS[name].split()) for name in TABLES),
            'DocStore 表结构不符，暂停以避免漏字段。')
    blob = sql(conn, START + 'SELECT ' + expression(conn.schema) + '; COMMIT;')
    print('users={} templates={} contents={}'.format(*counts(blob)), flush=True)
    return blob


def copy_buffer(blob):
    # COPY data is not interpolated into SQL text and cannot be parsed as psql commands.
    return ("CREATE TEMP TABLE incoming (body text) ON COMMIT DROP;\n"
            "COPY pg_temp.incoming FROM STDIN;\n" + base64.b64encode(blob).decode() + "\n\\.\n")


def import_snapshot(target, blob, ddl, rehearse=False):
    counts(blob)
    ns = target.schema
    require(ns != 'public', '不允许覆盖现有业务表。')
    script = START + 'CREATE SCHEMA ' + ns + '; REVOKE ALL ON SCHEMA ' + ns + ' FROM PUBLIC;\n'
    if target.remote:
        script += 'REVOKE ALL ON SCHEMA ' + ns + ' FROM anon, authenticated, service_role;\n'
    script += 'SET LOCAL search_path=' + ns + ',pg_catalog;\n' + ddl + '\n' + copy_buffer(blob)
    src = "convert_from(decode(body,'base64'),'UTF8')::jsonb"
    for name in TABLES:
        script += ("INSERT INTO {0}.{1} SELECT r.* FROM pg_temp.incoming i, "
                   "LATERAL jsonb_populate_recordset(NULL::{0}.{1}, ({2})->'{1}') r;\n").format(ns, name, src)
    script += ("DO $check$ BEGIN IF (SELECT " + src + " FROM pg_temp.incoming) IS DISTINCT FROM " +
               expression(ns) + " THEN RAISE EXCEPTION 'snapshot mismatch'; END IF; END; $check$;\n")
    sql(target, script + ('ROLLBACK;' if rehearse else 'COMMIT;'))
    if not rehearse:
        require(snapshot(target) == blob, '导入后完整内容核对失败，未切换。')


VAULT = 'docstore_vault.snapshots'


def archive(remote, blob, name, rehearse=False):
    require(remote.remote and re.fullmatch('[0-9a-f]{24}', name), '备份目标无效')
    counts(blob)
    compressed = gzip.compress(blob)
    statement = START + """
DO $owner$
BEGIN
    IF to_regnamespace('docstore_vault') IS NULL THEN
        CREATE SCHEMA docstore_vault;
        COMMENT ON SCHEMA docstore_vault IS 'zzdd-docstore-backup-v1';
    ELSIF obj_description(to_regnamespace('docstore_vault'), 'pg_namespace')
            IS DISTINCT FROM 'zzdd-docstore-backup-v1' THEN
        RAISE EXCEPTION 'unmanaged backup schema';
    END IF;
END;
$owner$;
REVOKE ALL ON SCHEMA docstore_vault FROM PUBLIC, anon, authenticated, service_role;
CREATE TABLE IF NOT EXISTS docstore_vault.snapshots (
    id text PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now(),
    checksum text NOT NULL, payload bytea NOT NULL
);
REVOKE ALL ON docstore_vault.snapshots FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE docstore_vault.snapshots ENABLE ROW LEVEL SECURITY;
""" + copy_buffer(compressed) + """
INSERT INTO docstore_vault.snapshots (id,checksum,payload)
SELECT '%s','%s',decode(body,'base64') FROM pg_temp.incoming;
DO $verify$
BEGIN
    IF (SELECT payload FROM docstore_vault.snapshots WHERE id='%s')
       IS DISTINCT FROM (SELECT decode(body,'base64') FROM pg_temp.incoming) THEN
        RAISE EXCEPTION 'backup verification failed';
    END IF;
END;
$verify$;
COMMIT;""" % (name, digest(blob), name)
    if rehearse:
        sql(remote, statement.replace('COMMIT;', 'ROLLBACK;'))
        return
    sql(remote, statement)
    require(read_archive(remote, name) == blob, 'Supabase 备份回读失败，已保留本地快照。')
    sql(remote, START + """DELETE FROM docstore_vault.snapshots
        WHERE created_at < now() - interval '7 days' AND id NOT IN
        (SELECT id FROM docstore_vault.snapshots ORDER BY created_at DESC LIMIT 28); COMMIT;""")


def read_archive(remote, name):
    require(remote.remote and re.fullmatch('[0-9a-f]{24}', name), '无效快照编号')
    raw = sql(remote, START + "SELECT checksum || ':' || encode(payload,'hex') FROM " +
              VAULT + " WHERE id='" + name + "'; COMMIT;")
    require(b':' in raw, '找不到备份记录')
    checksum, packed = raw.split(b':', 1)
    with gzip.GzipFile(fileobj=io.BytesIO(bytes.fromhex(packed.decode()))) as f:
        blob = f.read(MAX_SIZE + 1)
    require(checksum.decode() == digest(blob), '备份校验失败')
    counts(blob)
    return blob
