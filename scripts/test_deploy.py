"""Use real ZIPs and temporary website files. Stub only the Nginx and HTTPS boundary."""
import contextlib
import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, call
from zipfile import ZipFile

import subprocess
import sys

import deploy

ROOT = Path(__file__).resolve().parents[1]


class DeployTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, str(ROOT / 'scripts/site.py')], check=True)

    def setUp(self):
        cx = contextlib.ExitStack()
        self.addCleanup(cx.close)
        self.root = Path(cx.enter_context(TemporaryDirectory())).resolve()
        self.web = self.root / 'www'
        self.web.mkdir()
        for name in deploy.EXISTING + ('CNAME', 'app-ads.txt', 'index.html', 'sudokusss.html'):
            (self.web / name).write_text('original ' + name)
        (self.web / '.next').mkdir()
        (self.web / '.next/file').write_text('keep')
        self.conf = self.root / 'docstore.conf'
        self.snip = self.root / 'snippets/pane.conf'
        self.target = (ROOT / 'nginx/docstore.conf').read_text()
        prefix = self.target.split('    # Pane 官网')[0].replace('    root /var/www/sudokusss;', '')
        self.old = prefix.replace('zzdd.site www.zzdd.site', 'your-domain.com', 1) + deploy.LEGACY
        self.conf.write_text(self.old)
        self.bundle = cx.enter_context(ZipFile(ROOT / 'dist/zzdd-site-deploy.zip'))
        cx.enter_context(patch.multiple(deploy, WEB=self.web, SNIP=self.snip, BACKUPS=self.root / 'backup'))
        cx.enter_context(patch.object(deploy.time, 'sleep'))
        self.nginx = cx.enter_context(patch.object(deploy, 'nginx', return_value=self.dump()))
        self.http = cx.enter_context(patch.object(deploy, 'request', side_effect=self.response))
        cx.enter_context(contextlib.redirect_stdout(io.StringIO()))
        cx.enter_context(contextlib.redirect_stderr(io.StringIO()))

    def dump(self):
        return '# configuration file {}:\n'.format(self.conf)

    def response(self, route):
        if route == '/docstore':
            return 302, b'', ''
        if route == '/pane/missing':
            return 404, b'', ''
        dest = {'/sudokusss.html': '/sudokusss', '/pane/': '/pane',
                '/pane/terms/index.html?from=app': '/pane/terms?from=app'}.get(route)
        if dest:
            return 301, b'', 'https://zzdd.site' + dest
        path = self.web / route.partition('?')[0].lstrip('/')
        if path.is_dir():
            path = path / 'index.html'
        elif not path.exists():
            path = self.web / (path.name + '.html')
        return (200, path.read_bytes(), '') if path.is_file() else (404, b'', '')

    def assert_original(self):
        self.assertEqual(self.old, self.conf.read_text())
        self.assertFalse(self.snip.exists())
        self.assertFalse((self.web / 'pane').exists())
        self.assertEqual((self.web / 'index.html').read_text(), 'original index.html')
        self.assertEqual((self.web / '.next/file').read_text(), 'keep')

    def test_preflight(self):
        deploy.deploy(self.bundle, True)
        self.assert_original()
        self.assertFalse((self.root / 'backup').exists())
        self.nginx.assert_called_once_with('-T')

    def test_initial_repeat_and_static_update(self):
        deploy.deploy(self.bundle)
        self.assertEqual(self.nginx.call_args_list, [call('-T'), call('-t'), call('-s reload')])
        self.assertEqual(self.conf.read_text(), self.target)
        self.assertEqual((self.web / 'terms.html').read_text(), 'original terms.html')
        self.assertEqual((self.web / '.next/file').read_text(), 'keep')
        self.http.assert_any_call('/pane/zh/terms')
        for slug in ('foldnest', 'daysprout'):
            for name in ('site.css', 'demo.js'):
                path = f'/{slug}/assets/{name}'
                version = hashlib.sha256(self.bundle.read('sudokusss' + path)).hexdigest()[:12]
                self.http.assert_any_call(path + '?v=' + version)
        self.nginx.reset_mock()
        deploy.deploy(self.bundle)
        self.assertEqual(len(list((self.root / 'backup').glob('*/manifest.json'))), 1)
        (self.web / 'pane/index.html').write_text('outdated')
        (self.web / 'pane/extra').write_text('keep')
        deploy.deploy(self.bundle)
        self.assertEqual(self.nginx.call_args_list, [call('-T'), call('-T')])
        self.assertEqual((self.web / 'pane/index.html').read_bytes(), (ROOT / 'pane/index.html').read_bytes())
        self.assertEqual((self.web / 'pane/extra').read_text(), 'keep')

    def test_refuse_unknown_or_multiple_configs(self):
        self.conf.write_text(self.old + '\nserver { listen 9000; }')
        with self.assertRaisesRegex(RuntimeError, '已知配置'):
            deploy.deploy(self.bundle)
        self.nginx.return_value = self.dump() * 2
        with self.assertRaisesRegex(RuntimeError, '唯一'):
            deploy.deploy(self.bundle)
        self.assertFalse((self.root / 'backup').exists())

    def test_failed_nginx_test(self):
        self.nginx.side_effect = [self.dump(), RuntimeError('bad config'), '']
        with self.assertRaisesRegex(RuntimeError, 'bad config'):
            deploy.deploy(self.bundle)
        self.assertNotIn(call('-s reload'), self.nginx.call_args_list)
        self.assert_original()

    def test_failed_health_check(self):
        self.http.side_effect = lambda route: (503, b'', '') if route == '/pane' else self.response(route)
        with self.assertRaisesRegex(RuntimeError, '503'):
            deploy.deploy(self.bundle)
        self.assertEqual(self.nginx.call_args_list.count(call('-s reload')), 2)
        self.assert_original()

    def test_optional_sudoku_pages_and_rollback(self):
        deploy.deploy(self.bundle)
        self.nginx.reset_mock()
        subprocess.run([sys.executable, str(ROOT / 'scripts/site.py'), '--with-pages'], check=True)
        with ZipFile(ROOT / 'dist/zzdd-site-pages.zip') as package:
            deploy.deploy(package)
        for page in ('privacy.html', 'terms.html', 'support.html'):
            self.assertEqual((self.web / page).read_bytes(), (ROOT / page).read_bytes())
        self.assertEqual((self.web / 'icon.png').read_text(), 'original icon.png')
        deploy.rollback()
        for page in ('privacy.html', 'terms.html', 'support.html'):
            self.assertEqual((self.web / page).read_text(), 'original ' + page)
        self.nginx.assert_called_once_with('-T')

    def test_manual_rollback(self):
        deploy.deploy(self.bundle)
        deploy.rollback(dry_run=True)
        self.assertEqual(self.conf.read_text(), self.target)
        deploy.rollback()
        self.assert_original()
        self.assertFalse((self.web / 'pane').exists())
        self.assertEqual(self.nginx.call_args_list.count(call('-s reload')), 2)
        with self.assertRaisesRegex(RuntimeError, '已回滚'):
            deploy.rollback()

    def test_rollback_preserves_changes(self):
        deploy.deploy(self.bundle)
        extra = self.web / 'pane/user.txt'
        extra.write_text('separate addition')
        (self.web / 'index.html').write_text('manual edit')
        with self.assertRaisesRegex(RuntimeError, '另有修改'):
            deploy.rollback()
        self.assertEqual(self.conf.read_text(), self.target)
        self.assertEqual((self.web / 'index.html').read_text(), 'manual edit')
        (self.web / 'index.html').write_bytes((ROOT / 'index.html').read_bytes())
        deploy.rollback()
        self.assertEqual(extra.read_text(), 'separate addition')
        self.assertFalse((self.web / 'pane/index.html').exists())

    def test_rollback_refuses_damaged_backup(self):
        deploy.deploy(self.bundle)
        name = (deploy.BACKUPS / 'latest').read_text()
        (deploy.BACKUPS / name / self.conf.relative_to('/')).write_text('bad')
        with self.assertRaisesRegex(RuntimeError, '备份校验失败'):
            deploy.rollback(name)
        self.assertEqual(self.conf.read_text(), self.target)

    def test_retired_routes_stay_retired(self):
        retired = self.target.replace('# return 404;', 'return 404;')
        self.conf.write_text(retired)
        changes, disabled = deploy.plan(self.bundle, self.conf)
        self.assertTrue(disabled)
        self.assertNotIn(self.conf, changes)


if __name__ == '__main__':
    unittest.main()
