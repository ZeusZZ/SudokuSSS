#!/usr/bin/env bash
# Read only the OpenSSH version and configured hybrid key exchanges. Do not reload sshd.
set -euo pipefail
[[ $# == 1 && $1 =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.@-]*$ ]] || {
    echo '用法: bash scripts/check-ssh.sh 用户名@主机' >&2
    exit 2
}
server=$1
ssh -V
ssh -G "$server" | awk '$1 == "kexalgorithms" {
    n=split($2, k, ","); list=""
    for(i=1;i<=n;i++) if(k[i] ~ /^(mlkem|sntrup)/) list=list " " k[i]
    print "客户端对该主机启用的混合密钥交换算法", (list ? list : "未发现")
}'
ssh -t "$server" 'set -e
rpm -q openssh-server
if [ "$(id -u)" = 0 ]; then
    config=$(/usr/sbin/sshd -T)
else
    config=$(sudo /usr/sbin/sshd -T)
fi
echo "服务端 sshd 当前配置的混合密钥交换算法"
matches=$(printf "%s\n" "$config" | sed -n "s/^kexalgorithms //p" | tr "," "\n" | grep -E "^(mlkem|sntrup)" || true)
printf "%s\n" "${matches:-未发现}"'
