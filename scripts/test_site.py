"""Exercise packaging with no MirrorApp checkout or previously built ZIP."""
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


class StaticSiteTests(unittest.TestCase):
    def test_standalone_packages(self):
        with TemporaryDirectory() as temp:
            site = shutil.copytree(ROOT, Path(temp) / 'SudokuSSS', ignore=shutil.ignore_patterns(
                '.git', 'dist', '.next', 'node_modules', '__pycache__', '.DS_Store'))
            (site / 'pane/.DS_Store').touch()
            command = [sys.executable, 'scripts/site.py']
            expected = {'README.md', 'nginx/docstore.conf', 'nginx/pane.conf'}
            expected.update('sudokusss/' + name for name in (
                'index.html', 'sudokusss.html', 'CNAME', 'app-ads.txt'))
            expected.update('sudokusss/' + p.relative_to(site).as_posix()
                            for slug in ('pane', 'daysprout', 'foldnest')
                            for p in (site / slug).rglob('*') if p.is_file()
                            and not p.name.startswith('.'))
            for mode, flags in [('deploy', []), ('pages', ['--with-pages']), ('full', ['--full'])]:
                if flags:
                    expected.update('sudokusss/' + name for name in (
                        'privacy.html', 'terms.html', 'support.html'))
                if mode == 'full':
                    expected.add('sudokusss/icon.png')
                subprocess.run(command + flags, cwd=site, check=True, capture_output=True)
                with ZipFile(site / f'dist/zzdd-site-{mode}.zip') as archive:
                    self.assertCountEqual(archive.namelist(), expected if mode == 'full' else expected | {'__main__.py'})
                    self.assertIsNone(archive.testzip())
                    rules = archive.read('nginx/pane.conf').decode()
                    for slug in ('daysprout', 'foldnest'):
                        pages = list((site / slug).rglob('index.html'))
                        self.assertEqual(len(pages), 56)
                        for page in pages:
                            route = '/' + page.parent.relative_to(site).as_posix()
                            self.assertIn(f'location = {route} {{ try_files {route}/index.html =404; }}', rules)
                            html = page.read_text()
                            self.assertEqual(html.count('hreflang='), 14)
                            for link in re.findall('(?:href|src)="(/[^"]+)"', html):
                                path, _, query = link.partition('?')
                                dest = site / path[1:]
                                if dest.suffix in ('.js', '.css'):
                                    data = archive.read('sudokusss' + path)
                                    self.assertEqual(query, 'v=' + hashlib.sha256(data).hexdigest()[:12])
                                self.assertTrue((dest / 'index.html').exists() or dest.is_file(), link)
            sync = subprocess.run(command + ['--sync-pane'], cwd=site, capture_output=True, text=True)
            self.assertNotEqual(sync.returncode, 0)
            self.assertIn('MirrorApp', sync.stderr)

    def test_pane_routes(self):
        rules = (ROOT / 'nginx/pane.conf').read_text(encoding='utf-8')
        pages = list((ROOT / 'pane').rglob('index.html'))
        self.assertTrue(pages)
        routes = re.findall(r'location = (\S+) \{ try_files (\S+) =404; \}', rules)
        self.assertCountEqual(routes, [
            ('/' + p.parent.relative_to(ROOT).as_posix(), '/' + p.relative_to(ROOT).as_posix())
            for p in pages])


if __name__ == '__main__':
    unittest.main()
