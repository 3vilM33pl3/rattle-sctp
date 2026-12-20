# SPDX-License-Identifier: Apache-2.0
"""Keep the SCTP proof guide's source references aligned with the checkout."""

import re
from pathlib import Path

RATTLE = Path(__file__).resolve().parents[4]
GUIDE = RATTLE / "docs/SCTP_PROOFS.md"
LINK = re.compile(r"\[`([\w:]+)`\]\(\.\./(library/sctp\w*/[\w/]+\.(?:rt|antt))#L(\d+)\)")
RFC = re.compile(r"https://www\.rfc-editor\.org/rfc/rfc\d+\.html#(?:section-|appendix-)[\w.-]+")


def declarations():
    """The SCTP libraries use #[total] and top-level AnTT theorem signatures."""
    for path in sorted((RATTLE / "library").glob("sctp*/src/**/*.rt")):
        total = False
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if line.strip() == "#[total]":
                total = True
            elif total and (fn := re.search(r"\bfn (\w+)\(", line)):
                yield path.relative_to(RATTLE).as_posix(), number, fn[1]
                total = False
    for path in sorted((RATTLE / "library").glob("sctp*/specs/**/*.antt")):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            # Model definitions use 'abbrev'. The CRC test vector is data.
            signature = re.match(r"^(?:pub )?(\w+)\s*:", line)
            if signature and line != "fixture : List ℕ":
                yield path.relative_to(RATTLE).as_posix(), number, signature[1]


def check_catalogue(text):
    expected = set(declarations())
    seen = set()
    for number, line in enumerate(text.splitlines(), 1):
        for label, path, start in LINK.findall(line):
            row = line.split("|")
            if len(row) != 5 or not row[2].strip() or not RFC.search(row[3]):
                raise ValueError(f"catalogue line {number} needs an explanation and RFC anchor")
            ref = (path, int(start), label.split("::")[-1])
            if ref not in expected:
                raise ValueError(f"stale catalogue link at line {number}: {ref}")
            seen.add(ref)
    if missing := expected - seen:
        raise ValueError(f"missing catalogue entry: {min(missing)}")
    return len(seen)
