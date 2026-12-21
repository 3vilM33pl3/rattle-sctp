# How a proof works, from the SCTP handshake to the code

**Could an early COOKIE ACK convince the opener that it is connected?** Imagine opening a connection, sending the first packet and immediately receiving the last reply. Even if the reply carries the right identifying number, this implementation keeps waiting. [RFC 9260 §5.2.5](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.2.5-1) recommends silently discarding that early reply. [§5.1, step E](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-2.5.1) says when to accept it. We can follow that decision from the written rule to an executable function and a proof that covers arbitrary finite histories.

An RFC is a written standard. A person still has to decide which sentence to model, translate it into a precise rule and review whether the rule captures the intent. Rattle checks that a function keeps its written promises, called **contracts**. AnTT, the proof assistant, also lets us prove consequences of the rules, such as which events must have happened earlier. A test can then send real packet bytes through the surrounding code. Each step answers a different question.

## Follow four packets between two endpoints

SCTP calls a connection an **association**. Each endpoint keeps its own state. A **chunk** is a typed message inside an SCTP packet. In this example each packet carries one chunk. A starts the association and Z answers, as in the [RFC's example](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-1).

```text
A (opener)                                          Z (responder)
CLOSED                                              CLOSED
COOKIE-WAIT      ----------- INIT ---------------->
                 <---------- INIT ACK + cookie ---- CLOSED
COOKIE-ECHOED    ----------- COOKIE ECHO --------->
                 <---------- COOKIE ACK ----------- ESTABLISHED
ESTABLISHED
```

Read the diagram downwards. The cookie is a small package of setup information made by Z. A returns it unchanged. This lets Z wait to allocate association state until the cookie comes back and passes Z's checks. There is a brief interval when Z considers the connection established and A is still waiting. Losing the last packet can prolong that interval.

| RFC 9260 §5.1 | What the endpoint does | Where to look in the engine |
|---|---|---|
| [A. Start](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-2.1.1) | A's application asks to connect. A enters COOKIE-WAIT and sends INIT. | [`open`](../library/sctp_engine/src/handshake.rt#L25-L35) submits the local OPEN event. [`track`](../library/sctp_engine/src/lib.rt#L165-L179) saves the chunk for retry. |
| [B. Return a cookie](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-2.2.2) and [retain no new association state](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-2.2.3) | Z replies with INIT ACK and stays CLOSED. | [`on_init`](../library/sctp_engine/src/handshake.rt#L52-L90) builds the cookie from the offer and endpoint settings, adds an authentication code and queues the reply. |
| [C. Echo the cookie](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-2.3.1) | A accepts INIT ACK in COOKIE-WAIT, enters COOKIE-ECHOED and sends COOKIE ECHO. | [`on_init_ack`](../library/sctp_engine/src/handshake.rt#L92-L106) submits INIT_ACK and tracks the returned cookie. |
| [D. Accept the echo](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-2.4.1) | Z validates the cookie, enters ESTABLISHED and returns COOKIE ACK. | [`on_cookie`](../library/sctp_engine/src/handshake.rt#L108-L150) checks the fields and submits VALID_COOKIE_ECHO. |
| [E. Finish](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-2.5.1) | A receives COOKIE ACK in COOKIE-ECHOED and enters ESTABLISHED. | [`input`](../library/sctp_engine/src/input.rt#L59-L68) passes the event to the state machine and clears the pending retry. |

## Zoom in on that last reply

Start with the [test pair](../library/sctp_engine/src/tests.rt#L7-L11). A chose 11 as its **verification tag** and Z chose 22. These numbers help associate packets with the right connection. The [initial packet header has tag zero](https://www.rfc-editor.org/rfc/rfc9260.html#section-8.5.1-1.2.1.1). A advertises 11 inside INIT. Z's COOKIE ACK should therefore carry [A's tag, 11](https://www.rfc-editor.org/rfc/rfc9260.html#section-8.5-3). A correct tag alone says nothing about the order of earlier replies.

1. [`Endpoint::input`](../library/sctp_engine/src/input.rt#L41-L68) asks [`validate`](../library/sctp_engine/src/packet.rt#L57-L90) to check the ports, checksum and chunk layout. It uses [`dispatch`](../library/sctp_association/src/lib.rt#L253-L264) to check the tag and handles chunk type 11 only in COOKIE-ECHOED. An early COOKIE ACK stops here.
2. [`Machine::network`](../library/sctp_association/src/lib.rt#L215-L229) also protects the state if a caller submits that event early. It calls [`receive`](../library/sctp_association/src/lib.rt#L129-L146), which checks that the event can come from the network, checks the tag and requires a positive authentication result for a cookie echo. Rejection leaves the state unchanged.
3. For an accepted event, [`transition`](../library/sctp_association/src/lib.rt#L92-L104) selects [`opening`](../library/sctp_association/src/lib.rt#L40-L57) while the association is starting. The branch for COOKIE ACK reads

   ```rattle
   if state == COOKIE_ECHOED && event == COOKIE_ACK {
       return ESTABLISHED;
   }
   ```

   In COOKIE-WAIT the first comparison fails. The function falls through and returns its original state. In COOKIE-ECHOED both comparisons succeed.

The wire chunk type, tag and [internal codes](../library/sctp_association/src/lib.rt#L11-L34) have separate meanings. In this example 11 happens to be both the wire type of COOKIE ACK and A's tag. The event the proof sees is **5**. COOKIE-WAIT, COOKIE-ECHOED and ESTABLISHED are states **1, 2 and 3** respectively.

## What obliges the code to follow the rule?

Look at [the contract above `transition`](../library/sctp_association/src/lib.rt#L93-L94).

```text
ensures { result ≡ specs.step state event outstanding }
```

Read this as “For every input, the returned state equals the answer given by the mathematical rule `step`.” The last input says whether data is still outstanding. It matters for shutdown and has no effect on the opening decision. Follow [`step`](../library/sctp_association/specs/Lib.antt#L36-L39) to [the mathematical `opening` rule](../library/sctp_association/specs/Lib.antt#L14-L19). Its last line tests whether the old state equals 2 and the event equals 5. It chooses 3 if both hold and keeps the old state otherwise.

Rattle turns the compiled intermediate form of each function into things that must be proved. For example, in the branch above the checker can use both successful comparisons to establish that returning 3 agrees with the rule. It must also justify every other return path. The [`opening` contract](../library/sctp_association/src/lib.rt#L41-L42) gives `transition` a fact it can reuse without repeating that reasoning. The [proof configuration](../library/sctp_association/proofs/Lib.antt#L5-L6) uses automation to discharge such obligations. The [toolchain's trust assumptions](THREAT_MODEL.md) include the translation from source into that intermediate form.

**Try a change on paper.** Suppose the code accepted COOKIE ACK in state 1. On input `(1, 5, false)` it would return 3 where the mathematical rule returns 1. This single counterexample makes the contract impossible to prove. Suppose someone also changed the rule to match. We need a second check independent of the table. That is where the history proof helps.

**Try it with the checker.** The [mutation tests](SCTP_ASSURANCE.md#deliberately-break-one-rule) introduce this error in separate copies of the implementation and the mathematical model. With only the implementation changed, the contract fails. With the model changed, AnTT finds the same state and event in the proof of `established_entry`. The [Lean 4 proof](SCTP_ASSURANCE.md#prove-the-rule-again-in-lean) checks the handshake history independently.

## Proving that earlier events really occurred

A **trace** is a list of events for one endpoint. Here are the first six events in the executable [`chronological_history` test](../library/sctp_association/src/tests.rt#L84-L97), read from left to right. Every outstanding-data flag is false.

| Event | OPEN | TIMEOUT | COOKIE ACK | INIT ACK | TIMEOUT | COOKIE ACK |
|---|---|---|---|---|---|---|
| Internal code | 1 | 12 | 5 | 3 | 12 | 5 |
| State afterwards | WAIT | WAIT | WAIT | ECHOED | ECHOED | ESTABLISHED |

At the third event the reply is too early. By the sixth we can point to positions **1, 4 and 6** as evidence, or a *witness*, of the right order. The responder has different evidence. For Z a single validated COOKIE ECHO is enough. The [`Handshake` definition](../library/sctp_association/specs/Lib.antt#L112-L123) searches for either event 4 or the ordered subsequence 1, 3, 5. It permits unrelated events between those positions.

The theorem [`handshake_invariant`](../library/sctp_association/specs/Lib.antt#L129-L157) covers **every finite trace starting at CLOSED**. An invariant is a statement that stays true after each step. Here it bundles four promises. The state stays in the range 0–7. WAIT requires an earlier OPEN. ECHOED requires OPEN followed by INIT ACK. ESTABLISHED and the four shutdown states require a handshake witness.

Here is the [fourth promise](../library/sctp_association/specs/Lib.antt#L133) in the proof's own notation.

```text
confirmed : 3 ≤ replay xs → Handshake xs
```

Read `xs` as “the history”, `replay xs` as “the final state”, and the arrow as “if the left side holds, the right side must follow”. In [`Handshake`](../library/sctp_association/specs/Lib.antt#L120-L123), `⊎` offers alternatives and `×` requires both pieces of evidence. A valid proof has to supply the evidence for whichever alternative it chooses.

How can a finite proof cover histories of any length? It uses **induction**.

1. **Start with no events.** The state is CLOSED, code 0. It is in range. The other promises only ask for evidence in later states, so none is owed yet.
2. **Assume the promises hold up to now.** Add one arbitrary event. [`wait_entry` and `echo_entry`](../library/sctp_association/specs/Lib.antt#L87-L93) show that a waiting state either persisted or was entered by the required event. For example, a new ECHOED came from WAIT on INIT ACK. Take the OPEN witness already available for WAIT and append this INIT ACK.
3. **Check the established or closing case.** [`established_entry`](../library/sctp_association/specs/Lib.antt#L95-L97) leaves exactly three possibilities. We were already in that group and can reuse the old witness. We received event 4 and can point to it directly. Or we were in ECHOED and received event 5, so we can append it to the earlier OPEN and INIT ACK. [These are the three branches of the proof](../library/sctp_association/specs/Lib.antt#L152-L156).
4. **Repeat for any length.** The argument used no limit on the number of past events. It therefore works for one event, six, or a million.

The hypothetical change above would break step 3. The history `[OPEN, COOKIE_ACK]` would reach 3 without either witness. This also explains why it is useful to state the property in terms of occurrences and order, independently of the transition rule.

### Why the proof sometimes looks backwards

The proof stores the newest event first so it can peel off the last step and reuse the proof for the past. Thus [`active_establishment`](../library/sctp_association/specs/Lib.antt#L159-L162) writes the successful history as 5, 3, 1. [`replay`](../library/sctp_association/specs/Lib.antt#L102-L107) processes the older tail first. The executable [`execute`](../library/sctp_association/src/lib.rt#L161-L175) instead loops through a chronological list, just like the table.

The [loop invariant](../library/sctp_association/proofs/Invariants.antt#L9-L12) says that finishing the remaining events from the current state gives the same answer as running the full list from CLOSED. At the start the two calculations are identical. Each iteration moves one transition from the remaining calculation into the current state. At the end the remaining list is empty, so the current state is the answer. [`forward_agrees`](../library/sctp_association/specs/Lib.antt#L217-L220) proves that this calculation and replay agree. [`forward_confirmed`](../library/sctp_association/specs/Lib.antt#L225-L226) then supplies the handshake promise to `execute`.

The live endpoint uses `Machine` one event at a time. `execute` is a separate way to audit a supplied list. Both use `transition`. The trace contains event codes and busy flags only. Anyone can put 4 in a list, so the history theorem alone cannot establish that a packet was genuine, that the witness belongs to the latest attempt, or that another machine actually saw a message.

## Who checks the cookie?

Z treats a damaged cookie differently from one that was genuine but arrived late. Follow [RFC 9260 §5.1.5](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.5) through [`on_cookie`](../library/sctp_engine/src/handshake.rt#L108-L150).

* [Steps 1–2](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.5-2.1.1) require checking a message authentication code (MAC), a value computed with Z's secret key. [`cookie::authentic`](../library/sctp_engine/src/cookie.rt#L82) supplies a yes/no result. [`no_forged_cookie`](../library/sctp_control/specs/Lib.antt#L23-L24) proves that a **false** verdict always fails the [acceptance check](../library/sctp_control/src/lib.rt#L25-L31). The correctness of the verdict is an assumption.
* [Step 3](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.5-2.3.1) checks both ports and the verification tag. [`cookie_binding`](../library/sctp_engine/src/mobility.rt#L82-L106) compares the fields protected by the MAC with the local and peer ports, the packet tag and Z's initial data sequence number. It also checks that the recorded [INIT ACK path](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.4-2.2.1) is in range. The separate [`invalid_tag` theorem](../library/sctp_association/specs/Lib.antt#L72-L74) shows that a failed tag check blocks the network event.
* [Step 4](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.5-2.4.1) checks age. [`fresh_cookie`](../library/sctp_control/specs/Lib.antt#L26-L28) proves that acceptance implies successful authentication and `issued ≤ now ≤ issued + life`. The engine uses 60,000 milliseconds.
* [Steps 5–6](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.5-2.5.1) establish the association and acknowledge the echo. After checking the offer, Z submits event 4. The [`Machine::network` handshake contract](../library/sctp_association/src/lib.rt#L222-L225) requires a positive authentication flag on this route. Sending the reply is a separate [engine action](../library/sctp_engine/src/handshake.rt#L144-L149).

Consider a cookie issued at 2 ms. The [contract on the decision](../library/sctp_engine/src/mobility.rt#L85-L100) has three possible outcomes.

| Input | Result | Meaning for a responder still in CLOSED |
|---|---|---|
| Damaged cookie, mismatched fields, invalid path index or future issue time | 0 | Drop it silently, even if the apparent age suggests expiry. |
| Valid binding at 60,002 ms | 1 | Exactly 60,000 ms old. Continue with the remaining setup checks. |
| Same binding at 60,003 ms | 2 | One millisecond too late. Reject it and, if the output queue has room, queue a Stale Cookie ERROR. |

The proof classifies those inputs. To see what happens to actual packet bytes, follow [`expired_cookie_reports_only_after_binding`](../library/sctp_engine/src/tests.rt#L870-L896). It sends the late echo on path 1 with DATA attached. Z discards the DATA and [queues an ERROR on the authenticated original path 0](../library/sctp_engine/src/handshake.rt#L118-L126). The test checks the complete reply, including cause 3, its eight-byte length and a [zero staleness estimate](https://www.rfc-editor.org/rfc/rfc9260.html#section-3.3.10.3-3.2.2). Back at A, [the handler](../library/sctp_engine/src/input.rt#L83-L89) recognises this single complete error cause during COOKIE-ECHOED and ends setup, following [§5.2.6, option 2](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.2.6-5.2.1). An established endpoint ignores the same error.

For a second way to follow these links, find `9260/5.1.5/03`, `/05` and `/06` in the [coverage matrix](../tests/library/net/coverage/requirements.csv). The suffix counts occurrences of requirement keywords within the section. It differs from the RFC's step number. Read the scope column to see how much of each sentence has evidence.

## What if a packet is lost?

**Safety** says an early reply cannot complete the active sequence. **Progress** asks whether it ever finishes. [`timeout_stutters`](../library/sctp_association/specs/Lib.antt#L76-L79) proves that one timeout preserves the phase, in line with the RFC's [INIT](https://www.rfc-editor.org/rfc/rfc9260.html#section-4-7.2.1) and [COOKIE ECHO](https://www.rfc-editor.org/rfc/rfc9260.html#section-4-7.3.1) retry rules. [`delay_preserves` and `active_progress`](../library/sctp_association/specs/Lib.antt#L185-L198) extend this to any finite runs of timeouts between OPEN, INIT ACK and COOKIE ACK, **provided those replies arrive in order before give-up**. A failed peer can leave that condition false. The [live timer](../library/sctp_engine/src/sender.rt#L366-L378) has a retry limit.

In [`cookie_is_bound_and_fresh`](../library/sctp_engine/src/tests.rt#L36-L59) the test discards the first COOKIE ACK, advances the clock, delivers a repeated COOKIE ECHO and returns the second COOKIE ACK. This checks a specific interaction between two endpoints, packet bytes and timers that the single-endpoint history leaves abstract.

## What changes when we model both endpoints?

The first proof deliberately follows one endpoint. To ask whether **both** sides can finish setup after a rejected cookie, we need to track two states and say which replies the peer could have generated. [`sctp_lifecycle::session`](../library/sctp_lifecycle/src/lib.rt#L87-L122) does that for a single opening, one reliable record and a graceful close.

Use the [`tagged_retry_to_reflected_complete` test](../library/sctp_lifecycle/src/tests.rt#L5-L15) as a second example. This time A's tag is 77 and Z's is 93. The pair starts in (COOKIE-WAIT, CLOSED). Each input records the **wire chunk type**, the **tag** and a **flag**. During setup the flag matters only on COOKIE ECHO, where it represents the result of all cookie checks. The stateless INIT exchange is represented by its INIT ACK.

| Input | A afterwards | Z afterwards | Why |
|---|---|---|---|
| `(2, 77, false)` | COOKIE-ECHOED | CLOSED | A receives [INIT ACK](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1-2.3.1) with its own tag. |
| `(10, 93, false)` | COOKIE-ECHOED | CLOSED | The echo has the right tag but [fails validation](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.5-2.2.1). |
| `(11, 77, false)` | COOKIE-ECHOED | CLOSED | A COOKIE ACK is offered too early for Z to have generated it. The model ignores it. |
| `(10, 93, true)` | COOKIE-ECHOED | ESTABLISHED | Z receives a [valid echo](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.5-2.5.1). |
| `(11, 77, false)` | ESTABLISHED | ESTABLISHED | This time Z can have [sent the ACK](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.5-2.6.1) and A can accept it. |

The third row illustrates an important **assumption**. In the opening question A was still in COOKIE-WAIT. Here A is already in COOKIE-ECHOED. A's local machine could accept a correctly tagged ACK. The [two-peer routing rule](../library/sctp_lifecycle/src/lib.rt#L19-L34) separately requires Z to be established before it delivers that ACK to A. This models genuine peer responses. The live receiver has no access to Z's private state.

The [`authenticated` theorem](../library/sctp_lifecycle/specs/Lib.antt#L71-L87) works backwards from both endpoints being established. From the starting pair, it finds the three correctly tagged inputs in order, including the positive cookie verdict. Here the witness uses rows 1, 4 and 5. The [`active_passive` theorem](../library/sctp_lifecycle/specs/Lib.antt#L230-L244) proves the other useful direction. With nonzero tags, providing those responses in order suffices to establish both endpoints even with other inputs between them.

The same test continues into [DATA transfer and shutdown](SCTP_PROOFS.md#lifecycle). When Z has all three fragments but the final acknowledgement has yet to reach A, the test expects A to stay in SHUTDOWN-PENDING. This is the [drain rule in §9.2](https://www.rfc-editor.org/rfc/rfc9260.html#section-9.2-3) in action. The [session implementation](../library/sctp_lifecycle/src/lib.rt#L69-L83) calls the same association transitions and the [two-peer exchange replay](../library/sctp_exchange/src/lib.rt#L50-L65). It takes prepared inputs. The packet tests still matter for decoding bytes and producing those inputs.

### Compare replay with packets

The [comparison test](../library/sctp_engine/src/tests.rt#L763) uses two endpoints with the original tags 11 and 22. It actually constructs and parses the packets, then records the corresponding model inputs. For example, it takes the chunk type and tag from a COOKIE ECHO and supplies a positive verdict for the genuine cookie it just obtained. [`check_session`](../library/sctp_engine/src/tests.rt#L747-L760) compares the resulting phases and data counters with replay. It does this at successive points across 64 combinations of packet losses. A mismatch would give a specific example to investigate. The comparison leaves other packet sequences and the correctness of the supplied verdict open.

## Run the checks

After [bootstrapping](SCTP.md#bootstrap-from-scratch), run these commands from `rattle/` on x86-64 Linux. The first three commands ask AnTT to check the mathematical arguments without its cache.

```sh
(cd library/sctp_association && ../../build/cargo/release/antt check --no-cache specs)
(cd library/sctp_control && ../../build/cargo/release/antt check --no-cache specs)
(cd library/sctp_lifecycle && ../../build/cargo/release/antt check --no-cache specs)
```

Next check the executable contracts and run the examples. [`checked=off`](../bazel/checked.sh#L78) selects local checking instead of importing previously checked release artifacts.

```sh
export PATH="$PWD/build/bin:$PATH"
bazel build --define checked=off //library/sctp_association //library/sctp_control //library/sctp_engine //library/sctp_lifecycle
bazel test --define checked=off --nocache_test_results \
  //library/sctp_association:sctp_association_test \
  //library/sctp_control:sctp_control_test \
  //library/sctp_lifecycle:sctp_lifecycle_test \
  //library/sctp_engine:sctp_engine_test
```

For other properties, use the [proof catalogue](SCTP_PROOFS.md), the [engine's assumptions and limits](SCTP_ENGINE.md#assumptions-and-limits) and the [full SCTP checks](../tests/library/net/check-sctp.sh).
