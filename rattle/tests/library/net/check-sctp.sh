#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# From any directory, after bootstrapping Rattle on x86-64 Linux.
set -euo pipefail

usage() {
    echo "Usage: $0 [--udp] [--rust-stage1 PATH]"
    echo "  --udp               observe SCTP over UDP in a private Linux network namespace"
    echo "  --rust-stage1 PATH  exchange records with a rust-sctp peer built by PATH/bin/rustc"
}

udp=false
stage=
while (($#)); do
    case "$1" in
        --udp) udp=true ;;
        --rust-stage1)
            if (($# < 2)) || [[ ! -x $2/bin/rustc ]]; then
                echo "Supply a rust-sctp stage1 directory containing bin/rustc." >&2
                exit 2
            fi
            stage=$(realpath "$2")
            shift ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
    shift
done

cd "$(dirname "$0")/../../.."
if [[ ! -x build/rattle || ! -x build/cargo/release/antt ]]; then
    echo "Run ./bootstrap.sh from rattle/ first." >&2
    exit 1
fi
if ! command -v bazel >/dev/null; then
    export PATH="$PWD/build/bin:$PATH"
fi

# These check the wire model and Linux request rules independently of Bazel.
antt=$PWD/build/cargo/release/antt
(cd library/sctp && "$antt" check --no-cache specs)
"$antt" check --no-cache logic/linux/calls/src
"$antt" check --no-cache logic/linux/host/tests/src

# Ask for the library on its own and with cfg(test). Do not import release proofs.
bazel build --define checked=off //library/sctp //library/std
bazel test --define checked=off --nocache_test_results \
    //library/sctp:sctp_test \
    //library/std/tests/sctp_options:sctp_options_test \
    //tests/library/net:sctp_loopback_test \
    //tests/library/net:sockets_test \
    //tests/runner/stack:stack_test \
    //tests/programs/linux/unclaimed:unclaimed_test \
    //compiler/backend/refinement/linux:linux_test \
    //compiler/backend/refinement/linux/tests:linux_tests_test

if "$udp"; then tests/library/net/sctp_udp/run.sh; fi
if [[ -n $stage ]]; then tests/library/net/sctp_interop/run.sh "$stage"; fi
