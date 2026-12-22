"""Build zzdd.site ZIPs from this checkout. Only --sync-pane needs MirrorApp."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PANE = ROOT / 'pane'
SNIPPET = ROOT / 'nginx/pane.conf'
UPDATE = ('index.html', 'sudokusss.html', 'CNAME', 'app-ads.txt')
EXISTING = ('privacy.html', 'terms.html', 'support.html', 'icon.png')


def pane_files(folder):
    for path in sorted(folder.rglob('*')):
        relative = path.relative_to(folder)
        if any(part.startswith('.') for part in relative.parts):
            continue
        if path.is_symlink():
            raise ValueError(f'Unexpected symlink: {path}')
        if path.is_file():
            yield relative


def sync_pane():
    source = ROOT.parent / 'MirrorApp/website'
    if not (source / 'build.py').is_file():
        raise SystemExit('Place the MirrorApp checkout next to SudokuSSS to sync Pane.')
    config = json.loads((source / 'config.json').read_text(encoding='utf-8'))
    sys.path.insert(0, str(source))
    from build import build, nginx_config, path_prefix
    if path_prefix(config['basePath']) != 'pane':
        raise SystemExit('The zzdd.site homepage and packaging expect /pane/. Check basePath before syncing.')
    subprocess.run([sys.executable, str(source / 'test_site.py')], check=True)
    # Render into a clean directory. Never import old dist files or a file:// preview.
    with TemporaryDirectory(dir=ROOT / 'dist') as temp:
        fresh = build(config, Path(temp))
        rules = nginx_config(config)
        files = set(pane_files(fresh))
        if not {Path('index.html'), Path('assets/icon.png')} <= files:
            raise ValueError('Incomplete Pane website')
        stale = set(pane_files(PANE)) - files
        if stale:
            raise SystemExit('Review obsolete or extra files under pane/ before syncing: ' +
                             ', '.join(map(str, sorted(stale))))
        for relative in sorted(files):
            dest = PANE / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(fresh / relative, dest)
        SNIPPET.write_text(rules, encoding='utf-8')


def package(full=False):
    name = 'zzdd-site-full.zip' if full else 'zzdd-site-deploy.zip'
    output = ROOT / 'dist' / name
    with TemporaryDirectory(dir=output.parent) as temp:
        archive = Path(temp) / name
        with ZipFile(archive, 'w', ZIP_DEFLATED) as bundle:
            if not full:
                bundle.write(ROOT / 'scripts/deploy.py', '__main__.py')
            bundle.write(ROOT / 'docs/package.md', 'README.md')
            bundle.write(ROOT / 'nginx/docstore.conf', 'nginx/docstore.conf')
            bundle.write(SNIPPET, 'nginx/pane.conf')
            for file in UPDATE + (EXISTING if full else ()):
                bundle.write(ROOT / file, 'sudokusss/' + file)
            files = list(pane_files(PANE))
            if Path('index.html') not in files:
                raise ValueError('Missing pane/index.html. Run with --sync-pane first.')
            for relative in files:
                bundle.write(PANE / relative, 'sudokusss/pane/' + relative.as_posix())
        archive.replace(output)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sync-pane', action='store_true', help='test and rebuild Pane from ../MirrorApp first')
    parser.add_argument('--full', action='store_true', help='include existing SudokuSSS legal pages and icon')
    args = parser.parse_args()
    (ROOT / 'dist').mkdir(exist_ok=True)
    if args.sync_pane:
        sync_pane()
    print(package(args.full))
