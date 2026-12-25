"""Package the migration tools independently from the DocStore application."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from repositories import checkout
from docstore.database import SCHEMA_HASH, digest


def source_files(root):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args])

    rev = git('rev-parse', 'HEAD').decode().strip()
    fixed = {'package.json', 'package-lock.json', '.eslintrc.json', 'postcss.config.js',
             'prisma/schema.prisma', 'middleware.ts', 'tsconfig.json', 'next.config.js',
             'tailwind.config.ts'}
    dirs = ('app', 'components', 'lib', 'public', 'hooks', 'utils')
    if git('status', '--porcelain', '--', *dirs, *sorted(fixed)):
        raise SystemExit('DocStore 应用代码有未提交变更。')
    tracked = set(git('ls-tree', '-r', '--name-only', '-z', rev).decode().split('\0'))
    names = fixed | {n for n in tracked if n.split('/')[0] in dirs}
    if not names <= tracked or not {'lib/prisma.ts', 'app/login/page.tsx'} <= names:
        raise SystemExit('源码不完整，请检查 DocStore 目录。')
    if any(n not in fixed and not re.fullmatch(
            r'[\w/\[\](). -]+\.(tsx?|css|png|svg|webp|jpg|ico|woff2?)', n) for n in names):
        raise SystemExit('发现白名单外的应用文件，请先检查打包规则。')
    data = {n: git('show', rev + ':' + n) for n in sorted(names)}
    if digest(data['prisma/schema.prisma']) != SCHEMA_HASH:
        raise SystemExit('数据库模型已变化，请先单独审核迁移及备份格式。')
    print('DocStore {} {}，{} 个文件'.format(root, rev[:12], len(data)))
    return rev, data


def pack(output, source=None):
    output.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(output, 'w', ZIP_DEFLATED) as z:
        z.write(HERE / 'server.py', '__main__.py')
        z.write(HERE / 'database.py', 'database.py')
        z.write(HERE / 'schema.sql', 'schema.sql')
        z.write(HERE.parent / 'deploy.py', 'site_helpers.py')
        if source:
            rev, files = source_files(source)
            z.writestr('revision', rev)
            for name, data in files.items():
                z.writestr('source/' + name, data)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=HERE.parents[1] / 'dist/docstore.zip')
    parser.add_argument('--tools-only', action='store_true')
    args = parser.parse_args()
    pack(args.output, None if args.tools_only else checkout('DocStore', 'DOCSTORE_SOURCE', 'lib/prisma.ts'))
    print(args.output)
