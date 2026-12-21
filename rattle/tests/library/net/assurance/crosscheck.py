#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare Lean with AnTT and, when supplied, the compiled SCTP state machine."""

import argparse
import itertools
import json
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
RATTLE = HERE.parents[3]
ASSOCIATION = RATTLE / "library/sctp_association"
KEYS = list(itertools.product(range(8), range(256), range(2)))


def table(program):
    text = subprocess.check_output([program], text=True, timeout=180)
    lines = text.splitlines()
    if len(lines) != len(KEYS):
        raise ValueError(f"{program}: expected {len(KEYS)} rows, got {len(lines)}")
    results = []
    for key, line in zip(KEYS, lines):
        s, e, busy, result = map(int, line.split())
        if (s, e, busy) != key or result not in range(8):
            raise ValueError(f"{program}: expected {key} and a valid state, got {line!r}")
        results.append(result)
    return results


def check_antt(checker, results):
    # Have AnTT reduce its own step definition. Each equality names a concrete
    # input, so a discrepancy can be reproduced without trusting a text parser
    # for the AnTT language or transcribing the transition function in Python.
    project = json.loads((ASSOCIATION / "antt-project.json").read_text())
    mounts = {k: str((ASSOCIATION / v).resolve()) for k, v in project["mounts"].items()}
    mounts["sctp_association"] = str(ASSOCIATION)
    project.update(name="comparison", mounts=mounts)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "antt-project.json").write_text(json.dumps(project))
        (root / "specs").mkdir()
        with (root / "specs/Lib.antt").open("w") as out:
            print("from sctp_association use step", file=out)
            print("from std.Bool use true, false", file=out)
            print("from std.Path use refl, ◌≡◌", file=out)
            for (s, e, b), result in zip(KEYS, results, strict=True):
                name = f"row_{s}_{e}_{b}"
                flag = "true" if b else "false"
                print(f"{name} : step {s} {e} {flag} ≡ {result}\n{name} = refl", file=out)
        subprocess.run([checker, "check", "--no-cache", "specs"], cwd=root,
                       check=True, timeout=300)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--antt", type=Path, default=RATTLE / "build/cargo/release/antt")
    parser.add_argument("--binary", type=Path, help="compiled transitions probe")
    args = parser.parse_args()
    expected = table(HERE / "lean/run.sh")
    check_antt(args.antt.resolve(), expected)
    print(f"Lean and AnTT agree on {len(KEYS)} transitions")
    if args.binary:
        actual = table(args.binary.resolve())
        for key, want, got in zip(KEYS, expected, actual):
            if got != want:
                raise SystemExit(f"state/event/busy {key}: Lean {want}, Rattle {got}")
        print(f"Compiled sctp_association::transition matches all {len(KEYS)} rows")


if __name__ == "__main__":
    main()
