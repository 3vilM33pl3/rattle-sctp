# SPDX-License-Identifier: Apache-2.0
"""Mutate temporary data, leaving the checkout and its proof files intact."""

import tempfile
import unittest
from pathlib import Path

import check
from inventory import occurrences


class Coverage(unittest.TestCase):
    def setUp(self):
        self.rows = check.read_matrix(check.MATRIX.read_text())

    def test_parser_handles_legacy_pagination_and_negative_keywords(self):
        text = ("   3.1.  MUST ignore table of contents\n"
                "2.  Conventions\n   MUST, MAY\n"
                "3.2 No final dot\n   MUST\nSmith    [Page 2]\n\f\n"
                "RFC 123\n    NOT and SHOULD NOT and MAY\n3.3.  Section\n    OPTIONAL")
        self.assertEqual(list(occurrences(123, text)), [
            ("123/3.2/01", "5", "MUST NOT"), ("123/3.2/02", "9", "SHOULD NOT"),
            ("123/3.2/03", "9", "MAY"), ("123/3.3/01", "11", "OPTIONAL"),
        ])

    def test_catalogue_requires_live_evidence(self):
        text = check.GUIDE.read_text()
        self.assertGreater(check.check_catalogue(text), 0)
        row = next(line for line in text.splitlines() if "[`cookie_binding`]" in line)
        for replacement, message in [
                ("", "missing catalogue entry"),
                (row.replace("#L", "#L9999"), "stale catalogue link"),
                (row.replace("https:", "absent:"), "RFC anchor")]:
            with self.assertRaisesRegex(ValueError, message):
                check.check_catalogue(text.replace(row, replacement))

    def test_index_and_duplicate_id(self):
        check.check_index(self.rows)
        self.rows.pop("9260/6.3.1/04")
        with self.assertRaisesRegex(ValueError, "index differs"):
            check.check_index(self.rows)
        text = check.MATRIX.read_text()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check.read_matrix(text + text.splitlines()[1])

    def test_new_row_cannot_compensate_for_regression(self):
        key = "9260/6.3.1/04"
        old = {key: self.rows[key]}
        for change in [dict(status="unmapped"), dict(proof=""), dict(keyword="MAY")]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, key):
                check.compare(old, {**self.rows, key: {**old[key], **change}})
        with self.assertRaisesRegex(ValueError, "removed"):
            check.compare(old, {})

    def test_auth_address_and_rebinding_evidence_is_live(self):
        for key, test_name in [
            ("4895/6.2/07", "independent_asconf_vector"),
            ("4895/6.3/01", "reject_unprotected_modified_and_extra_chunks_even_with_fresh_crc"),
            ("5061/5.1/14", "dynamic_addresses"),
            ("5061/5.2/01", "asconf_sequence_and_correlation"),
            ("5061/6/04", "asconf_without_auth_cannot_complete_a_handshake"),
            ("6951/5.4/01", "port_rebinding"),
            ("9260/6.4.1/02", "main"),
        ]:
            with self.subTest(key=key):
                row = self.rows[key]
                self.assertTrue(row["test"].endswith("#" + test_name))
                check.check_evidence({key: row})
                with self.assertRaisesRegex(ValueError, "index differs"):
                    check.check_index({k: v for k, v in self.rows.items() if k != key})

    def test_mobility_and_lifecycle_proof_links_cannot_disappear(self):
        for key in ("5061/5.2/01", "5061/5.3/23", "6951/5.4/01", "9260/9.2/26"):
            with self.subTest(key=key):
                row = self.rows[key]
                self.assertTrue(row["proof"])
                check.check_ref("proof", row["proof"], check.ROOT)
                with self.assertRaisesRegex(ValueError, "proof link removed"):
                    check.compare({key: row}, {key: {**row, "proof": ""}})

    def test_unverified_upgrades_and_orphans(self):
        r = self.rows["9260/6.3.1/04"]
        for change in [dict(implementation=""), dict(test=""), dict(scope=""),
                       dict(status="unmapped"), dict(status="covered", proof="")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                check.check_evidence({"mutant": {**r, **change}})

    def test_udp_case_must_run_from_main(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = "tests/library/net/sctp_engine_udp.rt"
            source = root / "rattle" / fixture
            source.parent.mkdir(parents=True)
            source.write_text("fn recovery(mixed: bool) {}\nfn idle() {}\n"
                              "fn main() {\n    // idle();\n    recovery(true);\n}\n"
                              "fn unused() {\n    idle();\n}\n")
            check.check_ref("test", fixture + "#main", root)
            check.check_ref("test", fixture + "#recovery", root)
            for name in ("idle", "missing"):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "unresolved"):
                    check.check_ref("test", fixture + "#" + name, root)

    def test_only_the_link_fixture_entry_point_is_a_test(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "rattle" / check.LINKS_FIXTURE
            fixture.parent.mkdir(parents=True)
            fixture.write_text("fn client() {}\nfn main() {}\n")
            check.check_ref("test", check.LINKS_FIXTURE + "#main", root)
            for kind, symbol in [("test", "client"), ("implementation", "main"), ("proof", "main")]:
                with self.subTest(kind=kind), self.assertRaises(ValueError):
                    check.check_ref(kind, check.LINKS_FIXTURE + "#" + symbol, root)
            fixture.write_text("// fn main() {}\n")
            with self.assertRaisesRegex(ValueError, "unresolved"):
                check.check_ref("test", check.LINKS_FIXTURE + "#main", root)

    def test_lost_symbols_and_wrong_evidence_kinds(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lib = root / "rattle/library/sctp"
            (lib / "src").mkdir(parents=True)
            (lib / "specs").mkdir()
            source = lib / "src/lib.rt"
            source.write_text("pub fn sample()\n    ensures cap { A }\n{\n}\n"
                              "fn other()\n    ensures karn { A }\n{\n}\n"
                              "// #[test]\nfn example() {}\n")
            (lib / "specs/Lib.antt").write_text("abbrev pub rule : Bool\nrule = true\n")
            check.check_ref("proof", "library/sctp/src/lib.rt#sample:cap", root)
            for kind, ref in [
                ("proof", "library/sctp/src/lib.rt#sample:karn"),
                ("implementation", "library/sctp/src/lib.rt#gone"),
                ("test", "library/sctp/src/lib.rt#example"),
                ("proof", "library/sctp/specs/Lib.antt#rule"),
                ("implementation", "../outside.rt#sample"),
            ]:
                with self.subTest(ref=ref), self.assertRaises(ValueError):
                    check.check_ref(kind, ref, root)


if __name__ == "__main__":
    unittest.main()
