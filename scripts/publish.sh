#!/usr/bin/env bash
# Run on the Mac. SSH host aliases (including custom ports) work too.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -lt 1 || ! $1 =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.@-]*$ ]]; then
    echo "用法: bash scripts/publish.sh 用户名@主机 [--sync-pane] [--with-pages] [--dry-run]" >&2
    exit 2
fi
server=$1
shift
sync=
pages=
check=
mode=
id=
for opt in "$@"; do
    case "$opt" in
        --with-pages) pages=--with-pages ;;
        --sync-pane) sync=--sync-pane ;;
        --rollback) mode=--rollback ;;
        [0-9]*)
            [[ $opt =~ ^[0-9]{8}-[0-9]{6}-[a-zA-Z0-9_-]+$ && -n $mode && -z $id ]] || exit 2
            id=$opt ;;
        --dry-run) check=--dry-run ;;
        *) echo "未知参数 $opt" >&2; exit 2 ;;
    esac
done

if [[ -n $mode ]]; then
    [[ -z $sync && -z $pages ]] || exit 2
    payload=scripts/deploy.py
else
    python3 scripts/site.py ${sync:+"$sync"} ${pages:+"$pages"}
    payload=dist/zzdd-site-deploy.zip
    if [[ -n $pages ]]; then payload=dist/zzdd-site-pages.zip; fi
fi
bash scripts/remote.sh "$server" "$payload" "$mode" "$id" "$check"
