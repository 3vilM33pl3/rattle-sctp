#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# From any directory, after bootstrapping Rattle on x86-64 Linux.
set -euo pipefail

usage() {
    echo "Usage: $0 [--udp] [--nat] [--assurance] [--rust-stage1 PATH] [--go-root PATH]"
    echo "  --assurance         add proof mutations and Lean comparison, plus differential runs with both peers"
    echo "  --udp               observe SCTP over UDP in a private Linux network namespace"
    echo "  --nat               exercise port rebinding through an isolated Linux nftables router"
    echo "  --go-root PATH      also run the user-space engine against Rust and Go (requires --rust-stage1)"
    echo "  --rust-stage1 PATH  exchange records with a rust-sctp peer built by PATH/bin/rustc"
}

assurance=false
udp=false
nat=false
stage=
go_root=
while (($#)); do
    case "$1" in
        --assurance) assurance=true ;;
        --udp) udp=true ;;
        --nat) nat=true ;;
        --go-root)
            if (($# < 2)) || [[ ! -x $2/bin/go ]]; then
                echo "Supply a go-sctp root containing bin/go." >&2
                exit 2
            fi
            go_root=$(realpath "$2")
            shift ;;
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

if [[ -n $go_root && -z $stage ]]; then
    echo "--go-root requires --rust-stage1 for the two-peer fixture." >&2
    exit 2
fi

cd "$(dirname "$0")/../../.."
if [[ ! -x build/rattle || ! -x build/cargo/release/antt ]]; then
    echo "Run ./bootstrap.sh from rattle/ first." >&2
    exit 1
fi
if ! command -v bazel >/dev/null; then
    export PATH="$PWD/build/bin:$PATH"
fi

# Check the normative inventory and re-elaborate each model without a proof cache.
python3 tests/library/net/coverage/check.py
antt=$PWD/build/cargo/release/antt
crates=(sctp sctp_association sctp_control sctp_delivery sctp_transport sctp_window sctp_exchange sctp_path sctp_engine sctp_lifecycle)
build_targets=(//library/std)
test_targets=(//tests/library/net:sctp_engine_udp_test)
for crate in "${crates[@]}"; do
    (cd "library/$crate" && "$antt" check --no-cache specs)
    build_targets+=("//library/$crate")
    test_targets+=("//library/$crate:${crate}_test")
done
"$antt" check --no-cache logic/linux/calls/src
"$antt" check --no-cache logic/linux/host/tests/src

# Ask for the library on its own and with cfg(test). Do not import release proofs.
bazel build --define checked=off "${build_targets[@]}"
bazel test --define checked=off --nocache_test_results \
    "${test_targets[@]}" \
    //library/std/tests/sctp_options:sctp_options_test \
    //tests/library/net:sctp_loopback_test \
    //tests/library/net:sockets_test \
    //tests/runner/stack:stack_test \
    //tests/programs/linux/unclaimed:unclaimed_test \
    //compiler/backend/refinement/linux:linux_test \
    //compiler/backend/refinement/linux/tests:linux_tests_test

if "$udp"; then
    tests/library/net/sctp_udp/run.sh
    tests/library/net/sctp_links/run.sh
fi
if "$nat"; then tests/library/net/sctp_nat/run.sh; fi
if [[ -n $stage ]]; then tests/library/net/sctp_interop/run.sh "$stage"; fi
if [[ -n $go_root ]]; then
    dir=tests/library/net/sctp_engine_peer
    bazel build --define checked=off "//$dir"
    "$dir/peers.sh" "bazel-bin/$dir/sctp_engine_peer" "$stage" "$go_root"
fi

if "$assurance"; then
    args=()
    if [[ -n $go_root ]]; then args=(--rust-stage1 "$stage" --go-root "$go_root"); fi
    tests/library/net/assurance/run.sh "${args[@]}"
fi
