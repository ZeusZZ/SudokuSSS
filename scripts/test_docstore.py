"""Synthetic rows and isolated temp trees only. No production database or PM2 required."""
import contextlib
import gzip
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import deploy
from docstore import database as db, package

sys.modules['database'] = db
sys.modules['site_helpers'] = deploy
from docstore import server as app

REMOTE = 'postgresql://postgres.demo:dummy%40pass@aws-0-region.pooler.supabase.com:6543/postgres?pgbouncer=true&connection_limit=3'
LOCAL = 'postgresql://docstore_app:dummy@127.0.0.1:5432/docstore?connection_limit=5'
ENV = ('# old rsync version\nJWT_SECRET=dummy\nDATABASE_URL="' + REMOTE + '"\n').encode()
DDL = (package.HERE / 'schema.sql').read_text()


def sample():
    rows = {name: [dict.fromkeys(cols.split())] for name, cols in db.COLUMNS.items()}
    rows['users'][0].update(id='u', username='示例', password='dummy')
    rows['templates'][0].update(id='t', userId='u', fields=[{'title': 'example'}])
    rows['contents'][0].update(id='c', userId='u', templateId='t', slug='a', data={'a': "hello ' \\."})
    return json.dumps(rows, ensure_ascii=False).encode()


class DocStoreTests(unittest.TestCase):
    def setUp(self):
        ctx = contextlib.ExitStack()
        self.addCleanup(ctx.close)
        self.enter = ctx.enter_context
        self.root = Path(self.enter(TemporaryDirectory())).resolve()
        self.enter(patch.multiple(app, APP=self.root / 'live', ENV=self.root / 'live/.env.local',
                                  STATE=self.root / 'state', CONFIG=self.root / 'state/local.json',
                                  RELEASES=self.root / 'releases'))
        self.enter(contextlib.redirect_stdout(io.StringIO()))
        self.enter(contextlib.redirect_stderr(io.StringIO()))
        app.APP.mkdir()
        app.STATE.mkdir()
        app.ENV.write_bytes(ENV)
        self.remote = db.Connection(REMOTE, True)
        self.local = db.Connection(LOCAL, False)
        self.blob = sample()

    def test_existing_config_and_new_config_compatible(self):
        self.assertEqual(app.read_config()[2].url, REMOTE)
        self.assertEqual(self.remote.pg['PGPORT'], '5432')
        self.assertEqual(self.remote.pg['PGPASSWORD'], 'dummy@pass')
        self.assertEqual(self.remote.project, 'demo')
        db.atomic(app.ENV, app.new_env(ENV, self.local.fresh(), self.remote))
        raw, values, active, remote = app.read_config()
        self.assertEqual(values['DB_PRIMARY'], 'local')
        self.assertEqual(active.url, values['DATABASE_URL_LOCAL'])
        self.assertEqual(remote.url, REMOTE)
        self.assertEqual(app.ENV.stat().st_mode & 0o777, 0o600)
        db.atomic(app.ENV, app.new_env(raw, self.remote.fresh(), self.remote))
        values = app.read_config()[1]
        self.assertNotIn('DATABASE_URL_LOCAL', values)
        self.assertEqual(values['DATABASE_URL_REMOTE'], values['DATABASE_URL'])
        self.assertEqual(values['JWT_SECRET'], 'dummy')

    def test_old_database_url_is_shadowed_through_switches(self):
        old = b'# legacy\nDATABASE_URL="postgresql://old:ignored@previous.invalid/db"\n'
        for name in ('.env', '.env.production'):
            (app.APP / name).write_bytes(old)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(app.read_config()[2].url, REMOTE)
            app.ENV.write_bytes(app.new_env(ENV, self.local.fresh(), self.remote))
            raw, _, active, remote = app.read_config()
            self.assertFalse(active.remote)
            self.assertEqual(remote.url, REMOTE)
            app.ENV.write_bytes(app.new_env(raw, remote, remote))
            self.assertEqual(app.read_config()[2].url, REMOTE)
        self.assertEqual(app.legacy_files(), {'.env': old, '.env.production': old})
        self.assertNotIn('previous.invalid', output.getvalue())
        self.assertNotIn(REMOTE, output.getvalue())

    def test_database_overrides_still_block(self):
        for name, key in [('.env.production.local', 'DATABASE_URL'), ('.env', 'DB_PRIMARY'),
                          ('.env.production', 'DATABASE_URL_REMOTE'), ('.env', 'DATABASE_URL_LOCAL')]:
            other = app.APP / name
            other.write_text('export ' + key + '=ignored\n')
            with self.assertRaisesRegex(RuntimeError, key):
                app.read_config()
            other.unlink()
        (app.APP / '.env').write_text('DATABASE_URL=old\nENABLE_SIGNUP=false\n')
        self.assertEqual(app.read_config()[2].url, REMOTE)
        with self.assertRaisesRegex(RuntimeError, '额外设置'):
            app.legacy_files()
        app.ENV.write_bytes(b'JWT_SECRET=dummy\n')
        with self.assertRaisesRegex(RuntimeError, '明确指定 DATABASE_URL'):
            app.read_config()

    def test_pm2_priority(self):
        for variables in ({'DATABASE_URL': 'inherited'}, {'NODE_ENV': 'test'}):
            item = dict(pm_cwd=str(app.APP), status='online', env=variables)
            rows = json.dumps([dict(name='docstore', pm2_env=item)]).encode()
            with patch.object(app, 'pm2', return_value=subprocess.CompletedProcess([], 0, stdout=rows)):
                with self.assertRaisesRegex(RuntimeError, 'PM2'):
                    app.process()

    def test_reject_wrong_target(self):
        for url, remote in [(LOCAL, True), (REMOTE, False), (LOCAL.replace('docstore?', 'family_schedule?'), False),
                            (REMOTE + '&schema=auth', True), (REMOTE + '&host=localhost', True),
                            (REMOTE.replace('.com:', '.com.invalid:'), True)]:
            with self.assertRaises(RuntimeError):
                db.Connection(url, remote)
        with self.assertRaises(RuntimeError):
            app.settings(ENV + b'DATABASE_URL=x\n')
        with patch.object(db, 'sql', side_effect=[b'17', b't', b'docstore_app']), self.assertRaises(RuntimeError):
            db.inspect_cluster({})

    def test_fail_closed(self):
        with patch.object(db, 'sql', return_value=b''), self.assertRaises(RuntimeError):
            db.snapshot(self.remote)
        with self.assertRaises(RuntimeError):
            db.import_snapshot(self.remote, self.blob, DDL)
        for table in db.TABLES:
            data = json.loads(self.blob)
            del data[table][0]['id']
            with self.assertRaises(RuntimeError):
                db.counts(json.dumps(data).encode())
        data = json.loads(self.blob)
        data['contents'][0]['templateId'] = 'missing'
        with self.assertRaises(RuntimeError):
            db.counts(json.dumps(data).encode())

    def test_dry_import_sql(self):
        with patch.object(db, 'sql') as query:
            db.import_snapshot(self.local.fresh(), self.blob, DDL, rehearse=True)
            script = query.call_args.args[1]
            self.assertIn('IS DISTINCT FROM', script)
            self.assertIn('COPY pg_temp.incoming FROM STDIN', script)
            self.assertTrue(script.endswith('ROLLBACK;'))
            self.assertNotIn('TRUNCATE', script)
            self.assertNotIn('dummy', script)
            self.assertNotIn('DROP TABLE', script)
            self.assertIn('docstore_', script)
            self.assertEqual(script.count('jsonb_populate_recordset'), 3)

    def test_archive_and_readback(self):
        name = 'c' * 24
        payload = db.digest(self.blob).encode() + b':' + gzip.compress(self.blob).hex().encode()
        with patch.object(db, 'sql', side_effect=[b'', payload, b'']) as query:
            db.archive(self.remote, self.blob, name)
            script = query.call_args_list[0].args[1]
            self.assertIn('docstore_vault.snapshots', script)
            self.assertIn('ENABLE ROW LEVEL SECURITY', script)
            self.assertNotIn('public.users', script)
            self.assertEqual(query.call_count, 3)
        with patch.object(db, 'sql', side_effect=[b'', b'bad:' + payload.split(b':')[1]]) as query:
            with self.assertRaises(RuntimeError):
                db.archive(self.remote, self.blob, name)
            self.assertEqual(query.call_count, 2)
        with patch.object(db, 'sql') as query:
            db.archive(self.remote, self.blob, name, rehearse=True)
            self.assertTrue(query.call_args.args[1].strip().endswith('ROLLBACK;'))

    def test_backup_primary_guard_and_local_fallback(self):
        with self.assertRaises(RuntimeError):
            app.backup(self.remote, self.remote)
        with patch.object(app, 'local_state'), patch.object(db, 'snapshot', return_value=self.blob), \
                patch.object(db, 'archive', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            app.backup(self.local, self.remote)
        stored, = app.STATE.glob('*.gz')
        self.assertEqual(gzip.decompress(stored.read_bytes()), self.blob)

    def mock_switch(self):
        self.enter(patch.object(app, 'local_state'))
        self.enter(patch.object(app, 'process', return_value={'status': 'online'}))
        self.enter(patch.object(app, 'check_http'))
        self.enter(patch.object(app.os, 'chown'))
        self.enter(patch.object(db, 'provision', return_value=self.local))
        self.events = []
        def record(name, value=None):
            def fn(*args, **kwargs):
                self.events.append(name)
                return value
            return fn
        self.start = self.enter(patch.object(app, 'start', side_effect=record('start')))
        self.enter(patch.object(app, 'stop', side_effect=record('stop')))
        self.imp = self.enter(patch.object(db, 'import_snapshot', side_effect=record('import')))
        self.enter(patch.object(db, 'archive', side_effect=record('archive')))
        self.snap = self.enter(patch.object(db, 'snapshot', side_effect=record('read', self.blob)))

    def migrate(self):
        app.switch(ENV, self.remote, self.remote, DDL, 'migrate_local')

    def test_switch_and_reverse(self):
        self.mock_switch()
        self.migrate()
        self.assertEqual(self.events, ['read', 'stop', 'read', 'import', 'archive', 'read', 'start'])
        raw, _, local, remote = app.read_config()
        self.assertFalse(local.remote)
        app.switch(raw, local, remote, DDL, 'switch_remote')
        active = app.read_config()[2]
        self.assertTrue(active.remote)
        self.assertNotEqual(active.schema, 'public')

    def test_import_failure_restarts_old_process(self):
        self.mock_switch()
        self.imp.side_effect = RuntimeError('import')
        with self.assertRaisesRegex(RuntimeError, 'import'):
            self.migrate()
        self.assertEqual(app.ENV.read_bytes(), ENV)
        self.start.assert_called_once()

    def test_failed_health_reverts_config(self):
        self.mock_switch()
        self.start.side_effect = [RuntimeError('api'), None]
        with self.assertRaisesRegex(RuntimeError, 'api'):
            self.migrate()
        self.assertEqual(app.ENV.read_bytes(), ENV)
        self.assertEqual(self.start.call_count, 2)

    def test_no_rollback_over_new_writes(self):
        self.mock_switch()
        self.start.side_effect = RuntimeError('api')
        self.snap.side_effect = [self.blob] * 3 + [b'changed']
        with self.assertRaisesRegex(RuntimeError, '已有写入'):
            self.migrate()
        self.assertFalse(app.read_config()[2].remote)
        self.assertEqual(self.start.call_count, 1)

    def test_code_rollback_preserves_current_env(self):
        self.mock_switch()
        app.RELEASES.mkdir()
        target = app.RELEASES / 'version'
        target.mkdir()
        (target / 'version').touch()
        previous = app.replace_tree(target, ENV)
        self.assertTrue((app.APP / 'version').exists())
        changed = app.new_env(ENV, self.local.fresh(), self.remote)
        app.ENV.write_bytes(changed)
        app.replace_tree(previous, changed)
        self.assertEqual(app.ENV.read_bytes(), changed)
        self.assertFalse((app.APP / 'version').exists())

    def test_restore_requires_confirmation_and_new_destination(self):
        self.mock_switch()
        name = 'b' * 24
        restored = self.blob.replace(b'example', b'historical')
        with patch.object(db, 'read_archive', return_value=restored), patch('builtins.input', return_value='no'):
            with self.assertRaisesRegex(RuntimeError, '已取消'):
                app.switch(ENV, self.remote, self.remote, DDL, 'restore_local', name)
        self.assertNotIn('stop', self.events)
        with patch.object(db, 'read_archive', return_value=restored), patch('builtins.input', return_value=name):
            app.switch(ENV, self.remote, self.remote, DDL, 'restore_local', name)
        self.assertEqual(self.imp.call_args.args[1], restored)
        self.assertNotEqual(self.imp.call_args.args[0].schema, 'public')

    def test_no_switch_on_source_drift(self):
        self.mock_switch()
        self.snap.side_effect = [self.blob, self.blob, b'changed']
        with self.assertRaisesRegex(RuntimeError, '源数据变化'):
            self.migrate()
        self.assertEqual(app.ENV.read_bytes(), ENV)
        self.start.assert_called_once()

    def test_timer_installs_exact_tool_and_refuses_foreign_units(self):
        timer = self.root / 'backup.timer'
        service = self.root / 'backup.service'
        tool = self.root / 'backup.zip'
        src = self.root / 'package.zip'
        package.pack(src)
        with patch.multiple(app, UNIT=service, TIMER=timer, TOOL=tool), \
                patch.object(sys, 'argv', [str(src)]), patch.object(app, 'run') as runner:
            app.schedule(True)
            self.assertEqual(tool.read_bytes(), src.read_bytes())
            self.assertIn('00,06,12,18', timer.read_text())
            self.assertIn('--scheduled', service.read_text())
            runner.assert_any_call('systemctl', 'enable', '--now', timer.name)
            app.schedule(False)
            runner.assert_called_with('systemctl', 'disable', '--now', timer.name)
            service.write_text('custom')
            with self.assertRaisesRegex(RuntimeError, '拒绝覆盖'):
                app.schedule(True)

    def test_tools_only_no_app_or_credentials(self):
        archive = self.root / 'manage.zip'
        package.pack(archive)
        with ZipFile(archive) as z:
            self.assertEqual(set(z.namelist()), {'__main__.py','database.py','schema.sql','site_helpers.py'})
        subprocess.run([sys.executable, '-I', str(archive), '--help'], check=True, capture_output=True)
