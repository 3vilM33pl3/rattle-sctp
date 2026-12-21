#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
scenarios=(clean duplicate reordered fragment-loss shutdown-loss cookie-loss post-accept)
mode=(--observe)
if [[ ${1:-} == --post-accept ]]; then
    scenarios=(post-accept)
    mode=()
    shift
fi
if (( $# != 3 )); then
    echo "Usage: $0 [--post-accept] RATTLE_DIFFERENTIAL RUST_STAGE1 GO_SCTP_ROOT" >&2
    exit 2
fi
client=$(realpath "$1")
rust=$(realpath "$2")
go=$(realpath "$3")
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

cc -std=c11 -Wall -Wextra -Werror linux.c -o "$tmp/linux"
LD_LIBRARY_PATH="$rust/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
    "$rust/bin/rustc" --edition=2024 peer.rs -o "$tmp/rust"
GOROOT="$go" GOTOOLCHAIN=local CGO_ENABLED=0 "$go/bin/go" build -o "$tmp/go" peer.go
ln -s "$client" "$tmp/rattle"

for scenario in "${scenarios[@]}"; do
    for name in linux rust go rattle; do
        echo "Running $scenario against $name"
        # Never reconfigure host networking. One namespace per association
        # also prevents state from earlier runs reusing the same four-tuple.
        timeout -k 2 20 unshare --user --map-root-user --net bash -euo pipefail -s -- \
            "$tmp" "$name" "$scenario" <<'RUN'
        ip link set lo up
        ip addr add 127.0.0.3/32 dev lo
        if [[ $2 != rattle ]]; then
            echo 9899 > /proc/sys/net/sctp/udp_port
        fi
        exec python3 scenario.py "$1" "$2" "$3" > "$1/$2.out"
RUN
    done
    python3 compare.py "$scenario" "$tmp" "${mode[@]}"
done
