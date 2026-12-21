# SPDX-License-Identifier: Apache-2.0
"""Regression checks for comparisons, including shared and partial failures."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import crosscheck
from differential.compare import EXPECTED, compare


class TableTests(unittest.TestCase):
    def test_require_complete_ordered_table(self):
        rows = [f"{s} {e} {b} {s}" for s, e, b in crosscheck.KEYS]
        with patch("crosscheck.subprocess.check_output", return_value="\n".join(rows)):
            self.assertEqual(len(crosscheck.table("probe")), 4096)
        for bad in [rows[:-1], rows[1:] + rows[:1], rows[:1] + rows[:-1],
                    ["0 0 0 8"] + rows[1:]]:
            with patch("crosscheck.subprocess.check_output", return_value="\n".join(bad)):
                with self.assertRaises(ValueError):
                    crosscheck.table("probe")


class TraceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for name in ("linux", "go", "rust", "rattle"):
            self.write(name, EXPECTED)

    def write(self, name, lines):
        (self.root / f"{name}.out").write_text("\n".join(lines))

    @patch("builtins.print")
    def test_agreement_alone_does_not_pass(self, _):
        compare("clean", self.root)
        for name in ("linux", "go", "rust", "rattle"):
            self.write(name, [*EXPECTED[:2], EXPECTED[2][:-2], "eof"])
        with self.assertRaisesRegex(ValueError, "unexpected record"):
            compare("clean", self.root)

    @patch("builtins.print")
    def test_missing_eof_or_duplicate_record(self, _):
        for trace in [EXPECTED[:-1], [EXPECTED[0], *EXPECTED]]:
            self.write("rust", trace)
            with self.assertRaisesRegex(ValueError, "rust"):
                compare("duplicate", self.root)

    @patch("builtins.print")
    def test_only_report_the_specific_post_accept_difference(self, output):
        for name in ("linux", "rust", "go"):
            self.write(name, ["no-cookie-ack"])
        compare("post-accept", self.root, observe=True)
        self.assertIn("DIFFERENCE", output.call_args.args[0])
        with self.assertRaisesRegex(ValueError, "only Rattle recovered"):
            compare("post-accept", self.root)
        with self.assertRaises(ValueError):
            compare("cookie-loss", self.root, observe=True)
        for name in ("rust", "rattle"):
            self.write(name, EXPECTED if name == "rust" else ["no-cookie-ack"])
            with self.assertRaises(ValueError):
                compare("post-accept", self.root, observe=True)
            self.write(name, ["no-cookie-ack"])


if __name__ == "__main__":
    unittest.main()
