#!/usr/bin/env bash
# Internal transport shared by all deployments. Keep the remote TTY for sudo/getpass.
set -euo pipefail
server=${1:-}
payload=${2:-}
[[ $server =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.@-]*$ && -f "$payload" ]] || exit 2
shift 2
args=
for arg in "$@"; do
    [[ -n $arg ]] || continue
    [[ $arg =~ ^(--[a-z][a-z-]*|[a-f0-9]{24}|[0-9]{8}-[0-9]{6}-[a-zA-Z0-9_-]+)$ ]] || exit 2
    args="$args $arg"
done
digest=$(shasum -a 256 "$payload" | awk '{print $1}')
[[ $digest =~ ^[0-9a-f]{64}$ ]]

# The short, private path also fits macOS's Unix socket length limit.
umask 077
work=$(mktemp -d /tmp/zzdd-ssh.XXXXXXXXXX)
socket="$work/ctl"
# A missing master must fail instead of opening another authenticated connection.
client=(-S "$socket" -o ControlMaster=no -o BatchMode=yes -o ProxyCommand=false)
cleanup() {
    ssh -S "$socket" -O exit "$server" >/dev/null 2>&1 || true
    rm -f "$socket"
    rmdir "$work" || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
ssh -fN -o ControlMaster=yes -o ControlPersist=60s -S "$socket" "$server"
ssh -S "$socket" -O check "$server" >/dev/null 2>&1 || {
    echo '未能建立 SSH 复用连接，已停止。' >&2
    exit 1
}

# Send bytes on a non-PTY channel. Prompting uses a separate channel on the same connection.
remote=$(ssh "${client[@]}" -T "$server" 'set -e
umask 077
d=$(mktemp -d /tmp/zzdd-site.XXXXXXXXXX)
cleanup_upload() { rm -f "$d/site.run"; rmdir "$d"; }
trap cleanup_upload EXIT
cat > "$d/site.run"
printf "%s\n" "$d"
trap - EXIT' < "$payload")
[[ $remote =~ ^/tmp/zzdd-site\.[A-Za-z0-9]{10}$ ]] || { echo '远程临时目录无效' >&2; exit 1; }
ssh "${client[@]}" -t "$server" "set -e
cd '$remote'
trap 'rm -f site.run; rmdir $remote' EXIT
echo '$digest  site.run' | sha256sum -c -
if [ \"\$(id -u)\" = 0 ]; then
    python3 -I site.run$args
else
    sudo python3 -I site.run$args
fi"
