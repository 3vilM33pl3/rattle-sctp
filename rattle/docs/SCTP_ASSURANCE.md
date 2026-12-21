# How to check the SCTP proofs

Suppose the client has sent INIT and the next packet it receives is COOKIE ACK. The packet might have the right checksum and verification tag, but the client has never received a cookie to echo. [RFC 9260 §5.2.5](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.2.5-1) recommends discarding the reply. This implementation stays in COOKIE-WAIT.

The [handshake walkthrough](SCTP_HANDSHAKE.md) explains the original proof. Here we ask three further questions.

1. [If someone introduces a mistake, does the proof catch it?](#deliberately-break-one-rule)
2. [Does another proof assistant reach the same conclusion?](#prove-the-rule-again-in-lean)
3. [Do different receivers deliver the same messages on a real network?](#compare-four-receivers)

## Deliberately break one rule

A **mutation** is a small, intentional change to the code or a mathematical rule. The test succeeds only if the original passes and the change makes the expected check fail. The original files stay intact.

Try accepting COOKIE ACK one step too early. There are two places to make this mistake.

* **Change the implementation.** The [Rattle function `opening`](../library/sctp_association/src/lib.rt#L41-L57) promises to return the state given by the [mathematical rule](../library/sctp_association/specs/Lib.antt#L14-L19). If the function accepts the early reply, it returns ESTABLISHED where the rule says COOKIE-WAIT. The Rattle build must reject the changed function's contract.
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
