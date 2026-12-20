# SPDX-License-Identifier: Apache-2.0
"""Reproduce the occurrence index from the RFC Editor's numbered .txt files."""

import hashlib
import re
from collections import Counter

# SHA-256 of https://www.rfc-editor.org/rfc/rfc{number}.txt (unmodified).
SOURCES = {
    3758: "4441419d5a0faf5d1b7560b23d151d820469ccdd7bf7f4e8ab218e87c82abba9",
    4895: "0ab0ee55c0f7e94a62edc07e0ddc53f9231f946cbf8ab2e3a317a74e09f7afd9",
    5061: "0ff56098eeb34fff7c4eb2b66b3c805cb27e854c05662cf5519b1f4ebb44b0c1",
    6525: "c05b5607ceb697c90e156fcc197bce42fbf6dd4303d55658b9c4115049da27de",
    6951: "345f68eaf100ba0a8fb7f1609fc2e9a951a208d58dfeabc8a6c7ea1a7d672551",
    9260: "04bdd3255e9e5ddf1e401e9d5d726ec2750e5269cb52485db3f7f4fe77500354",
}
HEADING = re.compile(r"^(\d+(?:\.\d+)*)\.?\s")
KEYWORD = re.compile(
    r"\b(?:(?:MUST|SHALL|SHOULD)(?:\s+NOT)?|(?:NOT\s+)?RECOMMENDED|REQUIRED|MAY|OPTIONAL)\b"
)


def occurrences(number, text):
    # Keep one LF per input line, including on old page boundaries. This lets
    # MUST and NOT span a page without losing the original one-based line.
    lines = text.split("\n")
    sections = {}
    section = None
    for n, line in enumerate(lines):
        heading = HEADING.match(line)
        if heading:
            section = heading[1]
        sections[n] = section
        if (section in (None, "2") or heading or line.startswith("RFC ")
                or re.search(r"\[Page \d+\]$", line)):
            lines[n] = ""
    counts = Counter()
    for match in KEYWORD.finditer("\n".join(lines)):
        n = match.string.count("\n", 0, match.start())
        section = sections[n]
        counts[section] += 1
        yield (f"{number}/{section}/{counts[section]:02}", str(n + 1), " ".join(match[0].split()))


def inventory(directory):
    for number, checksum in SOURCES.items():
        path = directory / f"{number}.txt"
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != checksum:
            raise ValueError(f"{path} differs from pinned RFC Editor text")
        yield from occurrences(number, raw.decode())
