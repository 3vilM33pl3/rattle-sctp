#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Audit SCTP RFC coverage and reject losses against a Git baseline."""

import argparse
import csv
import hashlib
import io
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from inventory import SOURCES, inventory
from catalogue import GUIDE, check_catalogue

ROOT = Path(__file__).resolve().parents[5]
MATRIX = Path(__file__).with_name("requirements.csv").resolve()
FIELDS = "id line keyword status scope implementation proof test".split()
# ID, line and keyword, one comma-separated triple per LF. Review changes
# with --sources so an initial checkout also detects dropped requirements.
INDEX_SHA256 = "7b42d89e3dd347c30e81b1328ab802db995943fad5f9013fa8c9aa4f026b8d84"
LEVELS = ("unmapped", "partial", "covered")
LINKS_FIXTURE = "tests/library/net/sctp_links/src/main.rt"


def read_matrix(text):
    table = csv.DictReader(io.StringIO(text), strict=True)
    if table.fieldnames != FIELDS:
        raise ValueError("unexpected coverage columns")
    rows = {}
    for row in table:
        if None in row or None in row.values() or any(v != v.strip() for v in row.values()):
            raise ValueError(f"malformed row at line {table.line_num}")
        key = row["id"]
        if key in rows or not key or row["status"] not in LEVELS:
            raise ValueError(f"{key}: duplicate, empty ID or invalid status")
        rows[key] = row
    return rows


def check_index(rows, sources=None):
    triples = [(r["id"], r["line"], r["keyword"]) for r in rows.values()]
    data = "".join(",".join(t) + "\n" for t in triples)
    if hashlib.sha256(data.encode()).hexdigest() != INDEX_SHA256:
        raise ValueError("RFC index differs from pinned occurrence list")
    if sources and triples != list(inventory(sources)):
        raise ValueError("RFC index differs from the source texts")


def check_ref(kind, ref, root):
    path, sep, symbol = ref.partition("#")
    links_test = kind == "test" and path == LINKS_FIXTURE and symbol == "main"
    if not sep or not (links_test or re.fullmatch(
            r"(?:library/sctp\w*/(?:src|specs)|tests/library/net)/\w+\.(?:rt|antt)", path)):
        raise ValueError(f"invalid {kind} path {ref}")
    file = root / "rattle" / path
    if not file.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"evidence outside repository {path}")
    content = file.read_text()
    name, _, clause = symbol.partition(":")
    if not re.fullmatch(r"\w+", name) or (clause and kind != "proof"):
        raise ValueError(f"invalid {kind} symbol {symbol}")
    if path.endswith(".antt"):
        # A definition alone (e.g. abbrev pub) is not a theorem.
        ok = (kind == "proof" and not clause
              and re.search(rf"^pub {name}\s*:", content, re.M)
              and re.search(rf"^{name}\b[^\n]*=", content, re.M))
    else:
        fn = rf"^[ \t]*(?:pub(?:\(\w+\))? +)?fn {name}(?:<'\w+>)?\s*\("
        if kind == "test":
            # Most tests use #[test]. The UDP and link fixtures are standalone programs.
            if links_test or path == "tests/library/net/sctp_engine_udp.rt":
                ok = re.search(fn, content, re.M)
                if name != "main":
                    # Only accept fixture cases called directly by main.
                    main = re.search(r"^fn main\(\)[^{]*\{(.*?)^\}", content, re.M | re.S)
                    ok = ok and main and re.search(rf"^[ \t]+{name}\(", main[1], re.M)
            else:
                ok = re.search(r"^[ \t]*#\[test\]\s*" + fn, content, re.M)
        elif kind == "proof":
            # Limit the search to this contract, before the opening body brace.
            contracts = re.finditer(fn + r"(.*?)(?=^[ \t]*(?:\{|(?:pub\S* +)?fn ))", content, re.M | re.S)
            label = "" if clause == "unnamed" else f" {clause}"
            ok = (re.fullmatch(r"\w+", clause)
                  and any(re.search(rf"^\s*ensures{label}\s*\{{", c[1], re.M) for c in contracts))
        else:
            ok = re.search(fn, content, re.M)
    if not ok:
        raise ValueError(f"unresolved {kind} {ref}")


def check_evidence(rows, root=ROOT):
    for key, row in rows.items():
        if row["status"] == "unmapped":
            if any(row[k] for k in FIELDS[4:]):
                raise ValueError(f"{key}: unmapped entry has evidence")
            continue
        if not row["scope"] or not row["implementation"] or not row["test"]:
            raise ValueError(f"{key}: missing scope, implementation or test")
        if row["status"] == "covered" and not row["proof"]:
            raise ValueError(f"{key}: covered entry needs proof")
        for kind in ("implementation", "proof", "test"):
            if row[kind]:
                try:
                    check_ref(kind, row[kind], root)
                except (OSError, ValueError) as error:
                    raise ValueError(f"{key}: {error}") from error


def compare(base, current):
    for key, old in base.items():
        new = current.get(key)
        if not new or any(old[field] != new[field] for field in FIELDS[:3]):
            raise ValueError(f"{key}: requirement removed or changed")
        if LEVELS.index(new["status"]) < LEVELS.index(old["status"]):
            raise ValueError(f"{key}: coverage downgraded")
        if old["proof"] and not new["proof"]:
            raise ValueError(f"{key}: proof link removed")


def baseline(revision):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True)
    sha = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").strip()
    path = str(MATRIX.relative_to(ROOT))
    if not git("ls-tree", sha, "--", path):
        print("No matrix in base commit. Checking pinned inventory and current evidence.")
        return {}
    return read_matrix(git("show", f"{sha}:{path}"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="verify against directory of pinned NUMBER.txt files")
    parser.add_argument("--base", help="refuse downgrades relative to this Git commit")
    args = parser.parse_args()
    rows = read_matrix(MATRIX.read_text())
    check_index(rows, args.sources)
    check_evidence(rows)
    print(f"Proof catalogue: {check_catalogue(GUIDE.read_text())} source links checked")
    if args.base:
        compare(baseline(args.base), rows)
    for number in SOURCES:
        subset = [r for k, r in rows.items() if k.startswith(f"{number}/")]
        counts = Counter(r["status"] for r in subset)
        print(f"RFC {number}: {len(subset)} occurrences, " +
              ", ".join(f"{counts[level]} {level}" for level in LEVELS) +
              f", {sum(bool(r['proof']) for r in subset)} with proof links")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, csv.Error, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
