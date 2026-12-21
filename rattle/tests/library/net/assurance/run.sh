#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Standalone checks. The differential test needs both language toolchains.
set -euo pipefail
usage() {
    echo "Usage: $0 [--rust-stage1 PATH --go-root PATH]"
}
stage=
go_root=
while (( $# )); do
    case "$1" in
        --rust-stage1) stage=$(realpath "${2:?missing stage1 directory}"); shift ;;
        --go-root) go_root=$(realpath "${2:?missing go-sctp directory}"); shift ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
    shift
done
if [[ -n $stage || -n $go_root ]]; then
    if [[ -z $stage || -z $go_root || ! -x $stage/bin/rustc || ! -x $go_root/bin/go ]]; then
        echo "Differential checks require both rust-sctp stage1 and go-sctp." >&2
        exit 2
    fi
fi
cd "$(dirname "$0")/../../../.."
dir=tests/library/net/assurance
export PATH="$PWD/build/bin:$PATH"
if [[ ! -x build/rattle || ! -x build/cargo/release/antt ]]; then
    echo "Run ./bootstrap.sh from rattle/ first." >&2
    exit 1
fi
if ! elan run "$(cat "$dir/lean/lean-toolchain")" lean --version; then
    echo "Install the pinned Lean toolchain with elan toolchain install $(cat "$dir/lean/lean-toolchain")" >&2
    exit 1
fi

python3 -B -m unittest discover -s "$dir"
python3 "$dir/mutations.py"
bazel build --define checked=off "//$dir/transitions"
python3 "$dir/crosscheck.py" --binary "bazel-bin/$dir/transitions/transitions"
python3 "$dir/implementation.py"

if [[ -n $stage ]]; then
    bazel build --define checked=off "//$dir/differential"
    "$dir/differential/run.sh" "bazel-bin/$dir/differential/differential" "$stage" "$go_root"
else
    echo "Peer comparisons not requested. Supply --rust-stage1 and --go-root for all receivers."
fi
