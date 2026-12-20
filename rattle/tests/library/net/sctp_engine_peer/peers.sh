#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Exercise the Rattle user-space client against two Linux SCTP servers.
set -euo pipefail
if (( $# != 3 )); then
    echo "Usage: $0 RATTLE_CLIENT RUST_STAGE1 GO_SCTP_ROOT" >&2
    exit 2
fi
client=$(realpath "$1")
rust=$(realpath "$2")
go=$(realpath "$3")
dir=$(dirname "$(realpath "$0")")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

LD_LIBRARY_PATH="$rust/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
    "$rust/bin/rustc" --edition=2024 "$dir/peer.rs" -o "$tmp/rust-sctp"
GOROOT="$go" GOTOOLCHAIN=local CGO_ENABLED=0 "$go/bin/go" build -o "$tmp/go-sctp" "$dir/peer.go"

for name in rust-sctp go-sctp; do
    # A fresh namespace also prevents a previous association from affecting
    # the next server. No change is made to the host's UDP listener.
    timeout 25 unshare --user --map-root-user --net bash -eu -s -- "$tmp" "$name" "$client" <<'PEER'
        ip link set lo up
        ip addr add 127.0.0.2/32 dev lo
        ip addr add 127.0.0.3/32 dev lo
        echo 9899 > /proc/sys/net/sctp/udp_port
        timeout 20 "$1/$2" > "$1/$2.out" &
        peer=$!
        trap 'kill "$peer" 2>/dev/null || true' EXIT
        for ((i=0; i<100; i++)); do
            if grep -qx ready "$1/$2.out"; then break; fi
            kill -0 "$peer"
            sleep 0.05
        done
        grep -qx ready "$1/$2.out"
        timeout 15 "$3" "$2"
        wait "$peer"
        trap - EXIT
PEER
    echo "$name passed heartbeat failover and recovery, stream 1, PPID 0x01020304, 16 KiB loss recovery, reply and EOF"
done
