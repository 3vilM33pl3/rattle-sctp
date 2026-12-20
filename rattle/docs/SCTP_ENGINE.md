# User-space SCTP in Rattle

Use [`sctp_engine`](../library/sctp_engine) to drive an association from Rattle. It handles the handshake, retransmission, records, stream order and shutdown. The [native socket API](SCTP.md) remains available separately in `std::net`. The engine uses `std` for buffers, entropy, clocks and UDP, so importing it back into `std` would introduce a dependency cycle.

## Run the engine

Follow the [bootstrap instructions](SCTP.md#bootstrap-from-scratch) first. From `rattle/`, run the component checks and the deterministic packet tests with the following commands. These tests need no SCTP kernel listener.

```sh
bazel build --define checked=off //library/sctp_engine
bazel test --define checked=off --nocache_test_results \
  //library/sctp_association:sctp_association_test \
  //library/sctp_control:sctp_control_test \
  //library/sctp_delivery:sctp_delivery_test \
  //library/sctp_transport:sctp_transport_test \
  //library/sctp_engine:sctp_engine_test
```

The [packet tests](../library/sctp_engine/src/tests.rt) connect two endpoints using in-memory datagrams and explicit timestamps. For example, `packet_loss_matrix` explores all 256 combinations of DATA and SACK loss over the first four attempts and allows a successful fifth attempt. Other cases exercise TSN wrap, fragmentation, duplicate messages, cookie tampering, path failover and lost shutdown responses.

For a live check, the [Rattle client](../tests/library/net/sctp_engine_peer/src/main.rt) opens a UDP socket and performs the SCTP handshake itself. The [peer script](../tests/library/net/sctp_engine_peer/peers.sh) builds the Rust and Go servers with the supplied toolchains and runs each in a fresh Linux user and network namespace. Both servers use Linux SCTP. The exchange checks stream 1, payload protocol identifier (PPID) `0x01020304`, reply bytes and orderly end of file.

```sh
bazel build --define checked=off //tests/library/net/sctp_engine_peer
tests/library/net/sctp_engine_peer/peers.sh \
  bazel-bin/tests/library/net/sctp_engine_peer/sctp_engine_peer \
  /path/to/rust-sctp/build/host/stage1 /path/to/go-sctp
```

The host needs SCTP with UDP encapsulation, permission to create user and network namespaces, `ip`, and `timeout`. The script sets UDP port 9899 inside each namespace. Use a [rust-sctp](https://github.com/3vilM33pl3/rust-sctp) stage-1 directory containing `bin/rustc` and a [go-sctp](https://github.com/3vilM33pl3/go-sctp) tree containing `bin/go`.

## Drive one association

Add `//library/sctp_engine` and `//library/std` to the target's dependencies, as in the [client BUILD file](../tests/library/net/sctp_engine_peer/BUILD.bazel). Each [`UdpAssociation`](../library/sctp_engine/src/udp.rt) owns one socket and one endpoint. The client fixture uses the following setup inside an `io::Result` function.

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

For a different transport, use [`Endpoint`](../library/sctp_engine/src/lib.rt) directly. Supply a monotonic time in milliseconds to `open`, `send`, `tick`, `input` and `shutdown`. Bind each path index to a prevalidated address for the same peer. Pass a complete SCTP packet to `input(bytes, path, now)` only after matching its network source. Call `tick(now)` even during silence. Drain `take_packet()` after every event and route each `Datagram` to its indicated path. The output queue holds 64 datagrams.

## What the proofs cover

The [whole-record proof](../library/sctp_engine/specs/Lib.antt) starts with an established association. It combines a single-flight loss model with the reassembly proof. Three theorems distinguish safety from conditional progress.

* `exact` says that whenever the modeled exchange succeeds, its output is the concatenation of all fragments in order, whatever the loss schedule.
* `progress` says the exchange succeeds if each fragment has a DATA and SACK round that gets through within its retry budget.
* `reliable_record` applies that condition to arbitrary cut positions in a finite message. The reconstructed bytes equal the original message, including when the TSN wraps between fragments.

This argument assumes a stable receiver, unchanged retransmissions, sufficient receive credit, an available path and serviced timers. It excludes timed abandonment. The live [engine](../library/sctp_engine/src) combines the checked decisions below with packet parsing, queues, timers and I/O. Tests exercise that integration. The model does not prove that every live event follows the modeled schedule or that an application consumes the record.

| Requirement | Executable contract | AnTT evidence |
|---|---|---|
| [RFC 9260 §§4–5](https://www.rfc-editor.org/rfc/rfc9260#section-4) and [§8.5](https://www.rfc-editor.org/rfc/rfc9260#section-8.5) | [`Machine`, `receive` and `execute`](../library/sctp_association/src/lib.rt) separate local requests from tagged network events. | [`handshake_invariant` and `forward_confirmed`](../library/sctp_association/specs/Lib.antt) require evidence of a validated COOKIE ECHO or the ordered active handshake in every finite trace that reaches establishment or shutdown. |
| [RFC 9260 §§5.1.1–5.1.5](https://www.rfc-editor.org/rfc/rfc9260#section-5.1.1) | [`negotiate` and `accept_cookie`](../library/sctp_control/src/lib.rt) limit streams and check authentication and lifetime. | [`fresh_cookie`](../library/sctp_control/specs/Lib.antt) requires a positive authentication result and a timestamp inside the validity interval. |
| [RFC 9260 §§6.2](https://www.rfc-editor.org/rfc/rfc9260#section-6.2) and [6.7](https://www.rfc-editor.org/rfc/rfc9260#section-6.7) | [`Receiver::receive` and `gaps`](../library/sctp_delivery/src/lib.rt) update the receive window and encode inclusive gap offsets. | [`no_replay`, `no_skipped_ack` and `sack_exact`](../library/sctp_delivery/specs/Lib.antt) cover the receipt history and each of the 64 tracked positions. |
| [RFC 9260 §§6.5–6.6](https://www.rfc-editor.org/rfc/rfc9260#section-6.5) and [§6.9](https://www.rfc-editor.org/rfc/rfc9260#section-6.9) | [`ready`, `advance`, `join` and `pop`](../library/sctp_delivery/src/lib.rt) govern sequence numbers, fragment concatenation and application delivery. | [`append_order` and `reconstruct`](../library/sctp_delivery/specs/Lib.antt) describe per-stream order and reassembly of a byte string split at arbitrary cuts. |
| [RFC 9260 §§6.1–6.4](https://www.rfc-editor.org/rfc/rfc9260#section-6.1), [§7.2](https://www.rfc-editor.org/rfc/rfc9260#section-7.2) and [§8.2](https://www.rfc-editor.org/rfc/rfc9260#section-8.2) | [`ack_valid`, `ack_timing`, `increase`, `timeout_window` and `active_path`](../library/sctp_transport/src/lib.rt) check cumulative ACKs, RTT sampling, congestion arithmetic and path selection. | [`ack_exact`, `bounded_backoff`, `ack_bound` and `reliable_progress`](../library/sctp_transport/specs/Lib.antt) cover the single-flight model. |
| [RFC 9260 §§6.1–6.3](https://www.rfc-editor.org/rfc/rfc9260#section-6.1), [§6.5](https://www.rfc-editor.org/rfc/rfc9260#section-6.5), [§6.9](https://www.rfc-editor.org/rfc/rfc9260#section-6.9) and [§9.2](https://www.rfc-editor.org/rfc/rfc9260#section-9.2) | The [sender](../library/sctp_engine/src/sender.rt) calls [`admissible`](../library/sctp_engine/src/policy.rt) to gate new records and [`fragment`](../library/sctp_control/src/lib.rt) to select the next nonempty slice within the payload and credit limits. | [`admission`, `exact`, `progress` and `reliable_record`](../library/sctp_engine/specs/Lib.antt) specify admission and conditional whole-record delivery. |
| [RFC 9260 §9.2](https://www.rfc-editor.org/rfc/rfc9260#section-9.2) | [`transition` and `Machine`](../library/sctp_association/src/lib.rt) take an explicit outstanding-data flag. | [`graceful_close`, `drain_before_send` and `shutdown_progress`](../library/sctp_association/specs/Lib.antt) require a drained sender for graceful termination and distinguish abort and retry exhaustion. |
| [RFC 3758 §§3.5–3.6](https://www.rfc-editor.org/rfc/rfc3758#section-3.5) and [RFC 6525 §5.2.2](https://www.rfc-editor.org/rfc/rfc6525#section-5.2.2) | [`abandon` and `reset_ready`](../library/sctp_control/src/lib.rt) gate timed skips and stream resets. [`forward` and `reset_stream`](../library/sctp_delivery/src/lib.rt) update receive state. | [`reliable` and `reset_barrier`](../library/sctp_control/specs/Lib.antt) exclude abandonment of reliable data and require the expected request and cumulative TSN coverage before reset. |

### Assumptions and limits

* **Progress depends on the network.** The [loss model](../library/sctp_transport/specs/Lib.antt) considers one reliable DATA chunk, stable peer state, available paths and serviced timers. It counts at most one new reception across arbitrary finite loss traces. A successful DATA and SACK round before the retry budget expires gives one reception and an acknowledgement. Handshake and shutdown progress similarly assume the required responses arrive before give-up and that pending data drains.
* **The proof boundary matters.** Callers supply validated events, the outstanding-data flag, clock readings, peer identities and the cookie authentication result. The [handshake](../library/sctp_engine/src/handshake.rt) uses a fresh per-endpoint key from `/dev/urandom`. The [MAC implementation](../library/sctp_engine/src/cookie.rt) has a known-answer test. The proofs assume correct authentication, entropy, memory allocation and transport behavior. They do not establish cryptographic strength, constant-time execution or a production security guarantee.
* **Capacity is bounded.** The sender accepts one record at a time and waits for a cumulative ACK before sending the next DATA chunk. Classic DATA records contain 1–16,384 payload bytes. The receive queue has 64 KiB of byte credit. The receipt history uses transmission sequence numbers (TSNs) lifted into a non-wrapping sequence, with wire arithmetic under the serial half-range assumption. Explicit FORWARD TSN skips have their own contract.
* **Multihoming uses configuration.** Supply 1–16 trusted peer paths. The engine can change paths after a timeout. It relies on the application to validate addresses and does not discover new paths. The fixed maximum DATA chunk size is 1,152 bytes, including its 16-byte header.
* **Extensions cover a subset.** Use negotiated timed delivery only for ordered records fitting a single 1,136-byte payload. The deadline is an absolute time in the association's millisecond clock. A reset targets one outgoing stream on a drained association. Support for other reset forms, simultaneous open and association restart is outside this profile.

Use this implementation on a trusted test network. The checks cover selected RFC properties. Full SCTP conformance and end-to-end delivery across arbitrary network failures remain unproved.
