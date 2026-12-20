#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Run after ./bootstrap.sh. All interface operations run inside fresh namespaces.
# For a separate isolated hardware bench use the binary directly. Connect two
# dedicated links (client .1, server .2 on 192.0.2.0/30 and 198.51.100.0/30).
# Run sctp_links server, then sctp_links client. At "down" disconnect the first
# link and enter down. At "up" reconnect it, wait for carrier and enter up.
set -euo pipefail
cd "$(dirname "$0")/../../../.."
export PATH="$PWD/build/bin:$PWD/build/cargo/release:$PATH"
dir=tests/library/net/sctp_links
bazel build --define checked=off "//$dir"
exe=$(realpath "bazel-bin/$dir/sctp_links")
logs=$(mktemp -d)
trap 'rm -rf "$logs"' EXIT
timeout --kill-after=3 30 unshare --user --map-root-user --net bash -euo pipefail -s -- "$exe" "$logs" <<'LINKS'
exe=$1
logs=$2
cleanup() {
    local pid
    for pid in ${client:-} ${server:-} ${peer:-}; do
        kill "$pid" 2>/dev/null || true
    done
    wait || true
    cat "$logs"/{server,client}.log 2>/dev/null || true
}
trap cleanup EXIT

wait_for_line() {
    local file=$1 line=$2 pid=$3
    for ((i=0;i<400;i++)); do
        if grep -qx "$line" "$file"; then return; fi
        kill -0 "$pid"
        sleep 0.025
    done
    echo "Timed out waiting for $line in $file" >&2
    exit 1
}

# Wait until unshare has actually changed the peer namespace before moving links.
touch "$logs"/{namespace,server.log,client.log}
unshare --net bash -c 'echo ready > "$1"; exec sleep 35' bash "$logs/namespace" &
peer=$!
wait_for_line "$logs/namespace" ready "$peer"
[[ $(readlink "/proc/$peer/ns/net") != "$(readlink /proc/self/ns/net)" ]]
other=(nsenter --target "$peer" --net)
for link in primary alternate; do
    if [[ $link == primary ]]; then prefix=192.0.2; else prefix=198.51.100; fi
    ip link add "$link" type veth peer name "p-$link"
    ip link set "p-$link" netns "$peer"
    ip addr add "$prefix.1/30" dev "$link"
    ip link set "$link" up
    "${other[@]}" ip addr add "$prefix.2/30" dev "p-$link"
    "${other[@]}" ip link set "p-$link" up
done

"${other[@]}" "$exe" server </dev/null >"$logs/server.log" &
server=$!
wait_for_line "$logs/server.log" listening "$server"
mkfifo "$logs/control"
exec 3<>"$logs/control"
"$exe" client <&3 >"$logs/client.log" &
client=$!
for action in down up; do
    wait_for_line "$logs/client.log" "$action" "$client"
    ip link set primary "$action"
    echo "$action" >&3
done
wait "$client"
unset client
wait "$server"
unset server
grep -qx 'client shutdown complete' "$logs/client.log"
grep -qx 'server shutdown complete' "$logs/server.log"
LINKS
