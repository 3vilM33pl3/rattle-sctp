#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Type-check the model, enforce the axiom guards, then emit its transition table.
set -euo pipefail
cd "$(dirname "$0")"
# Lean reports some errors on stdout. Never pass diagnostics or partial rows
# to a caller as a table.
if table=$(elan run "$(cat lean-toolchain)" lean -DwarningAsError=true --run Association.lean); then
    printf '%s\n' "$table"
else
    printf '%s\n' "$table" >&2
    exit 1
fi
