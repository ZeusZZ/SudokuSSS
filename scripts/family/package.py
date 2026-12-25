"""Package one committed FamilySchedule revision, never its local data or build output."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from repositories import checkout
FILES = {'package.json', 'package-lock.json', 'next-env.d.ts', 'next.config.js',
         'postcss.config.js', 'tailwind.config.ts', 'tsconfig.json', '.eslintrc.json',
         'prisma/schema.prisma', 'middleware.ts'}


def pack(source, output, tools_only=False):
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, 'w', ZIP_DEFLATED) as bundle:
        bundle.write(HERE / 'server.py', '__main__.py')
        bundle.write(HERE.parent / 'deploy.py', 'site_helpers.py')
        bundle.write(SITE / 'nginx/docstore.conf', 'docstore.conf')
        bundle.write(SITE / 'nginx/family-schedule.conf', 'family-schedule.conf')
        if tools_only:
            return

        def git(*args):
            return subprocess.check_output(['git', '-C', str(source), *args])

        rev = git('rev-parse', 'HEAD').decode().strip()
        files = set(git('ls-tree', '-r', '--name-only', '-z', rev).decode().split('\0'))
        wanted = FILES | {f for f in files if re.fullmatch(
            r'(app|components|lib)/[\w/\[\]().-]+\.(tsx?|css|svg|png|ico|webp|woff2?)', f)}
        if not wanted <= files or 'app/login/page.tsx' not in wanted:
            raise SystemExit('FamilySchedule 源码不完整，请确认仓库和提交。')
        if git('status', '--porcelain', '--', 'app', 'components', 'lib', 'prisma', *sorted(FILES)):
            raise SystemExit('FamilySchedule 存在未提交的应用修改，请确认发布版本后重试。')
        bundle.writestr('revision', rev)
        for name in sorted(wanted):
            bundle.writestr('source/' + name, git('show', rev + ':' + name))
        print('FamilySchedule {}，{} 个源码文件'.format(rev[:12], len(wanted)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path)
    parser.add_argument('--output', type=Path, default=SITE / 'dist/family-schedule.zip')
    parser.add_argument('--tools-only', action='store_true')
    args = parser.parse_args()
    if not args.tools_only and args.source is None:
        args.source = checkout('FamilySchedule', 'FAMILY_SOURCE', 'app/login/page.tsx')
    if args.source:
        print('源码目录', args.source.resolve())
    pack(args.source, args.output, args.tools_only)
    print(args.output)
