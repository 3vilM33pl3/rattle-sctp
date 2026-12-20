#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Run two independent compilers against Linux. Pass the rust-sctp stage1 directory.
set -euo pipefail
stage=$(realpath "${1:?pass rust-sctp/build/host/stage1}")
cd "$(dirname "$0")/../../../.."
dir=tests/library/net/sctp_interop
bazel build "//$dir"
tmp=$(mktemp -d)
peer=
cleanup() {
    if [[ -n $peer ]]; then kill "$peer" 2>/dev/null || true; fi
    rm -rf "$tmp"
}
trap cleanup EXIT
LD_LIBRARY_PATH="$stage/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" "$stage/bin/rustc" --edition=2024 "$dir/peer.rs" -o "$tmp/peer"
timeout 20 "$tmp/peer" > "$tmp/address" &
peer=$!
for i in {1..100}; do
    if [[ -s $tmp/address ]]; then break; fi
    kill -0 "$peer"
    sleep 0.05
done
read -r address < "$tmp/address"
timeout 10 "bazel-bin/$dir/sctp_interop" "$address"
wait "$peer"
peer=
echo "SCTP interop passed on stream 1 with PPID 0x01020304"
