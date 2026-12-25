"""Exercise the real release switch and configuration writes without Linux or a live database."""
import contextlib
import io
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, call
from zipfile import ZipFile

import deploy

sys.modules['site_helpers'] = deploy
from family import server as app, package


class FamilyTests(unittest.TestCase):
    def setUp(self):
        cx = contextlib.ExitStack()
        self.addCleanup(cx.close)
        root = Path(cx.enter_context(TemporaryDirectory())).resolve()
        self.conf = root / 'docstore.conf'
        self.original = (package.SITE / 'nginx/docstore.conf').read_text()
        self.conf.write_text(self.original)
        self.snippet = (package.SITE / 'nginx/family-schedule.conf').read_bytes()
        cx.enter_context(patch.multiple(app, ROOT=root / 'app', CURRENT=root / 'app/current',
                                       SNIP=root / 'family.conf', STATE=root / 'state',
                                       ENV=root / 'env/app.env', UNIT=root / 'family.service'))
        cx.enter_context(contextlib.redirect_stdout(io.StringIO()))
        cx.enter_context(contextlib.redirect_stderr(io.StringIO()))
        self.nginx = cx.enter_context(patch.object(app, 'nginx'))
        self.system = cx.enter_context(patch.object(app, 'system'))
        self.http = cx.enter_context(patch.object(app, 'request', side_effect=self.response))
        cx.enter_context(patch.object(app.subprocess, 'run', return_value=subprocess.CompletedProcess(
            [], 0, stdout=b'200')))
        cx.enter_context(patch.object(app.time, 'sleep'))
        self.before = app.baseline()

    def response(self, route):
        destination = 'https://zzdd.site/family-schedule/login'
        if route in (app.BASE, app.BASE + '/parent'):
            return 307, b'', destination
        if route == app.BASE + '/login':
            return 200, b'<script src="/family-schedule/_next/static/main.js">', ''
        if route == app.BASE + '/api/public/flags':
            return 200, b'{"registrationEnabled":false}', ''
        if route == '/docstore':
            return 307, b'', 'https://zzdd.site/docstore/login'
        return 200, b'', ''

    def release(self, name):
        app.STATE.mkdir(exist_ok=True)
        release = app.ROOT / 'releases' / name
        release.mkdir(parents=True)
        original = self.conf.read_text()
        target = app.configured(original, self.original)
        app.activate(release, self.conf, original.encode(), target.encode(), self.snippet, self.before)
        return release

    def test_preserve_other_sites_and_repeat(self):
        for text in (self.original, self.original.replace('# return 404;', 'return 404;')):
            target = app.configured(text, self.original)
            self.assertEqual(app.configured(target, self.original), target)
            self.assertEqual(deploy.site_config(target, self.original), target)
            self.assertEqual(target.replace('\n    ' + app.FAMILY_INCLUDE, ''), text)
        with self.assertRaises(RuntimeError):
            app.configured(self.original.replace('localhost:3000', 'localhost:9999'), self.original)
        with self.assertRaises(RuntimeError):
            app.configured(target + '\n' + app.FAMILY_INCLUDE, self.original)
        self.assertIn(b'proxy_pass http://127.0.0.1:3001;', self.snippet)
        self.assertIn(b'location ^~ /family-schedule/', self.snippet)
        self.assertNotIn(b'docstore', self.snippet)

    def test_publish_and_rollback(self):
        first = self.release('one')
        self.assertEqual(self.nginx.call_args_list, [call('-t'), call('-s reload')])
        self.nginx.reset_mock()
        second = self.release('two')
        self.assertEqual(app.CURRENT.resolve(), second)
        self.assertEqual((app.STATE / 'latest').read_text(), 'two')
        app.restore(app.STATE / 'two', self.before)
        self.assertEqual(app.CURRENT.resolve(), first)
        self.nginx.assert_not_called()
        self.assertEqual(app.SNIP.read_bytes(), self.snippet)

    def test_first_rollback_and_drift(self):
        self.release('one')
        text = self.conf.read_text()
        self.conf.write_text(text + '# manual edits')
        with self.assertRaisesRegex(RuntimeError, '另有修改'):
            app.restore(app.STATE / 'one', self.before)
        self.assertTrue(app.CURRENT.is_symlink())
        self.conf.write_text(text)
        app.restore(app.STATE / 'one', self.before)
        self.assertFalse(app.CURRENT.is_symlink())
        self.assertFalse(app.SNIP.exists())
        self.assertEqual(self.conf.read_text(), self.original)

    def test_automatic_rollback(self):
        self.nginx.side_effect = [RuntimeError('bad nginx'), None, None]
        with self.assertRaisesRegex(RuntimeError, 'bad nginx'):
            self.release('broken')
        self.assertFalse(app.CURRENT.is_symlink())
        self.assertEqual(self.conf.read_text(), self.original)
        self.assertFalse(app.SNIP.exists())
        self.nginx.side_effect = None
        first = self.release('good')
        with patch.object(app, 'check_web', side_effect=[RuntimeError('bad login')] * 5 + [None]):
            with self.assertRaisesRegex(RuntimeError, 'bad login'):
                self.release('broken2')
        self.assertEqual(app.CURRENT.resolve(), first)
        self.assertEqual((app.STATE / 'latest').read_text(), 'good')

    def test_managed_service_upgrade(self):
        new = app.unit('/usr/bin/node')
        self.assertIn(b'postgresql-17.service', new)
        app.UNIT.write_bytes(new.replace(b' postgresql-17.service', b''))
        app.check_service(new)
        app.UNIT.write_bytes(new)
        app.check_service(new)
        app.UNIT.write_bytes(new + b'custom')
        with self.assertRaises(RuntimeError):
            app.check_service(new)

    def test_guard_postgres(self):
        with patch.object(app, 'sql', side_effect=['123', '', 't', 'fsapp']):
            with self.assertRaisesRegex(RuntimeError, '拒绝接管'):
                app.inspect_db(False)
        app.STATE.mkdir()
        (app.STATE / 'cluster').write_text('123')
        (app.STATE / 'initialized').touch()
        for replies in (['999'], ['123', '', '', ''], ['123', '', 't', 'someone_else']):
            with patch.object(app, 'sql', side_effect=replies), self.assertRaises(RuntimeError):
                app.inspect_db(True)
        with patch.object(app, 'sql', return_value='fsapp') as sql:
            app.ensure_db('t', 'fsapp')
            sql.assert_called_once_with('SELECT current_user', 'fsapp', 'family_schedule')

    def test_schema_only_on_fresh_database(self):
        app.STATE.mkdir()
        archive = app.STATE / 'release.zip'
        with ZipFile(archive, 'w') as bundle:
            bundle.writestr('source/.next/routes-manifest.json', '{"basePath":"/family-schedule"}')
        with ZipFile(archive) as bundle, patch.object(app, 'command'), \
                patch.object(app, 'sql', return_value='0'), patch.object(app, 'as_user') as run:
            app.build(bundle, app.STATE / 'first')
            self.assertEqual(run.call_args.args[1][1:], ('db', 'push', '--skip-generate'))
            self.assertTrue((app.STATE / 'initialized').exists())
            run.reset_mock()
            run.side_effect = [None, None, subprocess.CalledProcessError(2, 'prisma')]
            with self.assertRaisesRegex(RuntimeError, '结构变化'):
                app.build(bundle, app.STATE / 'second')
            self.assertEqual(run.call_args.args[1][1:3], ('migrate', 'diff'))
            self.assertNotIn('push', str(run.call_args_list))

    def test_setup_checks_for_data_or_conflicts(self):
        root = self.conf.parent / 'pgsql'
        data = root / '17/data'
        data.mkdir(parents=True)
        (data / 'PG_VERSION').write_text('17')
        with self.assertRaisesRegex(RuntimeError, '已有数据库'):
            app.check_empty_host(root)
        (data / 'PG_VERSION').unlink()
        with patch.object(app.Path, 'exists', return_value=False), patch.object(app, 'command') as run:
            run.return_value.stdout = b'LISTEN'
            with self.assertRaisesRegex(RuntimeError, '5432'):
                app.check_empty_host(root)
            run.side_effect = [subprocess.CompletedProcess([], 0, stdout=output)
                               for output in (b'', b'postgresql-16.service disabled')]
            with self.assertRaisesRegex(RuntimeError, '其他 PostgreSQL'):
                app.check_empty_host(root)

    def test_setup_only_installs_database(self):
        pg = self.conf.parent
        for name in ('initdb', 'psql'):
            (pg / name).touch()
        with patch.object(app, 'PG17', pg), patch.object(app.sys.stdin, 'isatty', return_value=True), \
                patch.object(app.os, 'uname') as uname, patch.object(app.Path, 'read_text',
                    return_value='ID="alinux"\nVERSION_ID="3"'), \
                patch.object(app, 'check_empty_host', return_value=pg) as check, \
                patch.object(app, 'pg_signing_key'), patch.object(app, 'command') as install, \
                patch.object(app, 'as_user') as init, \
                patch.object(app, 'sql', side_effect=[str(pg), '17.12', 'localhost']):
            uname.return_value.machine = 'x86_64'
            app.setup_postgres()
        self.assertEqual(check.call_count, 2)
        args = install.call_args.args
        self.assertEqual(args[-3:], ('install', 'postgresql17', 'postgresql17-server'))
        self.assertNotIn('-y', args)
        self.assertIn('--setopt=zzdd-pgdg-17.gpgcheck=1', args)
        self.assertIn('--auth-local=peer', init.call_args.args[1])
        self.system.assert_called_once_with('enable', '--now', 'postgresql-17.service')
        self.nginx.assert_not_called()
        self.assertFalse(app.ROOT.exists())

    def test_repo_fallback_only_before_install(self):
        with patch.object(app, 'pg_signing_key'), patch.object(app, 'command') as run:
            run.side_effect = [subprocess.TimeoutExpired('dnf', 75), None, None]
            app.install_postgres()
            calls = [c.args for c in run.call_args_list]
            self.assertEqual([c[-1] for c in calls], ['makecache', 'makecache', 'postgresql17-server'])
            self.assertIn(app.PG_MIRRORS[0], str(calls[0]))
            self.assertIn(app.PG_MIRRORS[1], str(calls[1]))
            self.assertIn(app.PG_MIRRORS[1], str(calls[2]))
            self.assertNotIn('download.postgresql.org', str(calls))
            self.assertIn('--setopt=zzdd-pgdg-common.gpgcheck=1', calls[2])
            self.assertIn('--setopt=zzdd-pgdg-17.gpgkey=file://', str(calls[2]))
            self.assertEqual(run.call_args_list[0].kwargs['timeout'], 75)
            run.reset_mock()
            run.side_effect = [None, subprocess.CalledProcessError(1, 'dnf')]
            with self.assertRaisesRegex(RuntimeError, '未执行 initdb'):
                app.install_postgres()
            self.assertEqual(run.call_count, 2)

    def test_no_install_when_metadata_unavailable(self):
        with patch.object(app, 'pg_signing_key'), patch.object(app, 'command') as run:
            run.side_effect = subprocess.CalledProcessError(1, 'dnf')
            with self.assertRaisesRegex(RuntimeError, '未执行安装'):
                app.install_postgres()
            self.assertEqual(run.call_count, len(app.PG_MIRRORS))
            self.assertTrue(all(c.args[-1] == 'makecache' for c in run.call_args_list))

    def test_mirror_key_mismatch_stops_before_dnf(self):
        with patch.object(app.shutil, 'which', return_value='/usr/bin/gpg'), \
                patch.object(app, 'command') as run:
            run.side_effect = [
                subprocess.CompletedProcess([], 0, stdout=b'-----BEGIN PGP PUBLIC KEY BLOCK-----'),
                subprocess.CompletedProcess([], 0, stdout=b'pub::::::::::\nfpr:::::::::BADKEY:')]
            with self.assertRaisesRegex(RuntimeError, '指纹不符'):
                app.install_postgres()
            self.assertEqual([c.args[0] for c in run.call_args_list], ['curl', '/usr/bin/gpg'])

    def test_missing_client_reports_without_install_or_restart(self):
        def lookup(name, path):
            return None if name == 'psql' else '/usr/bin/' + name

        with patch.object(app.shutil, 'which', side_effect=lookup), \
                patch.object(app.subprocess, 'run') as run:
            run.return_value = subprocess.CompletedProcess([], 0, stdout=b'')
            with self.assertRaisesRegex(RuntimeError, 'psql'):
                app.prerequisites(True)
            commands = [c.args[0] for c in run.call_args_list]
            self.assertIn(['rpm', '-qa', 'postgresql*'], commands)
            self.assertIn(['dnf', '-q', 'module', 'list', 'postgresql'], commands)
            for args in commands:
                self.assertFalse({'install', 'enable', 'initdb', 'restart', 'start'} & set(args))
        self.system.assert_not_called()
        self.nginx.assert_not_called()
        self.assertFalse(app.STATE.exists())

    def test_dry_run(self):
        archive = app.STATE.parent / 'tools.zip'
        package.pack(None, archive, True)
        with ZipFile(archive, 'a') as bundle:
            bundle.writestr('revision', '1' * 40)
            bundle.writestr('source/prisma/schema.prisma', '')
        with ZipFile(archive) as bundle, patch.object(app, 'prerequisites', return_value=b'unit'), \
                patch.object(app, 'active_config', return_value=self.conf), \
                patch.object(app, 'preflight', return_value=(None, ('123', '', ''))):
            app.publish(bundle, True)
        self.system.assert_not_called()
        self.nginx.assert_not_called()
        self.assertFalse(app.STATE.exists())
        self.assertFalse(app.ROOT.exists())
        self.assertEqual(self.conf.read_text(), self.original)


if __name__ == '__main__':
    unittest.main()
