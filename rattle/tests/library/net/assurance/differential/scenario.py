#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Coordinate the two processes inside an isolated network namespace."""

from contextlib import contextmanager
from pathlib import Path
import subprocess
import sys


@contextmanager
def peer(*command):
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.kill()


def go(proc):
    print("go", file=proc.stdin, flush=True)


def expect(proc, wanted):
    got = proc.stdout.readline().strip()
    if got != wanted:
        raise RuntimeError(f"{proc.args}: expected {wanted!r}, got {got!r}")


def exchange(directory, name, scenario):
    with peer(directory / name, "receive") as receiver:
        expect(receiver, "ready")
        # Linux may handle a repeated COOKIE ECHO differently after accept.
        # Synchronise with both applications instead of racing the timer.
        if scenario != "cookie-loss" and name != "rattle":
            go(receiver)
        with peer(directory / "rattle", scenario) as sender:
            if scenario == "post-accept":
                expect(receiver, "accepted")
                go(sender)
            outcome = sender.stdout.readline().strip()
            if outcome == "no-cookie-ack" and scenario == "post-accept" and sender.wait() == 0:
                if receiver.poll() is not None:
                    raise RuntimeError(f"{name}: receiver exited during COOKIE ECHO retries")
                return outcome + "\n"
            if outcome != "established":
                raise RuntimeError(f"{name}/{scenario}: sender reported {outcome!r}")
            if scenario == "cookie-loss" and name != "rattle":
                go(receiver)
            if scenario != "post-accept":
                expect(receiver, "accepted")
            go(sender)
            trace = receiver.stdout.read()
            if sender.wait() or receiver.wait():
                raise RuntimeError(f"{name}/{scenario}: endpoint failed")
            return trace


if __name__ == "__main__":
    print(exchange(Path(sys.argv[1]), sys.argv[2], sys.argv[3]), end="")
