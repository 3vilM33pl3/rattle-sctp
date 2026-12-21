#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""RFC 9260 §5.2.5. Ensure the contract catches a bug in executable Rattle."""

from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
RATTLE = HERE.parents[3]
ORIGINAL = "if state == COOKIE_ECHOED && event == COOKIE_ACK {"
EARLY = "if (state == COOKIE_WAIT || state == COOKIE_ECHOED) && event == COOKIE_ACK {"


def main():
    # Bazel needs a package under the workspace, with the original crate name
    # so proof imports resolve. Do not touch the actual library or its tests.
    with tempfile.TemporaryDirectory(dir=HERE, prefix="negative_") as tmp:
        package = Path(tmp)
        shutil.copytree(RATTLE / "library/sctp_association", package, dirs_exist_ok=True)
        cmd = ["bazel", "build", "--define", "checked=off", "--nokeep_going",
               "--show_result=0", f"//{package.relative_to(RATTLE)}:sctp_association"]
        subprocess.run(cmd, cwd=RATTLE, check=True, timeout=600)
        source = package / "src/lib.rt"
        text = source.read_text()
        if text.count(ORIGINAL) != 1:
            raise SystemExit("Expected one COOKIE ACK guard in opening")
        source.write_text(text.replace(ORIGINAL, EARLY))
        run = subprocess.run(cmd, cwd=RATTLE, text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=180)
        if run.returncode == 0:
            raise SystemExit("Early COOKIE ACK implementation survived verification")
        witness = ("opening-ensures-as-written", "The hypotheses hold, and the goal fails",
                   "`known.args.state` = `1`", "`known.args.event` = `5`", "found 1 error")
        if run.returncode != 1 or not all(piece in run.stdout for piece in witness):
            raise SystemExit(f"Unexpected failure in mutated Rattle build:\n{run.stdout}")
        print("Rattle rejected early COOKIE ACK in opening (state 1, event 5)")


if __name__ == "__main__":
    main()
