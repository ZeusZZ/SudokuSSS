#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
server=${1:-}
mode=${2:-}
if [[ $# -gt 2 || ! $server =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.@-]*$ ]]; then
    echo '用法: bash scripts/family-schedule.sh 用户名@主机 [--dry-run|--setup-postgres|--rollback|--create-parent]' >&2
    exit 2
fi
work=$(mktemp -d)
trap 'rm -f "$work/site.zip"; rmdir "$work"' EXIT
case "$mode" in
    ''|--dry-run)
        python3 scripts/family/package.py --output "$work/site.zip" ;;
    --rollback|--create-parent|--setup-postgres)
        python3 scripts/family/package.py --output "$work/site.zip" --tools-only ;;
    *) echo '参数错误' >&2; exit 2 ;;
esac
bash scripts/remote.sh "$server" "$work/site.zip" "$mode"
