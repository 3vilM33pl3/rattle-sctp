#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# A new network namespace is essential. Never change the host's SCTP UDP listener.
set -euo pipefail
cd "$(dirname "$0")/../../../.."
dir=tests/library/net/sctp_udp
bazel build "//$dir"
unshare --user --map-root-user --net bash -ec '
    ip link set lo up
    echo 9899 > /proc/sys/net/sctp/udp_port
    exec python3 "$1/observe.py" "bazel-bin/$1/sctp_udp"
' bash "$dir"
