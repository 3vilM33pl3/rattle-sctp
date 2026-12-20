# User-space SCTP in Rattle

Use [`sctp_engine`](../library/sctp_engine) to drive an association from Rattle. It handles the handshake, a sliding DATA window, loss recovery, record reassembly, stream order and shutdown. The [native socket API](SCTP.md) remains available separately in `std::net`. The engine uses `std` for buffers, entropy, clocks and UDP, so importing it back into `std` would introduce a dependency cycle.

## Run the engine

Follow the [bootstrap instructions](SCTP.md#bootstrap-from-scratch) first. From `rattle/`, run the component checks and the deterministic packet tests with the following commands. These tests need no SCTP kernel listener.

```sh
bazel build --define checked=off //library/sctp_engine //library/sctp_lifecycle
bazel test --define checked=off --nocache_test_results \
  //library/sctp_association:sctp_association_test \
  //library/sctp_control:sctp_control_test \
  //library/sctp_delivery:sctp_delivery_test \
  //library/sctp_transport:sctp_transport_test \
  //library/sctp_window:sctp_window_test \
  //library/sctp_exchange:sctp_exchange_test \
  //library/sctp_path:sctp_path_test \
  //library/sctp_lifecycle:sctp_lifecycle_test \
  //library/sctp_engine:sctp_engine_test \
  //tests/library/net:sctp_engine_udp_test
```

The [UDP test](../tests/library/net/sctp_engine_udp.rt) runs Rattle at both ends over IPv4 and IPv6 loopback. One client retries INIT on a second address after silence. The `multihomed_failover` cases intercept DATA on the primary, compare the retry byte for byte on the alternate, restore the primary with a heartbeat and check that the next record returns to it. They run with two IPv4 paths and with one IPv4 and one IPv6 path. The IPv4 case also checks that valid DATA sent to the wrong local socket is ignored. [Port rebinding](../tests/library/net/sctp_engine_udp.rt#L176) checks where a SACK goes after the peer changes its UDP source port. The [address change test](../tests/library/net/sctp_engine_udp.rt#L226) exercises tampering, loss of an acknowledgement, adding a path, switching the primary and deleting the path.

The [packet tests](../library/sctp_engine/src/tests.rt) connect two endpoints using in-memory datagrams and explicit timestamps. For example, `packet_loss_matrix` explores all 256 combinations of DATA and SACK loss over the first four attempts and allows a successful fifth attempt. The four-fragment test exercises all 24 arrival orders, delivers each packet twice and returns acknowledgements newest first across TSN wrap. Other cases cover fast retransmission, withdrawn gap reports, cookie tampering, path failover and lost shutdown responses.

### Test failover on two isolated links

From `rattle/`, run the [two-link fixture](../tests/library/net/sctp_links/run.sh) after bootstrapping.

```sh
tests/library/net/sctp_links/run.sh
```

The script needs Linux user and network namespaces, virtual Ethernet pairs, `unshare`, `nsenter`, `ip` and `timeout`. It builds [one Rattle binary](../tests/library/net/sctp_links/src/main.rt) and runs separate client and server processes in fresh network namespaces. Each end has two independent virtual links. Only the test's primary interface is taken down. Neither end needs a kernel SCTP listener.

The server confirms the alternate before signalling readiness. The client sets the primary's error limit to zero so one DATA timeout marks it inactive. It submits the second record while the primary is still selected, checks the switch to the alternate, then probes the restored primary with a heartbeat. The server checks the receiving socket for every DATA fragment as well as the sequence, stream, protocol identifier and bytes of each reassembled record.

| Record | Expected ingress link | Payload |
|---|---|---|
| 0 | Primary, before interruption | 256 bytes |
| 1 | Alternate, after the primary goes down | 16,384 bytes |
| 2 | Primary, after the recovery heartbeat | 256 bytes |

A successful run prints `client shutdown complete` and `server shutdown complete`. The script has a 30-second timeout. The [full checks with `--udp`](SCTP.md#tests) include this fixture.

#### Optional physical bench

Use two dedicated, isolated links between two test hosts. Keep the management connection separate. Give the client and server the addresses below, with a /30 prefix on each interface. The program binds UDP port 9899 on both links.

| Link | Client | Server |
|---|---|---|
| Primary | `192.0.2.1` | `192.0.2.2` |
| Alternate | `198.51.100.1` | `198.51.100.2` |

Build with `bazel build --define checked=off //tests/library/net/sctp_links`. Use the resulting `bazel-bin/tests/library/net/sctp_links/sctp_links` executable on both x86-64 Linux hosts. Run `./sctp_links server` first and `./sctp_links client` on the other host once the server prints `listening`. At the client's `down` prompt, disconnect only the primary and enter `down`. At `up`, reconnect it, wait for carrier and enter `up`. The programs use a two-minute deadline. Check the same three records and both shutdown messages. A virtual-link pass leaves physical link behaviour untested.

### Test loss recovery against Linux SCTP

The [peer script](../tests/library/net/sctp_engine_peer/peers.sh) builds the [Rust](../tests/library/net/sctp_engine_peer/peer.rs) and [Go](../tests/library/net/sctp_engine_peer/peer.go) servers with the supplied toolchains. Each runs in a fresh Linux user and network namespace. Both servers use the Linux SCTP stack. The [Rattle client](../tests/library/net/sctp_engine_peer/src/main.rt) drives `Endpoint` directly through one UDP socket on `127.0.0.3`. Each server accepts SCTP on `127.0.0.1` and `127.0.0.2` at SCTP port 29051. Rust binds both addresses with `SctpListener::bind_multi`. In this Go tree, `BindAddrs` belongs to `SCTPConn`. The Go fixture binds its listener on the first address, then calls Linux `SCTP_SOCKOPT_BINDX_ADD` through `SyscallConn` to add the second before accepting a connection.

Both records use stream 1 and payload protocol identifier (PPID) `0x01020304`. Each run exercises the following sequence.

1. The client withholds a HEARTBEAT to the primary and waits for the timeout to move traffic to the alternate. It sends `rattle` to the alternate.
2. After the first record is acknowledged, the client sends a fresh HEARTBEAT to the primary. It waits for recovery, sends a 16 KiB record on the primary and checks that at least four chunks are outstanding.
3. The client withholds the first DATA fragment of that record and checks the retransmission byte for byte. The server checks both record boundaries, stream numbers, PPIDs and every payload byte before replying.
4. The client checks the reply and closes the association. The server checks for end of file.

The client injects both losses locally. The test exercises two destination addresses inside a namespace and keeps the loopback interface up.

```sh
bazel build --define checked=off //tests/library/net/sctp_engine_peer
tests/library/net/sctp_engine_peer/peers.sh \
  bazel-bin/tests/library/net/sctp_engine_peer/sctp_engine_peer \
  /path/to/rust-sctp/build/host/stage1 /path/to/go-sctp
```

The host needs SCTP with UDP encapsulation, permission to create user and network namespaces, `ip`, and `timeout`. The script sets UDP port 9899 inside each namespace. Use a [rust-sctp](https://github.com/3vilM33pl3/rust-sctp) stage-1 directory containing `bin/rustc` and a [go-sctp](https://github.com/3vilM33pl3/go-sctp) tree containing `bin/go`.

## Drive one association

Add `//library/sctp_engine` and `//library/std` to the target's dependencies, as in the [client BUILD file](../tests/library/net/sctp_engine_peer/BUILD.bazel). Each [`UdpAssociation`](../library/sctp_engine/src/udp.rt) owns one endpoint and its UDP sockets. The [Rattle loopback fixture](../tests/library/net/sctp_engine_udp.rt) uses this wrapper at both ends. To connect to a Linux SCTP peer with UDP encapsulation, use the following setup inside an `io::Result` function.

```rattle
use std::net::{SocketAddr, UdpSocket};
use sctp_engine::UdpAssociation;

let host: SocketAddr = "127.0.0.1:9899".parse().unwrap();
let socket = UdpSocket::bind("127.0.0.1:0")?;
let mut assoc = UdpAssociation::new(socket, vec![host], 29050, 29051, 4)?;
assert!(assoc.open());
```

Here 9899 is the outer UDP destination, 29050 and 29051 are the inner local and peer SCTP ports, and 4 is the requested stream count. The passive end waits for INIT without calling `open()`. Configure its peer with the active end's UDP source address and port.

1. Call `poll()?` repeatedly. It drives timers, flushes outbound packets and processes at most one incoming UDP datagram. Use an application deadline.
2. Once `assoc.endpoint().established()` is true, check the negotiated stream count. For example, `assoc.send(1, 0x01020304, false, None, b"rattle")` requests reliable ordered delivery on stream 1. A true result means the engine accepted the record. A false result indicates backpressure or invalid parameters.
3. Read complete messages with `pop()`. Each carries a stream, optional sequence number, PPID, unordered flag and payload. Keep polling while waiting for acknowledgements or replies.
4. Call `shutdown()` to start a graceful close, then continue polling until `endpoint().finished()`. Check `endpoint().failed()` to distinguish a failed association from a clean close.

For a different transport, use [`Endpoint`](../library/sctp_engine/src/lib.rt) directly. Supply a monotonic time in milliseconds to `open`, `send`, `tick`, `input` and `shutdown`. Bind each path index to a stable local and remote address pair for the same peer. Use `add_local_address(ip)` before the handshake to advertise local addresses. Pass a complete SCTP packet to `input(bytes, path, now)` only after matching the receiving interface and network source. Call `tick(now)` even during silence. Drain `take_packet()` after every event and route each `Datagram` to its indicated path. The output queue holds 64 datagrams.

## Multihoming

Use `UdpAssociation::multihomed(paths, local_port, peer_port, streams)` for **1–16 paths to the same peer**. Each element of `paths` pairs a bound `UdpSocket` with the peer's UDP `SocketAddr`. Its zero-based index identifies the path locally. Bind distinct, concrete local IP addresses. Both addresses in a pair must use the same IP family. For several destinations through one socket, use `UdpAssociation::new` with distinct peers of the socket's family.

For example, configure the following two paths on loopback. On endpoint A, bind the sockets in the A column and supply the B column as their destinations. Reverse the pairs on B. Use inner SCTP ports 5010 and 5020 on A and swap them on B. Call `open()` on A and keep polling both ends, including during idle periods.

| Path | A UDP address | B UDP address |
|---|---|---|
| 0 | `127.0.0.1:9899` | `127.0.0.2:9899` |
| 1 | `127.0.0.3:9899` | `127.0.0.4:9899` |

The [UDP adapter](../library/sctp_engine/src/udp.rt) rotates through the sockets. It first checks for an exact match on the receiving socket and peer IP address and port. By default, a valid packet with the expected nonzero tag can update a uniquely matched peer’s UDP source port. Call `set_rebinding(false)` to pin the ports. See [UDP rebinding and authenticated address changes](SCTP_MOBILITY.md) for the checks, exceptions and configuration. The multihomed constructor advertises the bound IP addresses in INIT and INIT ACK. UDP ports stay in the local path configuration as described in [RFC 6951 §5.1](https://www.rfc-editor.org/rfc/rfc6951#section-5.1) and [§5.3](https://www.rfc-editor.org/rfc/rfc6951#section-5.3).

### Confirmation and recovery

The opener treats the destinations supplied by its application as confirmed under [RFC 9260 §5.4](https://www.rfc-editor.org/rfc/rfc9260#section-5.4). On the passive end, the [state cookie](../library/sctp_engine/src/handshake.rt) authenticates the path used for INIT ACK. A COOKIE ECHO on another path does not confirm that path. The responder initially sends DATA only to the INIT ACK destination. Wait for `path_active(1)` on B before relying on the alternate for outbound DATA.

Each [HEARTBEAT](../library/sctp_engine/src/heartbeat.rt) carries the path index, a send timestamp and a 128-bit nonce. To confirm a path, the peer must echo the complete Heartbeat Info on that path before the retransmission timeout (RTO). The engine permits one pending probe per path. By default it also probes idle paths after 30 seconds plus a jittered RTO, including inactive paths.

| Operation on `UdpAssociation` | Effect |
|---|---|
| `primary()` and `endpoint().path()` | Read the preferred and currently selected paths. A retry can use an alternate while the preference stays unchanged. |
| `set_primary(i)` | Select a confirmed, active path on an established association. Returns false if the change is invalid. |
| `path_confirmed(i)`, `path_active(i)`, `path_errors(i)` | Check confirmation, eligibility for DATA and the error count. A previously confirmed path can become inactive. |
| `set_path_limit(i, n)` | Mark the path inactive when the count exceeds `n`. The default of 5 permits five misses. Use 0 to test failure on the first miss. |
| `set_heartbeat(i, Some(ms))` | Change the idle interval in milliseconds. `None` disables periodic idle probes. Initial verification and outstanding probes still apply. |
| `heartbeat(i)` | Queue an immediate probe, even when periodic probes are off. Returns false if a probe is already pending. |
| `take_path_event()` | Drain `PathEvent { path, state }` in order. States are `Confirmed`, `Inactive` and `Available`. The queue retains the latest 64 transitions. |

A DATA timeout can move a retry to another active path before the original path crosses its failure threshold. Once inactive, a path's error count stops growing. When a valid heartbeat reply restores the primary, the engine clears its error count and routes new DATA through it again. If every path is down, the engine retains outstanding DATA until a path recovers or the association fails.

The association has a separate failure limit of 10. Among missed heartbeats, only those on the selected confirmed path count toward this limit. An idle standby can go down without terminating an otherwise healthy association. A valid heartbeat reply resets the association count if no DATA remains outstanding. Keep an application deadline, especially if you disable idle probes on every path.

## How the window moves

The [sender](../library/sctp_engine/src/sender.rt) accepts **one application record at a time**. It can send several fragments before the first acknowledgement arrives. New DATA must fit the peer’s remaining receive credit, the destination’s congestion window and the 64-slot send window. A zero-window probe is a separate, timer-controlled exception. Check `endpoint().busy()` before submitting another record. The `unconfirmed_chunks()` count includes chunks the peer has reported in a gap block.

Suppose the sender sends four chunks with transmission sequence numbers (TSNs) 10 through 13 and the first packet is lost. As 11, 12 and 13 arrive, the receiver sends selective acknowledgements (SACKs) with cumulative TSN 9 and growing gap blocks. Each newly acknowledged higher TSN gives evidence that 10 is missing. After the third indication the sender can retransmit 10 without waiting for a timeout. Repeating an unchanged SACK adds no evidence.

The sender keeps the original bytes for **all four chunks** because a peer can withdraw a gap acknowledgement. Once the receiver has 10, it can acknowledge through 13 and the sender can release the four saved chunks together. If the final SACK is lost, the receiver can already have the complete record while the sender still has outstanding DATA.

## What the proofs cover

Start with [how a handshake proof works](SCTP_HANDSHAKE.md) for a step-by-step example. The [proof catalogue](SCTP_PROOFS.md) links each contract and theorem to its source and the relevant RFC text.

### One association from opening to shutdown

[`sctp_lifecycle::session`](../library/sctp_lifecycle/src/lib.rt#L92) replays an active opener and a responder. It uses the same [dispatch check](../library/sctp_association/src/lib.rt#L253) and [state transitions](../library/sctp_association/src/lib.rt#L93) as the packet handlers, the [exchange replay](../library/sctp_exchange/src/lib.rt#L50) below for one reliable record, and a close request while the record is queued. Its inputs are control chunk types, verification tags, cookie verdicts or reflection flags, and DATA and ACK events. Its outputs are the two phases, the sender's retired prefix, the receiver's contiguous prefix and its gap bitmap.

* [`lifecycle_safety`](../library/sctp_lifecycle/specs/Lib.antt#L180) permits arbitrary finite loss. Each retired fragment has one admission. The receiver gets the original bytes once when complete. A closed opener requires a witnessed [handshake](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1) and retirement of all fragments. Joint closure additionally requires the [shutdown exchange](https://www.rfc-editor.org/rfc/rfc9260.html#section-9.2-14) in order.
* [`lifecycle_progress`](../library/sctp_lifecycle/specs/Lib.antt#L274) assumes stable positive tags, successful setup and close responses and enough successful DATA rounds. Both sides then close after complete receipt and acknowledgement. If SHUTDOWN COMPLETE is lost, [`retry_complete`](../library/sctp_lifecycle/specs/Lib.antt#L265) covers a repeated SHUTDOWN ACK and the [reflected response](https://www.rfc-editor.org/rfc/rfc9260.html#section-8.4-3.5.1).
* The [packet comparison](../library/sctp_engine/src/tests.rt#L747) drives two real `Endpoint` instances in memory through 64 loss schedules. It reverses the initial DATA fragments across TSN wrap, checks the retransmitted bytes, compares phases and acknowledgement state with replay at successive steps and checks that the record is delivered once. The schedules vary loss of COOKIE ACK, two DATA chunks, their SACKs and SHUTDOWN COMPLETE.

The replay assumes that responses could have been generated by the peer in its current state, the cookie verdict is trustworthy and DATA events belong to this association. It abstracts away byte decoding, transport, timer scheduling and resource limits. Its endpoint pair opens once, sends one way and closes gracefully. Aborts and restarts are outside that argument.

### Reliable delivery after establishment

The [two-peer model](../library/sctp_exchange/specs/Lib.antt) starts with an established association and one reliable record split into immutable fragments. Each event selects a fragment, indicates whether its DATA arrives and supplies an acknowledgement bounded by the receiver’s contiguous prefix. This permits loss, duplicates, reordering and stale SACKs. The state tracks the sender’s acknowledged prefix, the receiver’s contiguous prefix and the receiver’s 64-bit gap bitmap.

* **Safety for every finite trace.** `at_most_once` counts admissions of each fragment. `acknowledged_once` shows that every fragment retired by the sender was admitted exactly once. `ordered` gives the original fragment prefix in order, and `enqueue_once` counts a single transition to a complete record.
* **Conditional progress.** In each round, arbitrary finite traffic is followed by delivery of the sender’s oldest unacknowledged fragment and a fresh cumulative ACK. With at least as many such rounds as fragments, `progress` and `reliable_record` show that the sender retires the record and the peer receives the original bytes once. One round can close several gaps.
* **Across successive records.** `stream_prefix` shows that on one ordered stream the receiver’s notices form a prefix of the submitted records, preserving bytes, lifted first TSNs and wrapping stream sequence numbers. The receiver can lead the sender by at most one completed record while the final SACK is outstanding. Under the same service condition for each record, `stream_progress` gives the entire submitted sequence.
* **Connection to the running code.** The [window predicates](../library/sctp_exchange/src/lib.rt) compare wrapping wire TSNs. The [retention queue](../library/sctp_engine/src/retained.rt) checks the TSN and payload of each saved frame, returns the same bytes for retransmission and releases only the cumulatively acknowledged prefix. Its close operation keeps the association pending while frames remain.

The executable [`sctp_exchange::replay`](../library/sctp_exchange/src/lib.rt) uses the same `slot` and `credit` operations as the [live receiver](../library/sctp_delivery/src/lib.rt). Its contract relates the returned sender prefix, receiver prefix and gap bitmap to `run` for the entire event list. In the [three-fragment example](../library/sctp_exchange/src/tests.rt), losing the final SACK leaves the state at `(0, 3, 0)`. The sender has no cumulative acknowledgement, the receiver has all three fragments and the gap bitmap is empty.

The [receiver comparison test](../library/sctp_exchange/src/tests.rt) enumerates 625 schedules of four fragment arrivals or losses. It compares the live receiver’s cumulative ACK and gap reports with the replay result after every step, including subsequent repairs across TSN wrap.

The [engine refinement lemmas](../library/sctp_engine/specs/Lib.antt) relate the wire operations to that model. Starting from matching states, [`consume`](../library/sctp_engine/src/receipt.rt) and `receive_refines` show that a DATA arrival accepted by both the live receiver and the model produces the same wire cursor and gap bitmap. Given a valid cumulative ACK, `retired_prefix` identifies exactly which saved TSNs it covers, including across wraparound.

The [`gap_receipt` and `retired_once` theorems](../library/sctp_exchange/specs/Lib.antt) relate each position in a reported gap block and each newly retired TSN to exactly one fragment admission in the modeled history.

The [earlier single-flight argument](../library/sctp_engine/specs/Lib.antt) also has a theorem named `reliable_record`. It treats each fragment as a separate exchange with a retry budget. Use the [two-peer theorem](../library/sctp_exchange/specs/Lib.antt) for the sliding window.

The [RFC coverage matrix](../tests/library/net/coverage/requirements.csv) and [offline checks](SCTP.md#proof-to-rfc-map) track evidence for individual requirements. The table below groups the main contracts and theorems by topic.

| Requirement | Executable contract | AnTT evidence |
|---|---|---|
| [RFC 9260 §§4–5](https://www.rfc-editor.org/rfc/rfc9260#section-4) and [§8.5](https://www.rfc-editor.org/rfc/rfc9260#section-8.5) | [`Machine`, `receive` and `execute`](../library/sctp_association/src/lib.rt) separate local requests from tagged network events. | [`handshake_invariant` and `forward_confirmed`](../library/sctp_association/specs/Lib.antt) require a COOKIE ECHO event supplied as valid or the ordered active handshake in every finite trace that reaches establishment or shutdown. |
| [RFC 9260 §§5.1.1–5.1.5](https://www.rfc-editor.org/rfc/rfc9260#section-5.1.1) | [`negotiate` and `accept_cookie`](../library/sctp_control/src/lib.rt) limit streams and check authentication and lifetime. | [`fresh_cookie`](../library/sctp_control/specs/Lib.antt) requires a positive authentication result and a timestamp inside the validity interval. |
| [RFC 9260 §§6.2](https://www.rfc-editor.org/rfc/rfc9260#section-6.2) and [6.7](https://www.rfc-editor.org/rfc/rfc9260#section-6.7) | [`Receiver::receive` and `gaps`](../library/sctp_delivery/src/lib.rt) update the receive window and encode inclusive gap offsets. | [`no_replay`, `no_skipped_ack` and `sack_exact`](../library/sctp_delivery/specs/Lib.antt) cover the receipt history and each of the 64 tracked positions. |
| [RFC 9260 §§6.5–6.6](https://www.rfc-editor.org/rfc/rfc9260#section-6.5) and [§6.9](https://www.rfc-editor.org/rfc/rfc9260#section-6.9) | [`ready`, `advance`, `join` and `pop`](../library/sctp_delivery/src/lib.rt) govern sequence numbers, fragment concatenation and application delivery. | [`append_order` and `reconstruct`](../library/sctp_delivery/specs/Lib.antt) describe per-stream order and reassembly of a byte string split at arbitrary cuts. |
| [RFC 9260 §§6.1–6.3](https://www.rfc-editor.org/rfc/rfc9260#section-6.1) and [§6.9](https://www.rfc-editor.org/rfc/rfc9260#section-6.9) | The [sender](../library/sctp_engine/src/sender.rt) calls [`admissible`](../library/sctp_engine/src/policy.rt) for new records and [`fragment`](../library/sctp_control/src/lib.rt) to extend the transmitted prefix. [`in_window` and `cumulatively_acked`](../library/sctp_exchange/src/lib.rt) compare wire TSNs. | [`window_lift`, `retire`, `acknowledged_once`, `ordered` and `reliable_record`](../library/sctp_exchange/specs/Lib.antt) relate serial arithmetic to the two-peer trace and conditional delivery. |
| [RFC 9260 §3.3.4](https://www.rfc-editor.org/rfc/rfc9260#section-3.3.4) and [§6.2.1](https://www.rfc-editor.org/rfc/rfc9260#section-6.2.1) | [`Retained::apply`](../library/sctp_engine/src/retained.rt) checks the cumulative point and gap blocks before changing the queue. [`stage` and `replay`](../library/sctp_engine/src/retained.rt) preserve the encoded DATA. | [`prefix_unique`, `prefix_sound`, `membership` and `contained`](../library/sctp_window/specs/Lib.antt) cover the wrapped prefix and gap membership. |
| [RFC 9260 §6.1](https://www.rfc-editor.org/rfc/rfc9260#section-6.1) and [§7.2.4](https://www.rfc-editor.org/rfc/rfc9260#section-7.2.4) | [`credit`, `evidence`, `missing` and `fast_window`](../library/sctp_window/src/lib.rt) compute payload space, count missing reports and adjust the window for fast recovery. | [`maximal`, `duplicate_silent`, `reneging_counts` and `single_trigger`](../library/sctp_window/specs/Lib.antt) cover capacity and the fast retransmit threshold. |
| [RFC 9260 §§6.3–6.4](https://www.rfc-editor.org/rfc/rfc9260#section-6.3), [§7.2](https://www.rfc-editor.org/rfc/rfc9260#section-7.2) and [§8.2](https://www.rfc-editor.org/rfc/rfc9260#section-8.2) | [`ack_timing`, `increase`, `timeout_window` and `active_path`](../library/sctp_transport/src/lib.rt) check RTT sampling, congestion arithmetic and path selection. | [`bounded_backoff` and the transport formulas](../library/sctp_transport/specs/Lib.antt) describe the timer and per-path decisions. |
| [RFC 9260 §5.4](https://www.rfc-editor.org/rfc/rfc9260#section-5.4) and [§§8.1–8.3](https://www.rfc-editor.org/rfc/rfc9260#section-8.1) | [`Health::active`, `miss`, `ack` and `counts_against_association`](../library/sctp_path/src/lib.rt) distinguish path eligibility, destination errors and association errors. | [`available`, `miss` and `charge`](../library/sctp_path/specs/Lib.antt) specify the state changes. The `threshold` and `frozen` contracts check when a path becomes inactive and when its counter stops increasing. |
| [RFC 9260 §3.3.5](https://www.rfc-editor.org/rfc/rfc9260#section-3.3.5) and [§8.3](https://www.rfc-editor.org/rfc/rfc9260#section-8.3) | [`validates` and `delay`](../library/sctp_path/src/lib.rt) check an echoed probe and schedule an idle heartbeat. | `sound` and `complete` require a nonempty byte-for-byte match at or after the send time and before expiry. [`jitter_bounds`](../library/sctp_path/specs/Lib.antt) bounds the delay to the configured interval plus 0.5–1.5 times the path's retransmission timeout. |
| [RFC 9260 §5.4](https://www.rfc-editor.org/rfc/rfc9260#section-5.4) and [§6.4.1](https://www.rfc-editor.org/rfc/rfc9260#section-6.4.1) | [`initial_path` and `can_reply`](../library/sctp_engine/src/policy.rt) check passive confirmation and reply eligibility. [`preferred`](../library/sctp_path/src/lib.rt) picks a usable primary, current alternate or first available fallback. | The `passive` and `guarded` contracts constrain replies and confirmation. `primary_ready`, `stable` and `exhausted` check selection against the caller's blocked-path mask. |
| [RFC 9260 §9.2](https://www.rfc-editor.org/rfc/rfc9260#section-9.2) | [`Retained::close`](../library/sctp_engine/src/retained.rt) derives the busy flag from queued work, retained DATA and reset state before calling [`Machine`](../library/sctp_association/src/lib.rt). | [`graceful_close`, `drain_before_send` and `shutdown_progress`](../library/sctp_association/specs/Lib.antt) require a drained sender for graceful termination and distinguish abort and retry exhaustion. |
| [RFC 3758 §§3.5–3.6](https://www.rfc-editor.org/rfc/rfc3758#section-3.5) and [RFC 6525 §5.2.2](https://www.rfc-editor.org/rfc/rfc6525#section-5.2.2) | [`abandon` and `reset_ready`](../library/sctp_control/src/lib.rt) gate timed skips and stream resets. [`forward` and `reset_stream`](../library/sctp_delivery/src/lib.rt) update receive state. | [`reliable` and `reset_barrier`](../library/sctp_control/specs/Lib.antt) exclude abandonment of reliable data and require the expected request and cumulative TSN coverage before reset. |

### Path health over time

For one path and a fixed error limit, [`sctp_path::replay`](../library/sctp_path/src/lib.rt) applies the same acknowledgement and timeout operations as the engine. The [`history` and `threshold` proofs](../library/sctp_path/specs/Lib.antt) cover every finite sequence of these events. The path is inactive exactly when the consecutive misses since the last credited acknowledgement exceed the limit. `no_unconfirmed_data` requires an acknowledgement before an initially unconfirmed path becomes eligible. `recovery` shows that after an acknowledgement the remaining history behaves as if the path had just been confirmed. The [replay test](../library/sctp_path/src/tests.rt) checks every prefix of all 256 eight-event sequences at limit 2.

Two contracts connect the model to packet handling. [`accept_echo`](../library/sctp_engine/src/policy.rt) consumes the pending probe and restores path health on an exact, timely reply. A rejected reply leaves both unchanged. [`Retained::routed`](../library/sctp_engine/src/retained.rt) can return an encoded DATA packet only for a confirmed, active path. Its `route` contract also checks that the bytes after the common header match the saved chunk at the requested index.

This model assumes that the engine credits acknowledgements to the right path and counts each timer expiration once. The packet and UDP tests exercise that integration. A path health proof alone gives no guarantee that a packet will reach its peer.

### Assumptions and limits

* **Progress depends on the network.** A live transfer needs a stable peer, sufficient receive credit, an active path and serviced timers. Successful rounds must occur before retry exhaustion. The trace abstracts away time, congestion scheduling and the retry limit. It assumes genuine receipts on one ordered stream and excludes interleaving across streams, resets and timed abandonment. Handshake and shutdown progress also require timely responses and a sender that can drain.
* **Proof boundary.** The contracts check particular operations. Packet dispatch, timer scheduling, queues and I/O are exercised together in tests. A proof that every live execution follows the two-peer model remains open. Record availability does not imply that an application calls `pop()`. The [handshake](../library/sctp_engine/src/handshake.rt) uses a fresh per-endpoint key from `/dev/urandom`. The [MAC implementation](../library/sctp_engine/src/cookie.rt) has a known-answer test. Proofs assume correct authentication, peer identification, entropy, allocation and transport behavior. Cryptographic strength and constant-time execution remain outside their scope.
* **Capacity is bounded.** The sender retains up to 64 DATA chunks from one record. Classic DATA records contain 1–16,384 payload bytes. The receive queue has 64 KiB of byte credit. The trace counts logical fragments with non-wrapping indices. Wire TSNs wrap at 32 bits and comparisons rely on the serial half-range assumption. Explicit FORWARD TSN skips have their own contract.
* **Path identity.** The application supplies the initial paths and must verify that they belong to the same peer. The engine does not [derive a peer list from INIT address parameters](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.1.2). The UDP adapter supports [port rebinding and opt-in authenticated address changes](SCTP_MOBILITY.md). A verification tag alone provides no cryptographic peer authentication. The [SCTP-AUTH verifier](../library/sctp_engine/src/auth.rt#L159) checks address-change messages. Ordinary DATA remains unauthenticated. [Legacy NAT traversal](https://www.rfc-editor.org/rfc/rfc6951.html#section-5.7) and per-path MTU discovery are outside this profile. The fixed maximum DATA chunk size is 1,152 bytes, including its 16-byte header.
* **Extensions cover a subset.** Use negotiated timed delivery only for ordered records fitting a single 1,136-byte payload. The deadline is an absolute time in the association's millisecond clock. A reset targets one outgoing stream on a drained association. Support for other reset forms, simultaneous open and association restart is outside this profile.

Use this implementation on a trusted test network. The checks cover selected RFC properties. Full SCTP conformance and end-to-end delivery across arbitrary network failures remain unproved.
