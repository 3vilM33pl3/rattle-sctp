#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# All nftables, forwarding and veth operations run in fresh network namespaces.
set -euo pipefail
cd "$(dirname "$0")/../../../.."
export PATH="$PWD/build/bin:$PWD/build/cargo/release:$PATH"
dir=tests/library/net/sctp_nat
bazel build --define checked=off "//$dir"
exe=$(realpath "bazel-bin/$dir/sctp_nat")
logs=$(mktemp -d)
trap 'rm -rf "$logs"' EXIT
timeout --kill-after=3 25 unshare --user --map-root-user --net bash -euo pipefail -s -- "$exe" "$logs" <<'ROUTER'
exe=$1
logs=$2
cleanup() {
    local pid
    for pid in ${client:-} ${server:-} ${client_ns:-} ${server_ns:-}; do
        kill "$pid" 2>/dev/null || true
    done
    wait || true
    cat "$logs"/{server,client}.log 2>/dev/null || true
}
trap cleanup EXIT

wait_for_line() {
    local file=$1 line=$2 pid=$3
    for ((i=0;i<300;i++)); do
        if grep -qx "$line" "$file"; then return; fi
        kill -0 "$pid"
        sleep 0.025
    done
    echo "Timed out waiting for $line in $file" >&2
    exit 1
}

connect_peer() {
    local pid=$1 link=$2 local_ip=$3 peer_ip=$4
    [[ $(readlink "/proc/$pid/ns/net") != "$(readlink /proc/self/ns/net)" ]]
    ip link add "$link" type veth peer name "p-$link"
    ip link set "p-$link" netns "$pid"
    ip addr add "$local_ip/30" dev "$link"
    ip link set "$link" up
    nsenter -t "$pid" -n ip addr add "$peer_ip/30" dev "p-$link"
    nsenter -t "$pid" -n ip link set "p-$link" up
}

# Replace the rules as one transaction. Moving both directions to a new
# conntrack zone forces a fresh SNAT binding on the same client socket.
# Disallow stale return ports even while the old mapping is still cached.
translate() {
    local zone=$1 port=$2
    nft -f - <<RULES
flush chain ip test_nat inbound
flush chain ip test_nat outbound
add rule ip test_nat inbound iifname "outside" udp dport != $port drop
add rule ip test_nat inbound ct zone set $zone
add rule ip test_nat outbound oifname "outside" ip saddr 192.0.2.1 udp sport 9899 counter snat to 198.51.100.1:$port
RULES
}

touch "$logs"/{inside,outside,server.log,client.log}
unshare --net bash -c 'echo ready > "$1"; exec sleep 30' bash "$logs/inside" &
client_ns=$!
unshare --net bash -c 'echo ready > "$1"; exec sleep 30' bash "$logs/outside" &
server_ns=$!
wait_for_line "$logs/inside" ready "$client_ns"
wait_for_line "$logs/outside" ready "$server_ns"
connect_peer "$client_ns" inside 192.0.2.2 192.0.2.1
connect_peer "$server_ns" outside 198.51.100.1 198.51.100.2
nsenter -t "$client_ns" -n ip route add 198.51.100.2/32 via 192.0.2.2
echo 1 > /proc/sys/net/ipv4/ip_forward
nft add table ip test_nat
nft 'add chain ip test_nat inbound { type filter hook prerouting priority raw; policy accept; }'
nft 'add chain ip test_nat outbound { type nat hook postrouting priority srcnat; policy accept; }'
translate 1 40001

nsenter -t "$server_ns" -n "$exe" server </dev/null >"$logs/server.log" &
server=$!
wait_for_line "$logs/server.log" listening "$server"
mkfifo "$logs/control"
exec 3<>"$logs/control"
nsenter -t "$client_ns" -n "$exe" client <&3 >"$logs/client.log" &
client=$!
wait_for_line "$logs/client.log" rebind "$client"
translate 2 40002
echo rebound >&3
wait "$client"
unset client
wait "$server"
unset server
grep -qx 'shutdown complete' "$logs/client.log"
grep -qx 'shutdown complete' "$logs/server.log"
ROUTER
