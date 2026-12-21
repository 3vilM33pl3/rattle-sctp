# SPDX-License-Identifier: Apache-2.0
"""Failure modes a mutation run must never count as successful detections."""

import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import mutations

MODEL = "sctp_association"
EARLY = mutations.MODELS[MODEL][0]


def report(accepted):
    declaration = {
        "name": "established_entry",
        "status": "admitted" if accepted else "rejected",
        "kernel_checked": accepted,
        "errors": [] if accepted else [{
            "kind": "NoProofFound", "matter": {"code": "grind-goal-fails"},
            "finding": "example counterexample",
        }],
    }
    return {
        "module": MODEL, "elaborated_this_run": True, "caught": [], "stopped": None,
        "holes": {"declarations": 0, "goals": 0}, "trust": {"assumed": []},
        "declarations": [declaration], "verdict": "accepted" if accepted else "rejected:user",
    }


class Mutations(unittest.TestCase):
    def test_edit_is_unique(self):
        for source in ["", EARLY.before * 2]:
            with self.assertRaisesRegex(ValueError, "exactly one"):
                EARLY.apply(source)

    def test_survivor(self):
        with self.assertRaisesRegex(ValueError, "survived"):
            mutations.check_report(report(True), 0, MODEL, EARLY)

    def test_wrong_lemma_or_error(self):
        for name, kind, code in [
            ("unrelated", "NoProofFound", "grind-goal-fails"),
            ("established_entry", "Parse", "typo"),
            ("established_entry", "NoProofFound", "grind-not-looked-into"),
        ]:
            result = report(False)
            decl = result["declarations"][0]
            decl["name"] = name
            decl["errors"][0].update(kind=kind, matter={"code": code})
            with self.subTest(name=name, kind=kind, code=code), self.assertRaises(ValueError):
                mutations.check_report(result, 1, MODEL, EARLY)

    def test_each_mutation_starts_from_the_control(self):
        original = mutations.RATTLE / "library" / MODEL / "specs/Lib.antt"
        source = original.read_text()
        cases = mutations.MODELS[MODEL][:2]
        seen = []

        def checker(cmd, *, cwd, **kwargs):
            self.assertIn("--no-cache", cmd)
            self.assertTrue(kwargs["timeout"] > 0)
            self.assertNotEqual((cwd / "specs/Lib.antt").resolve(), original)
            seen.append((cwd / "specs/Lib.antt").read_text())
            baseline = len(seen) == 1
            result = report(baseline)
            if not baseline:
                result["declarations"][0]["name"] = cases[len(seen) - 2].proofs[0]
            return subprocess.CompletedProcess(cmd, int(not baseline), json.dumps(result))

        with patch("subprocess.run", checker), patch("builtins.print"):
            mutations.check_model(Path("antt"), MODEL, cases, False)
        self.assertEqual(seen, [source] + [case.apply(source) for case in cases])

    def test_bad_baseline_stops_before_first_edit(self):
        result = subprocess.CompletedProcess([], 1, json.dumps(report(False)))
        with patch("subprocess.run", return_value=result) as run, self.assertRaises(ValueError):
            mutations.check_model(Path("antt"), MODEL, [EARLY], False)
        run.assert_called_once()

    def test_checker_errors_after_good_baseline(self):
        baseline = subprocess.CompletedProcess([], 0, json.dumps(report(True)))
        for failure, exc in [
            (subprocess.TimeoutExpired([], 120), subprocess.TimeoutExpired),
            (subprocess.CompletedProcess([], 3, json.dumps(report(False))), ValueError),
            (subprocess.CompletedProcess([], 1, "syntax error"), ValueError),
        ]:
            with self.subTest(failure=failure), patch("builtins.print"), \
                    patch("subprocess.run", side_effect=[baseline, failure]), self.assertRaises(exc):
                mutations.check_model(Path("antt"), MODEL, [EARLY], False)


if __name__ == "__main__":
    unittest.main()
