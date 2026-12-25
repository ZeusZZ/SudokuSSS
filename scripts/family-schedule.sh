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
        python3 scripts/family/package.py --output "$work/site.zip" ${FAMILY_SOURCE:+--source "$FAMILY_SOURCE"} ;;
    --rollback|--create-parent|--setup-postgres)
        python3 scripts/family/package.py --output "$work/site.zip" --tools-only ;;
    *) echo '参数错误' >&2; exit 2 ;;
esac
digest=$(shasum -a 256 "$work/site.zip" | awk '{print $1}')
[[ $digest =~ ^[0-9a-f]{64}$ ]]
remote=$(ssh "$server" 'mktemp -d /tmp/family-schedule.XXXXXXXXXX')
[[ $remote =~ ^/tmp/family-schedule\.[a-zA-Z0-9]{10}$ ]]
scp "$work/site.zip" "$server:$remote/site.zip"
ssh -t "$server" "set -e
cd '$remote'
trap 'rm -f site.zip; rmdir $remote' EXIT
echo '$digest  site.zip' | sha256sum -c -
if [ \"\$(id -u)\" = 0 ]; then
    python3 -I site.zip $mode
else
    sudo python3 -I site.zip $mode
fi"
