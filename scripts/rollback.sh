#!/usr/bin/env bash
# No website build or local release archive is required to roll back.
set -euo pipefail
if [[ $# -lt 1 ]]; then
    echo '用法: bash scripts/rollback.sh 用户名@主机 [备份编号] [--dry-run]' >&2
    exit 2
fi
server=$1
shift
exec bash "$(dirname "$0")/publish.sh" "$server" --rollback "$@"
