# How to check the SCTP proofs

Suppose the client has sent INIT and the next packet it receives is COOKIE ACK. The packet might have the right checksum and verification tag, but the client has never received a cookie to echo. [RFC 9260 §5.2.5](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.2.5-1) recommends discarding the reply. This implementation stays in COOKIE-WAIT.

The [handshake walkthrough](SCTP_HANDSHAKE.md) explains the original proof. Here we ask three further questions.

1. [If someone introduces a mistake, does the proof catch it?](#deliberately-break-one-rule)
2. [Does another proof assistant reach the same conclusion?](#prove-the-rule-again-in-lean)
3. [Do different receivers deliver the same messages on a real network?](#compare-four-receivers)

## Deliberately break one rule

A **mutation** is a small, intentional change to the code or a mathematical rule. The test succeeds only if the original passes and the change makes the expected check fail. The original files stay intact.

Try accepting COOKIE ACK one step too early. There are two places to make this mistake.

* **Change the implementation.** The [Rattle function `opening`](../library/sctp_association/src/lib.rt#L41-L57) promises to return the state given by the [mathematical rule](../library/sctp_association/specs/Lib.antt#L14-L19). If the function accepts the early reply, it returns ESTABLISHED where the rule says COOKIE-WAIT. The [implementation test](../tests/library/net/assurance/implementation.py) builds a temporary copy of the association library inside the Bazel workspace, edits only the executable guard and checks for state 1 and event 5 in the diagnostic. The Rattle build must reject the changed function's contract.
* **Change the mathematical rule.** The [`established_entry` proof](../library/sctp_association/specs/Lib.antt#L95-L97) says how an endpoint can enter ESTABLISHED. The new rule violates that statement. AnTT can exhibit a counterexample with state 1 (COOKIE-WAIT), event 5 (COOKIE ACK) and no outstanding DATA. The [history proof](../library/sctp_association/specs/Lib.antt#L135-L157) needs this lemma, so it can no longer be checked either. A skipped dependent proof does not count as a separate catch.

The [AnTT runner](../tests/library/net/assurance/mutations.py) checks an unchanged copy of each model, then starts each mutation from the original definition and keeps the theorem statements fixed. It disables the proof cache and inspects AnTT's structured report. A mutation that slips through, a syntax error, a timeout or a different failing lemma makes the test fail.

| Single change to the model | Proof expected to catch it | RFC 9260 |
|---|---|---|
| Accept COOKIE ACK in COOKIE-WAIT | [`established_entry`](../library/sctp_association/specs/Lib.antt#L95) | [§5.2.5, unexpected ACK](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.2.5-1) |
| Ignore a negative cookie authentication result | [`unauthenticated_cookie`](../library/sctp_association/specs/Lib.antt#L68) | [§5.1.5, step 2](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.5-2.2.1) |
| Let shutdown advance while DATA is outstanding | [`graceful_close`](../library/sctp_association/specs/Lib.antt#L82) and [`drain_before_send`](../library/sctp_association/specs/Lib.antt#L170) | [§9.2, draining DATA](https://www.rfc-editor.org/rfc/rfc9260.html#section-9.2-3) |
| Ignore the congestion window when deciding what fits | [`no_overbook`](../library/sctp_transport/specs/Lib.antt#L33) | [§6.1, rule B](https://www.rfc-editor.org/rfc/rfc9260.html#section-6.1-4.2.1) |
| Double the retransmission timeout without applying the selected 60-second cap | [`bounded_backoff`](../library/sctp_transport/specs/Lib.antt#L41) | [§6.3.3, rule E2](https://www.rfc-editor.org/rfc/rfc9260.html#section-6.3.3-2.2.1) and [§16, recommended maximum](https://www.rfc-editor.org/rfc/rfc9260.html#section-16-2.5) |
| Add one to the distance between transmission sequence numbers (TSNs) | [`lift_distance`](../library/sctp_delivery/specs/Lib.antt#L82) | [§1.6, wraparound](https://www.rfc-editor.org/rfc/rfc9260.html#section-1.6-2) |
| Allow DATA on an unconfirmed path | [`no_unconfirmed_data`](../library/sctp_path/specs/Lib.antt#L94) | [§5.4, path verification](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.4-9) |
| Wait one extra expiry before marking a path inactive | [`step_summary`](../library/sctp_path/specs/Lib.antt#L70) | [§8.2, path error count](https://www.rfc-editor.org/rfc/rfc9260.html#section-8.2-2) |

These tests cover specific mistakes. Some checks enforce a local choice allowed by the standard, such as the timeout cap. Detecting all eight changes gives no percentage estimate of overall protocol correctness.

## Prove the rule again in Lean

[Lean 4](../tests/library/net/assurance/lean/Association.lean) uses named states and events. Its hand-written [`step`](../tests/library/net/assurance/lean/Association.lean#L21-L46) matches on the event first. The original [AnTT model](../library/sctp_association/specs/Lib.antt#L14-L39) branches on numeric states. Lean checks its own arguments using its own kernel. It never imports an AnTT proof.

| Lean result | What it establishes | RFC 9260 |
|---|---|---|
| [`earlyAck`](../tests/library/net/assurance/lean/Association.lean#L49) | An early ACK leaves the opener waiting for INIT ACK. | [§5.2.5](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.2.5-1) |
| [`retry`](../tests/library/net/assurance/lean/Association.lean#L52) | A timeout by itself leaves the phase unchanged. Giving up is a separate event. | [§5.1.4, cookie timer](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.4-2) |
| [`drainBeforeClose`](../tests/library/net/assurance/lean/Association.lean#L55) | With DATA outstanding, only ABORT or giving up can take a live association to CLOSED. | [§9.2](https://www.rfc-editor.org/rfc/rfc9260.html#section-9.2-16) |
| [`preserve`, `invariant` and `establishedRequiresHandshake`](../tests/library/net/assurance/lean/Association.lean#L74-L99) | Every finite history from CLOSED that ends in ESTABLISHED contains evidence of a handshake. | [§4](https://www.rfc-editor.org/rfc/rfc9260.html#section-4), [§5.1](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-1) |
| [`activeOpen` and `passiveOpen`](../tests/library/net/assurance/lean/Association.lean#L103-L106) | Both roles can actually reach ESTABLISHED. Otherwise, a machine that always stays closed could satisfy the previous claim. | [§5.1, step D](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-2.4.1) and [step E](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-2.5.1) |

The history proof starts with an empty list. Each event must preserve the evidence already collected or add the evidence the new state needs. In chronological order the opener needs OPEN, INIT ACK and COOKIE ACK. Other events may intervene. A validated COOKIE ECHO is the alternative for a responder. Lean stores the newest event first, so the list in [`handshake`](../tests/library/net/assurance/lean/Association.lean#L61) reads backwards.

This is induction over histories of **any finite length**. The proof assumes the events have already been validated. It cannot authenticate a packet or identify which connection attempt supplied an earlier event. Lean checks that the [seven named results have no transitive axiom dependencies](../tests/library/net/assurance/lean/Association.lean#L108-L130), which also checks the helper they use.

### Compare the models with the compiled implementation

The [comparison script](../tests/library/net/assurance/crosscheck.py) asks Lean to emit one row per decision. There are eight valid states, 256 possible internal event bytes (including unknown events) and two values for whether DATA remains outstanding. That gives **4,096 rows**. The numbers represent [internal events](../library/sctp_association/src/lib.rt#L11-L34), distinct from SCTP chunk types on the wire.

For example, `1 5 0 1` reads “in state 1, given event 5 and no outstanding DATA, return state 1”. AnTT checks a generated equality for each row by computing its own answer. The [compiled probe](../tests/library/net/assurance/transitions/src/main.rt) calls the same [`transition` function](../library/sctp_association/src/lib.rt#L93-L104) used by the endpoint. The runner compares its output row by row. Missing, duplicate or out-of-order inputs fail the comparison.

This covers the entire stated **one-step** input domain. The comparison relies on the event encoding, the runners and both toolchains. It does not formally connect the two proof kernels or rule out a shared misreading of the RFC. The [Rattle threat model](THREAT_MODEL.md) still applies.

## Compare four receivers

A proof about an event such as VALID_COOKIE_ECHO starts after someone has parsed and checked the bytes. A differential test compares what applications actually observe when the same scenario runs against different receivers.

The [Rattle sender](../tests/library/net/assurance/differential/src/main.rt) opens an association over [UDP encapsulation (RFC 6951 §5.1)](https://www.rfc-editor.org/rfc/rfc6951.html#section-5.1). The [runner](../tests/library/net/assurance/differential/run.sh) starts a new association in an isolated Linux network namespace on loopback for each receiver and scenario.

* [Rattle](../tests/library/net/assurance/differential/src/main.rt) receives through the user-space engine.
* [Rust](../tests/library/net/assurance/differential/peer.rs) and [Go](../tests/library/net/assurance/differential/peer.go) receive through the SCTP APIs in the two language forks.
* [C](../tests/library/net/assurance/differential/linux.c) calls the Linux socket interface directly. This gives a reference for checking what the language bindings report.

**Four receivers exercise two protocol stacks.** Rust, Go and C all use Linux SCTP. Agreement between them can catch binding errors such as reversed bytes in a payload protocol identifier (PPID), but they can share a kernel bug.

| Scenario | What the sender does | RFC 9260 |
|---|---|---|
| `clean` | Deliver the normal exchange without injecting a fault. | [§5.1, opening](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-1) |
| `cookie-loss` | Drop the first COOKIE ACK. The Linux, Rust and Go receivers wait to call `accept` during the retry. The Rattle receiver has no separate `accept` step. | [§5.1.4, retry](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.4-2) |
| `duplicate` | Send the first fragment of the last message twice. | [§6.2, duplicate DATA](https://www.rfc-editor.org/rfc/rfc9260.html#section-6.2-10) |
| `reordered` | Send the second fragment before the first. | [§6.9, reassembly](https://www.rfc-editor.org/rfc/rfc9260.html#section-6.9-9) |
| `fragment-loss` | Drop the first fragment and check that the same TSN returns with identical bytes. | [§6.3.3, retransmission](https://www.rfc-editor.org/rfc/rfc9260.html#section-6.3.3) |
| `shutdown-loss` | Drop the first SHUTDOWN and wait for recovery. | [§9.2, shutdown timer](https://www.rfc-editor.org/rfc/rfc9260.html#section-9.2-4) |

Every run must deliver the following three records, then report an orderly end of the association. The sender requests [shutdown with DATA still outstanding](https://www.rfc-editor.org/rfc/rfc9260.html#section-9.2-2) for the final message.

| Payload | Stream | Stream sequence number | PPID bytes |
|---|---|---|---|
| `first` | 1 | 0 | `01 02 03 04` |
| `unordered` | 0 | Ignored | `89 ab cd ef` |
| 4,097 bytes, byte *i* equals *i* modulo 251, starting at zero | 1 | 1 | `10 20 30 40` |

The [comparator](../tests/library/net/assurance/differential/compare.py) checks the traces against each other **and** this expected sequence. If all peers returned the same corrupted payload, the comparison would still fail. It checks message boundaries, payload bytes, stream numbers, ordered sequence numbers, PPIDs and end of file. It represents [unordered delivery](https://www.rfc-editor.org/rfc/rfc9260.html#section-6.6-7) with a sequence number of `-1` in the trace only. See [RFC 6458 §5.3.5](https://www.rfc-editor.org/rfc/rfc6458.html#section-5.3.5) for the socket metadata.

The sender waits for each preceding message to be acknowledged. This gives the unordered record a predictable place in this test. SCTP does not guarantee a total order across streams. The tests compare application results under selected faults. They do not require identical packet bytes across associations, measure timing conformance or cover every loss pattern.

### A lost COOKIE ACK after accept

A seventh scenario changes just when the Linux application accepts the connection. In the normal `cookie-loss` test the sender receives the replacement COOKIE ACK before the application calls `accept()`. In `post-accept`, the [driver](../tests/library/net/assurance/differential/scenario.py) waits for the application to confirm that `accept()` has returned before allowing the sender to retry. The Rattle receiver reports reaching ESTABLISHED in place of an accept call.

On Linux `7.3.6-17-omarchy` all four receivers completed the first six scenarios. In the seventh, Rattle completed the exchange. With each Linux-backed receiver the sender remained in COOKIE-ECHOED after sending at least two retries and waiting at least 4.5 seconds from the start. The receiving process was still running. This is a bounded observation on this kernel with UDP encapsulation. It does not identify the cause or establish that other kernels behave the same way.

[Section 5.2.4, case D](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.2.4-8.4.1) recommends acknowledging a duplicate COOKIE ECHO when both tags match. The earlier handshake theorem concerns the evidence required to enter ESTABLISHED. It says nothing about how quickly a peer will answer a retransmission.

The standard run prints `DIFFERENCE` for this specific split and leaves it visible without failing the other checks. Complete recovery by all four passes. A process failure, test timeout, corrupted record, failure of Rattle to recover or disagreement among the three Linux receivers fails the run. For a strict check that also fails on the observed difference, run the following from `rattle/` after setting up the tools below.

```sh
d=tests/library/net/assurance/differential
bazel build --define checked=off "//$d"
"$d/run.sh" --post-accept "bazel-bin/$d/differential" \
  ../../rust-sctp/build/host/stage1 ../../go-sctp
```

## Run the checks

Start in `rattle/` on x86-64 Linux after [bootstrapping Rattle](SCTP.md#bootstrap-from-scratch). Use Python 3.10 or later and [Elan](https://github.com/leanprover/elan) with the [pinned Lean version](../tests/library/net/assurance/lean/lean-toolchain). Lean needs only its own distribution.

```sh
export PATH="$PWD/build/bin:$PATH"
dir=tests/library/net/assurance
elan toolchain install "$(cat "$dir/lean/lean-toolchain")"
"$dir/run.sh"
```

This runs the proof checks and the compiled comparison without external SCTP peers. To investigate one part at a time, run the following commands separately.

```sh
# Print the solver's counterexamples for the eight AnTT model changes.
python3 "$dir/mutations.py" --verbose

# Mutate only the Rattle code with the mathematical rule unchanged.
python3 "$dir/implementation.py"

# Check Lean alone and print its table.
"$dir/lean/run.sh"

# Ask AnTT to check Lean's table. Add the executable for the three-way check.
python3 "$dir/crosscheck.py"
bazel build --define checked=off "//$dir/transitions"
python3 "$dir/crosscheck.py" --binary "bazel-bin/$dir/transitions/transitions"
```

To include the 24 main receiver runs and the four post-accept observations, supply both the [rust-sctp](https://github.com/3vilM33pl3/rust-sctp) stage-1 compiler and [go-sctp](https://github.com/3vilM33pl3/go-sctp) toolchain. The examples assume sibling checkouts. This also requires a C compiler, Linux SCTP headers, kernel SCTP with UDP encapsulation, `ip`, `timeout` and permission to create user and network namespaces with `unshare`. The test sets the kernel's UDP port inside the temporary namespace only.

```sh
"$dir/run.sh" --rust-stage1 ../../rust-sctp/build/host/stage1 --go-root ../../go-sctp
```

Alternatively, include these checks in the [existing SCTP suite](../tests/library/net/check-sctp.sh). The separate [two-link](SCTP_ENGINE.md#test-failover-on-two-isolated-links) and [NAT](SCTP_MOBILITY.md#test-rebinding-through-linux-nat) fixtures still use their own flags.

```sh
tests/library/net/check-sctp.sh --assurance \
  --rust-stage1 ../../rust-sctp/build/host/stage1 --go-root ../../go-sctp
```

### What runs on GitHub

The [SCTP workflow](../../.github/workflows/sctp-coverage.yml) runs the comparison and mutation runner tests, checks the eight mathematical mutations and compares Lean with AnTT. The compiled comparison, implementation mutation and network exchanges need the bootstrapped Rattle toolchain or local peer setup described above. They run through the local scripts.
