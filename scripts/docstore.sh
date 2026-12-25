#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
server=${1:-}
mode=${2:-}
id=${3:-}
usage() {
    echo 'bash scripts/docstore.sh USER@HOST [--dry-run|--rehearse|--migrate-local|--backup|--list-backups|--restore-local ID|--switch-remote|--rollback|--enable-backups|--disable-backups]' >&2
    exit 2
}
[[ $server =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.@-]*$ && $# -le 3 ]] || usage
if [[ $mode == --restore-local ]]; then
    [[ $id =~ ^[a-f0-9]{24}$ ]] || usage
elif [[ $# -gt 2 ]]; then
    usage
fi
case "$mode" in
    '') flag='' ;;
    --dry-run|--rehearse|--migrate-local|--backup|--list-backups|--restore-local|--switch-remote|--rollback|--enable-backups|--disable-backups) flag='--tools-only' ;;
    *) usage ;;
esac
work=$(mktemp -d)
trap 'rm -f "$work/site.zip"; rmdir "$work"' EXIT
python3 scripts/docstore/package.py --output "$work/site.zip" $flag
digest=$(shasum -a 256 "$work/site.zip" | awk '{print $1}')
[[ $digest =~ ^[0-9a-f]{64}$ ]]
remote=$(ssh "$server" 'mktemp -d /tmp/zzdd-docstore.XXXXXXXXXX')
[[ $remote =~ ^/tmp/zzdd-docstore\.[a-zA-Z0-9]{10}$ ]]
scp "$work/site.zip" "$server:$remote/site.zip"
ssh -t "$server" "set -e
cd '$remote'
trap 'rm -f site.zip; rmdir $remote' EXIT
echo '$digest  site.zip' | sha256sum -c -
if [ \"\$(id -u)\" = 0 ]; then
    python3 -I site.zip $mode $id
else
    sudo python3 -I site.zip $mode $id
fi"
