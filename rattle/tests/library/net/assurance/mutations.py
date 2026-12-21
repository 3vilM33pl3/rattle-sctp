#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check that specific AnTT proofs reject single-rule SCTP specification changes."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

RATTLE = Path(__file__).resolve().parents[4]


@dataclass(frozen=True)
class Mutation:
    name: str
    section: str  # RFC 9260
    before: str
    after: str
    proofs: tuple[str, ...]
    failure: tuple[str, str] = ("NoProofFound", "grind-goal-fails")

    def apply(self, source):
        if source.count(self.before) != 1 or self.before == self.after:
            raise ValueError(f"{self.name}: expected exactly one edit, check the model")
        return source.replace(self.before, self.after)


# Only change definitions. Leave the lemmas, including their statements, intact.
MODELS = {
    "sctp_association": [
        Mutation("early-cookie-ack", "5.2.5",
                 "eqb s 2 && eqb e 5", "(eqb s 1 || eqb s 2) && eqb e 5",
                 ("established_entry",)),
        Mutation("accept-unauthenticated-cookie", "5.1.5",
                 "(not (eqb e 4) || authenticated)", "true",
                 ("unauthenticated_cookie",)),
        Mutation("skip-shutdown-drain", "9.2",
                 "(cond busy s", "(cond false s",
                 ("graceful_close", "drain_before_send")),
    ],
    "sctp_transport": [
        Mutation("ignore-congestion-window", "6.1",
                 " && leb (extent n) cwnd", "",
                 ("no_overbook",)),
        Mutation("uncapped-backoff", "6.3.3",
                 "min 60000 (old * 2)", "old * 2",
                 ("bounded_backoff",)),
    ],
    "sctp_delivery": [
        Mutation("offset-tsn-distance", "1.6",
                 "tsn + 2 ^ 32 - next", "tsn + 2 ^ 32 - next + 1",
                 ("lift_distance",), ("TacticRefused", "omega-goal-does-not-follow")),
    ],
    "sctp_path": [
        Mutation("use-unconfirmed-path", "5.4",
                 "available s = s.0 && not s.1", "available s = not s.1",
                 ("no_unconfirmed_data",)),
        Mutation("late-path-failure", "8.2",
                 "leb limit s.2", "ltb limit s.2",
                 ("step_summary",)),
    ],
}


def check_report(report, status, model, mutation=None):
    """An ordinary refusal isn't enough. Require the intended counterexample."""
    verdict = report["verdict"]
    if (report["module"] != model or not report["elaborated_this_run"]
            or report["caught"] or report["stopped"] or any(report["holes"].values())
            or report["trust"]["assumed"] or not report["declarations"]):
        raise ValueError(f"invalid or incomplete report for {model} ({verdict})")
    if mutation and status == 0 and verdict == "accepted":
        raise ValueError("mutation survived")
    expected = (1, "rejected:user") if mutation else (0, "accepted")
    if (status, verdict) != expected:
        raise ValueError(f"expected {expected}, got {(status, verdict)}")

    direct = {}
    for decl in report["declarations"]:
        name = decl["name"]
        errors = decl["errors"]
        if decl["status"] == "admitted" and decl["kernel_checked"] and not errors:
            continue
        if mutation and decl["status"] == "skipped" and decl["depends_on_unadmitted"]:
            if errors and all(e["kind"] == "DependsOnUnadmitted" for e in errors):
                continue  # The failed lemma's dependants do not count as hits.
        if mutation and decl["status"] == "rejected" and len(errors) == 1:
            error = errors[0]
            if (error["kind"], error.get("matter", {}).get("code")) == mutation.failure:
                direct[name] = error["finding"]
                continue
        kinds = [e["kind"] for e in errors]
        raise ValueError(f"unexpected {decl['status']} declaration {name}: {kinds}")
    if mutation and set(direct) != set(mutation.proofs):
        raise ValueError(f"expected failures in {mutation.proofs}, got {list(direct)}")
    return direct


def check_model(checker, model, mutations, verbose):
    crate = RATTLE / "library" / model
    project = json.loads((crate / "antt-project.json").read_text())
    project["mounts"] = {k: str((crate / v).resolve()) for k, v in project["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "antt-project.json").write_text(json.dumps(project))
        shutil.copytree(crate / "specs", root / "specs")
        file = root / "specs/Lib.antt"
        original = file.read_text()
        for case in [None, *mutations]:
            label = f"{model} baseline"
            # Start every negative control from precisely the same accepted input.
            if case:
                label = f"{model} {case.name} (RFC 9260 §{case.section})"
                file.write_text(case.apply(original))
            result = subprocess.run(
                [checker, "report", "--no-cache", "--no-advice", "specs/Lib.antt"],
                cwd=root, stdout=subprocess.PIPE, text=True, timeout=120,
            )
            if result.returncode not in (0, 1):
                raise ValueError(f"{label}: checker error (exit {result.returncode})")
            try:
                failures = check_report(json.loads(result.stdout), result.returncode, model, case)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{label}: {exc}") from exc
            outcome = "rejected by " + ", ".join(failures) if case else "accepted"
            print(f"{label}: {outcome}", flush=True)
            if verbose:
                for name, finding in failures.items():
                    print(f"  {name}: {finding}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--antt", type=Path, default=RATTLE / "build/cargo/release/antt")
    parser.add_argument("--verbose", action="store_true", help="show AnTT counterexamples")
    args = parser.parse_args()
    try:
        for model, mutations in MODELS.items():
            check_model(args.antt.resolve(), model, mutations, args.verbose)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"SCTP proof mutation check failed: {exc}")
    print(f"All {sum(map(len, MODELS.values()))} mutations rejected by the expected proofs")


if __name__ == "__main__":
    main()
