# UDP rebinding and authenticated address changes

A long-lived [user-space SCTP association](SCTP_ENGINE.md) can keep its streams open while a route changes. Choose the operation by what changed at the peer.

| What changed | What to do |
|---|---|
| A NAT assigned a new UDP source port to a known IP | Keep polling. [`UdpAssociation`](../library/sctp_engine/src/udp.rt) learns the port by default. Inspect `peer_addr(path)` for the current destination. |
| An interface gained a new IP that the peer can reach | Enable address configuration (ASCONF) on both ends **before INIT**. Add the address while the old route works, confirm the new path, then ask the peer to prefer it. |
| A configured path went down | Use [multihoming and failover](SCTP_ENGINE.md#multihoming). Temporary loss needs no change to the address list. |

The application supplies the initial sockets and peer addresses. Both endpoints need a way to reach each other before either mechanism can help. These operations belong to the UDP adapter. The [native Linux socket API](SCTP.md) has a separate implementation.

## When a UDP port changes

Suppose path 0 sends to `192.0.2.7:45000` and a packet arrives from `192.0.2.7:46000`. Once the adapter accepts the new mapping, its next reply on that path goes to port 46000. The inner SCTP ports, peer IP and path index stay the same. See [RFC 6951 §5.1](https://www.rfc-editor.org/rfc/rfc6951.html#section-5.1) and [§5.4](https://www.rfc-editor.org/rfc/rfc6951.html#section-5.4).

1. The adapter first looks for an exact match on the receiving socket and remote address, including the port. A port change requires **one** remaining candidate on that socket with the same peer IP. Two paths to that IP on different ports would make a third port ambiguous.
2. The [packet checks](../library/sctp_engine/src/packet.rt) cover the inner ports, CRC32c and chunk framing. The association must be in a state from COOKIE-WAIT through SHUTDOWN-ACK-SENT. The new port must be nonzero and the packet must carry the current nonzero local verification tag.
3. INIT and reflected ABORT or SHUTDOWN COMPLETE packets cannot update the mapping. A packet starting with AUTH has to pass authentication too. See [RFC 9260 §8.5](https://www.rfc-editor.org/rfc/rfc9260.html#section-8.5) and the [tag exceptions in §8.5.1](https://www.rfc-editor.org/rfc/rfc9260.html#section-8.5.1).

**Pin ports with `set_rebinding(false)`** where a port change should require operator action. This setting is independent of ASCONF. Ordinary DATA can refresh a mapping even when ASCONF is enabled. A verification tag and CRC provide no cryptographic evidence of peer identity.

### Test rebinding through Linux NAT

After [bootstrapping Rattle](SCTP.md#bootstrap-from-scratch), run the [NAT fixture](../tests/library/net/sctp_nat/run.sh) from `rattle/`. To include it in the [full suite](SCTP.md#tests), pass `--nat` to `tests/library/net/check-sctp.sh`.

```sh
tests/library/net/sctp_nat/run.sh
```

Use a Linux host with user and network namespaces, virtual Ethernet pairs, nftables support for source NAT and connection tracking zones, and the `nft`, `ip`, `unshare`, `nsenter` and `timeout` commands. The script creates three network namespaces for a client, router and server. All interface, route, forwarding and firewall changes stay inside them. The [two Rattle processes](../tests/library/net/sctp_nat/src/main.rt) use ordinary UDP sockets and need no kernel SCTP listener.

The client keeps the same socket at `192.0.2.1:9899` and the same association to `198.51.100.2:9899`. The router applies stateful source NAT (SNAT) to change the port seen by the server.

| Ordered record on stream 1 | Bytes echoed | Router connection tracking zone | Server's `peer_addr(0)` |
|---|---|---|---|
| 0 | 96 | 1 | `198.51.100.1:40001` |
| 1 | 4,097 | 2 | `198.51.100.1:40002` |

After the first echo, the client pauses. The router switches both directions to a fresh conntrack zone and drops replies to the old port. This forces a new mapping even if Linux still remembers the first one. The second echo tests whether the server learned where to send replies. Look for both translated addresses in the server log and `shutdown complete` from each process. The fixture also checks payloads, stream sequence numbers and payload protocol IDs in both directions.

This test covers IPv4 port rebinding with a known starting mapping. It leaves public address discovery, migration to a different public IP and ASCONF through a translator untested.

## Opt in before the handshake

ASCONF is **off by default**. Provision the same nonempty secret and nonzero 16-bit key ID on both endpoints through a trusted channel. Call `enable_asconf(id, key)?` once on each fresh association before the active side calls `open()` or the passive side polls. Check the returned boolean. A zero ID, empty key, repeat configuration or late call returns `false`. An entropy read failure propagates as an I/O error. To change keys, establish a fresh association.

After establishment, check `supports_asconf()`. A peer that omits the extension can still establish a base association. An enabled endpoint rejects an offer advertising address changes without compatible AUTH, as required for safe negotiation by [RFC 5061 §6](https://www.rfc-editor.org/rfc/rfc5061.html#section-6). Successful negotiation alone gives no assurance that the secrets or IDs match. A mismatch surfaces when a protected packet fails verification.

### What the key protects

The [handshake](../library/sctp_engine/src/handshake.rt) advertises AUTH, ASCONF and ASCONF-ACK. Each end supplies a 32-byte RANDOM, a CHUNKS list covering both address chunks and an HMAC-ALGO list offering SHA-256 (ID 3). The responder binds the peer's negotiated parameters into its [authenticated state cookie](SCTP_HANDSHAKE.md#who-checks-the-cookie). The endpoint-pair secret stays local. The [AUTH implementation](../library/sctp_engine/src/auth.rt) appends the two unpadded parameter vectors to the secret in ascending numeric order to derive the association key. See [RFC 4895 §3](https://www.rfc-editor.org/rfc/rfc4895.html#section-3) and [§6.1](https://www.rfc-editor.org/rfc/rfc4895.html#section-6.1).

The packet contains a 40-byte [AUTH chunk](https://www.rfc-editor.org/rfc/rfc4895.html#section-5.1) followed by exactly one ASCONF or ASCONF-ACK. HMAC-SHA-256 covers AUTH with its digest field zeroed and the following chunk including padding. The SCTP common header is checked separately. See [RFC 4895 §6.2](https://www.rfc-editor.org/rfc/rfc4895.html#section-6.2) and [§6.3](https://www.rfc-editor.org/rfc/rfc4895.html#section-6.3).

This profile has **no SHA-1 fallback**, although [RFC 4895 §3.3](https://www.rfc-editor.org/rfc/rfc4895.html#section-3.3) requires SHA-1 support. It leaves DATA and other control chunks unauthenticated and provides no encryption. Use separate protection for sensitive traffic. Full RFC conformance and interoperability with arbitrary SCTP-AUTH peers remain unclaimed.

## Add an address and move replies to it

Here A adds `127.0.0.3` while keeping `127.0.0.1` available. B starts on `127.0.0.2`. Each has one path initially, so both allocate slot 1 for the new path. In general, path numbers are local. Use the returned `AddressResult.path` on A and look up the new destination with `peer_addr` on B.

This loopback example takes the pre-shared key as an argument. It uses assertions and a deadline like the [UDP test](../tests/library/net/sctp_engine_udp.rt). Run it in the Rust dialect with dependencies on `//library/std` and `//library/sctp_engine`.

```rattle
use std::io;
use std::net::UdpSocket;
use sctp_engine::UdpAssociation;

fn move_replies(key: &[u8]) -> io::Result<()> {
    let a0 = UdpSocket::bind("127.0.0.1:0")?;
    let b0 = UdpSocket::bind("127.0.0.2:0")?;
    let src = a0.local_addr()?;
    let dst = b0.local_addr()?;
    let mut a = UdpAssociation::new(a0, vec![dst], 5010, 5020, 2)?;
    let mut b = UdpAssociation::new(b0, vec![src], 5020, 5010, 2)?;
    assert!(a.enable_asconf(3, key)?);
    assert!(b.enable_asconf(3, key)?);
    assert!(a.open());
    while !a.endpoint().established() || !b.endpoint().established() {
        assert!(a.now() < 5000);
        a.poll()?;
        b.poll()?;
    }
    assert!(a.supports_asconf() && b.supports_asconf());

    let a1 = UdpSocket::bind(("127.0.0.3", src.port()))?;
    let added = a1.local_addr()?;
    assert!(a.add_address(a1)?);
    while a.address_pending() {
        assert!(a.now() < 9000);
        a.poll()?;
        b.poll()?;
    }
    let result = a.take_address_result().unwrap();
    assert!(result.cause == 0 && result.address == added.ip());
    assert_eq!(b.peer_addr(1), Some(added));
    while !a.path_active(result.path) || !b.path_active(1) {
        assert!(a.now() < 12000);
        a.poll()?;
        b.poll()?;
    }
    assert!(a.request_primary(result.path)?);
    while a.address_pending() {
        assert!(a.now() < 15000);
        a.poll()?;
        b.poll()?;
    }
    assert_eq!(a.take_address_result().unwrap().cause, 0);
    assert_eq!(b.primary(), 1);
    Ok(())
}
```

An ADD acknowledgement means the peer accepted the address. Both ends still need to verify reachability. The receiver installs the path as **UNCONFIRMED**, and the sender installs its socket only after a matching successful acknowledgement. Each end then uses a [heartbeat with a fresh nonce](../library/sctp_engine/src/heartbeat.rt) to confirm its own path under [RFC 9260 §5.4](https://www.rfc-editor.org/rfc/rfc9260.html#section-5.4). Keep polling until the path is active before selecting it. On separate hosts, allow for the peer's probe to finish independently.

### Change one thing at a time

The [address operations](../library/sctp_engine/src/asconf.rt) require an established, idle association with a usable route and an empty output queue. Finish outstanding DATA or stream resets first. An `Ok(true)` queues a request. On `Ok(false)`, check the following constraints before trying again.

| Call on A | Effect and limits |
|---|---|
| `add_address(socket)?` | Pass a socket bound to a distinct concrete unicast IP in the current route's address family and on the **same local UDP port**. The call takes ownership even on refusal. B pairs the new IP with the UDP source port it observed on the request. There are at most 16 path slots. Retired slots can be reused. |
| `request_primary(path)?` | Ask B to prefer the local IP used by A on this active path. B needs a unique, active path to that IP. To change A's own preference, use `a.set_primary(path)`. See [RFC 5061 §5.4](https://www.rfc-editor.org/rfc/rfc5061.html#section-5.4). |
| `delete_address(path)?` | Select a local socket used by just this path. Keep another active route to send the request. A stops sending from the address immediately and restores the path on refusal. B will refuse removal of its last peer IP or the source IP of the request. See [RFC 5061 §5.3](https://www.rfc-editor.org/rfc/rfc5061.html#section-5.3). |

Keep calling `poll()` on both ends. While `address_pending()` is true, another local change and `shutdown()` return false. Enforce an application deadline. A terminal endpoint also clears the pending indication and can leave no result, so check `endpoint().finished()` before assuming the peer replied. Consume `take_address_result()` before submitting the next change. It returns the change, address, local path and peer cause. Zero means success. A nonzero cause reports refusal. For example, on resource shortage (`0x00a1`), drain traffic and check path capacity before retrying. See [RFC 5061 §4.3](https://www.rfc-editor.org/rfc/rfc5061.html#section-4.3).

To retire the old interface in the example, first verify delivery over the new one, drain pending DATA, then call `a.delete_address(0)?` and check its result the same way. Keep the old interface configured until the peer acknowledges the deletion. While DELETE is pending, A accepts in-flight DATA from the existing peer IP and port on that socket and ignores packets containing ABORT. See [RFC 5061 §5.3 rule F4](https://www.rfc-editor.org/rfc/rfc5061.html#section-5.3) and the [ABORT example in §5.3.1](https://www.rfc-editor.org/rfc/rfc5061.html#section-5.3.1).

**Check routability before ADD.** This profile sends explicit IP addresses. If an advertised IP would require translation or a middlebox assigns unrelated ports to each interface, use independently configured paths or reconnect with reachable addresses. Wildcard address changes for [legacy NAT traversal under RFC 6951 §5.7](https://www.rfc-editor.org/rfc/rfc6951.html#section-5.7) are outside this profile.

## Loss, duplicates and conflicting changes

The sender starts the ASCONF serial at its initial TSN and increments it once per request with 32-bit wraparound. The serial doubles as the single operation's correlation ID. On T4 expiry the sender accounts for a path miss and retries the **same authenticated request** on an active path if available. The timer uses the selected path's retransmission timeout. Repeated failures can end the association. See [RFC 5061 §5.1](https://www.rfc-editor.org/rfc/rfc5061.html#section-5.1).

The receiver requires a confirmed ingress path, negotiated support, valid SCTP header and valid AUTH. It processes one operation for the expected serial, caches its authenticated reply and advances the expected serial. A duplicate matching that cache gets the same reply, avoiding a second mutation after a lost ACK. Other out-of-sequence requests are ignored. Multi-operation requests are discarded in full. A concurrent local change or busy endpoint can cause a resource refusal. Coordinate changes between endpoints to avoid this. See [RFC 5061 §5.2](https://www.rfc-editor.org/rfc/rfc5061.html#section-5.2).

## What the evidence covers

**Contracts.** The total functions in [`mobility.rt`](../library/sctp_engine/src/mobility.rt) have narrow, checkable guarantees.

* `port_change` returns exactly the conjunction of enabled policy, unique candidate, permitted state, packet validity, matching nonzero tag and nonzero port.
* `auth_header` accepts exactly when at least 40 bytes are available and the header specifies AUTH (type 15), length 40, the configured nonzero key ID and HMAC-SHA-256 (ID 3). The MAC check follows separately.
* `request_action` rejects unauthenticated input. An authenticated, expected serial selects processing. Replay requires authenticated input, a cache hit and a different serial.
* `ack_action` selects completion exactly when the ACK is authenticated, matches the pending serial and passes correlation checks. Its `required_abort` clause covers an authenticated ACK when nothing is pending. If the ACK serial equals the next unsent serial or lies less than half the 32-bit sequence space ahead of it, the decision must be to abort. This is [RFC 5061 §5.3 rule F0](https://www.rfc-editor.org/rfc/rfc5061.html#section-5.3).
* `cookie_binding` requires a valid MAC, matching signed ports, tag and initial TSN, an in-range original path and a nonfuture issue time for either acceptance or a stale-cookie report. A valid binding expires after 60 seconds.
* `deletion` permits removal only with at least one other address and a target distinct from the source. Its contract also specifies the last-address and source-address error codes.

**Executable checks.** After [bootstrap](SCTP.md#bootstrap-from-scratch), run these commands from `rattle/`.

```sh
bazel build --define checked=off //library/sctp_engine
bazel test --define checked=off --nocache_test_results \
  //library/sctp_engine:sctp_engine_test \
  //tests/library/net:sctp_engine_udp_test
```

The [AUTH tests](../library/sctp_engine/src/auth_tests.rt) check independent HMAC vectors, offer negotiation, cookie tampering, mismatched keys and malformed packets. The [UDP fixture](../tests/library/net/sctp_engine_udp.rt) runs two Rattle endpoints. `port_rebinding` checks IPv4 and IPv6, a bad CRC, a wrong tag with a repaired CRC, port pinning and a SACK reaching the new port. `dynamic_addresses` checks IPv4 ADD, tampering, lost ACK, T4 retransmission, cached reply, path confirmation, primary selection, DATA delivery, in-flight DATA and ABORT during deletion, and shutdown.

**Trust and limits.** The contracts assume the caller supplies accurate facts about the socket, packet, authentication, cached serial and address count. Tests exercise how the adapter assembles those facts and updates paths. The contracts and fixtures give no general guarantee of cryptographic strength, key secrecy, entropy quality, timer progress or delivery through other NAT implementations. Validate the intended network and peer implementation before relying on mobility. See the [engine proof boundaries](SCTP_ENGINE.md#what-the-proofs-cover).
