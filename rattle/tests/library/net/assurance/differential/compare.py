#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check all observed receiver traces against each other and the send contract."""

import sys
from pathlib import Path

# RFC 9260 §§3.3.1, 6.6. SSN has no meaning when U is set. All four
# receivers normalise that case to -1 and convert PPID octets to big endian.
EXPECTED = [
    f"1 0 {0x01020304} {b'first'.hex()}",
    f"0 -1 {0x89abcdef} {b'unordered'.hex()}",
    f"1 1 {0x10203040} {bytes(i % 251 for i in range(4097)).hex()}",
    "eof",
]


def compare(scenario, directory, observe=False):
    names = ("linux", "rust", "go", "rattle")
    traces = {name: (directory / f"{name}.out").read_text().splitlines() for name in names}
    if scenario == "post-accept":
        for name, lines in traces.items():
            outcome = "no COOKIE ACK after retries" if lines == ["no-cookie-ack"] else "see trace"
            print(f"{name}: {'recovered' if lines == EXPECTED else outcome}", flush=True)
        # Report this exact observed kernel difference separately. Never excuse
        # an application error, a different trace, or disagreement among bindings.
        if (traces["linux"] == traces["rust"] == traces["go"] == ["no-cookie-ack"]
                and traces["rattle"] == EXPECTED):
            difference = "post-accept: only Rattle recovered after the lost COOKIE ACK"
            if not observe:
                raise ValueError(difference)
            print(f"DIFFERENCE {difference}", flush=True)
            return
    # Also reject shared deviations, even if all peers agree with one another.
    for name, lines in traces.items():
        if len(lines) != len(EXPECTED):
            raise ValueError(f"{scenario}/{name}: expected {len(EXPECTED)} lines, got {len(lines)}")
    for i, target in enumerate(EXPECTED):
        values = {name: lines[i] for name, lines in traces.items()}
        if len(set(values.values())) > 1 or values["linux"] != target:
            for name, line in values.items():
                if line != target:
                    j = next((n for n, (a, b) in enumerate(zip(line, target)) if a != b),
                             min(len(line), len(target)))
                    print(f"{scenario}/{name} line {i+1} offset {j}: "
                          f"wanted {target[j:j+32]!r}, got {line[j:j+32]!r}", file=sys.stderr)
            raise ValueError(f"{scenario}: unexpected record trace")
    print(f"PASS {scenario}: Linux, Rust, Go and Rattle agree on three records and EOF")


if __name__ == "__main__":
    try:
        compare(sys.argv[1], Path(sys.argv[2]), observe=sys.argv[3:] == ["--observe"])
    except ValueError as error:
        sys.exit(str(error))
