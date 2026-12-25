"""Resolve a sibling checkout or the original two-level layout without machine-specific paths."""
import os
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]


def checkout(name, variable, marker, site=SITE):
    override = os.environ.get(variable)
    if override:
        path = Path(override).expanduser().resolve()
        if not (path / marker).is_file():
            raise SystemExit('{} 指向的路径缺少 {}: {}'.format(variable, marker, path))
        return path
    matches = {p.resolve() for p in (site.parent / name, site.parent.parent / name)
               if (p / marker).is_file()}
    if len(matches) != 1:
        raise SystemExit('未找到唯一的 {}，请用 {} 指定仓库根目录。'.format(name, variable))
    return matches.pop()
