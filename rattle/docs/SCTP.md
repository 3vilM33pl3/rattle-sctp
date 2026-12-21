# SCTP in this Rattle fork

This fork provides experimental SCTP support for x86-64 Linux. Choose the native socket API or drive an association in Rattle.

* [`library/sctp`](../library/sctp) contains wire-format helpers and associated contracts from [RFC 9260](https://www.rfc-editor.org/rfc/rfc9260). These cover header and chunk parsing, DATA flags, serial-number helpers, and CRC32C packet checksums.
* [`library/std/src/net/sctp.rt`](../library/std/src/net/sctp.rt) and its `sctp/` modules expose native Linux one-to-one and one-to-many endpoints, record boundaries, notifications, multihoming, and selected socket options from [RFC 6458](https://www.rfc-editor.org/rfc/rfc6458). The SCTP state machine, congestion control, retransmission, and association management remain in the Linux kernel.
* [`library/sctp_engine`](../library/sctp_engine) runs the association in user space. Use `Endpoint` for packet-by-packet control or `UdpAssociation` to poll one or more UDP sockets. [Multihoming](SCTP_ENGINE.md#multihoming) supports configured IPv4 and IPv6 paths, heartbeat verification, failover and recovery. The sender accepts one record at a time and can retain up to 64 DATA fragments while waiting for cumulative acknowledgement. The [engine guide](SCTP_ENGINE.md) explains the sliding window, the two-peer delivery proof and its assumptions.

For an introduction to formal verification, follow [one handshake from the RFC to the running code](SCTP_HANDSHAKE.md). The [proof catalogue](SCTP_PROOFS.md) gives shorter explanations by operation and theorem. See [UDP rebinding and authenticated address changes](SCTP_MOBILITY.md) for changing the paths of an open association.

The native socket API adapts [3vilM33pl3/rust-sctp at `b81351507`](https://github.com/3vilM33pl3/rust-sctp/commit/b81351507).

### Which checks require kernel SCTP?

| Fixture | Rattle side | Peer |
|---|---|---|
| [Packet tests](../library/sctp_engine/src/tests.rt) | User-space engine, in-memory datagrams | Rattle user-space engine |
| [UDP loopback](../tests/library/net/sctp_engine_udp.rt) | User-space engine over ordinary UDP | Rattle user-space engine |
| [Two isolated links](SCTP_ENGINE.md#test-failover-on-two-isolated-links) | User-space engine over UDP, primary link taken down and restored | Separate Rattle process in a second network namespace |
| [UDP port rebinding through Linux NAT](SCTP_MOBILITY.md#test-rebinding-through-linux-nat) | User-space engine behind an isolated nftables router | Separate Rattle process in a third network namespace |
| [Failover and 16 KiB loss recovery](SCTP_ENGINE.md#test-loss-recovery-against-linux-sctp) | User-space engine over ordinary UDP | Rust and Go servers, both using Linux SCTP with UDP encapsulation |
| [Four-receiver comparison](SCTP_ASSURANCE.md#compare-four-receivers) | User-space sender over UDP | Rattle user-space receiver and three Linux SCTP receivers through C, Rust and Go |
| [Native interoperation](../tests/library/net/sctp_interop/run.sh) | Native Linux SCTP socket | Rust server using Linux SCTP |

## Bootstrap from scratch

Build the modified Rattle toolchain before building the SCTP targets. Using an existing compiler needs x86-64 Linux with AVX2, 16 GiB of memory, about 10 GB of disk, network access, and gcc. A source bootstrap needs 32 GiB of memory. Install [Bazelisk](https://bazel.build/install/bazelisk) on `PATH` as `bazel`. The bootstrap also needs [rustup](https://rustup.rs), Bash 4.4 or later, GNU coreutils 8.31 or later, and the x86 model in `../x86-model`. Run the following from `rattle`.

```sh
(cd ../antt && rustup target add x86_64-unknown-linux-musl)
./bootstrap.sh
```

This is the normal source bootstrap and can take hours. If an existing `rattle/build/rattle` is available, the incremental form is `./bootstrap.sh build/rattle`. The bootstrap must include the current Rattle, standard-library, SCTP, and AnTT logic sources. Do not use a stale compiler or a previously generated library artifact when evaluating a modified logic file.

## Build

From `rattle`, build the wire helpers, native socket API and user-space engine together.

```sh
bazel build --define checked=off //library/sctp //library/std //library/sctp_engine //library/sctp_lifecycle
```

## Tests

Run these tests from `rattle` after bootstrapping.

```sh
bazel test --define checked=off //library/sctp:sctp_test
bazel test --define checked=off //library/sctp_window:sctp_window_test
bazel test --define checked=off //library/sctp_exchange:sctp_exchange_test
bazel test --define checked=off //library/sctp_path:sctp_path_test
bazel test --define checked=off //library/sctp_lifecycle:sctp_lifecycle_test
bazel test --define checked=off //library/sctp_engine:sctp_engine_test
bazel test --define checked=off //tests/library/net:sctp_engine_udp_test
bazel test --define checked=off //tests/library/net:sctp_loopback_test
bazel test --define checked=off //library/std/tests/sctp_options:sctp_options_test
bazel test --define checked=off //compiler/backend/refinement/linux:linux_test
bazel test --define checked=off //compiler/backend/refinement/linux/tests:linux_tests_test
```

The [engine tests](SCTP_ENGINE.md#run-the-engine) simulate loss and reordering in memory without a Linux SCTP listener. The [engine UDP test](../tests/library/net/sctp_engine_udp.rt) uses ordinary IPv4 and IPv6 sockets with Rattle at both ends. The native loopback tests require Linux SCTP and loopback access. They cover one-to-one and one-to-many associations, IPv4/IPv6, record boundaries, shutdown notifications, multihoming, and selected option behavior. `sctp_options` exercises option layouts and rejects oversized variable-length inputs.

The unified entry point requires Python 3.9 or newer for the [RFC matrix check](#proof-to-rfc-map). It also rechecks the SCTP specifications and the Linux request rules without the AnTT cache, builds the local libraries and runs the grouped test targets.

```sh
tests/library/net/check-sctp.sh
tests/library/net/check-sctp.sh --udp
tests/library/net/check-sctp.sh --nat
tests/library/net/check-sctp.sh --assurance
tests/library/net/check-sctp.sh --rust-stage1 /path/to/rust-sctp/build/host/stage1
tests/library/net/check-sctp.sh --udp --rust-stage1 /path/to/rust-sctp/build/host/stage1 --go-root /path/to/go-sctp
```

Use either `--udp` or `--nat` independently, or combine them in one run.

* `--assurance` adds the [proof mutations and Lean 4 comparison](SCTP_ASSURANCE.md#run-the-checks). With both peer paths it also runs the [four-receiver comparison](SCTP_ASSURANCE.md#compare-four-receivers), including the [post-accept observation](SCTP_ASSURANCE.md#a-lost-cookie-ack-after-accept).
* `--udp` runs the native UDP encapsulation fixture and the [two-link user-space failover test](SCTP_ENGINE.md#test-failover-on-two-isolated-links) in isolated network namespaces.
* `--nat` exercises [a UDP port change through a Linux nftables router](SCTP_MOBILITY.md#test-rebinding-through-linux-nat). To run just this check, use `tests/library/net/sctp_nat/run.sh`.
* `--rust-stage1 PATH` builds and runs the native Rust interoperation peer with `PATH/bin/rustc`. Supplying both `--rust-stage1` and `--go-root` adds [failover and 16 KiB loss recovery](SCTP_ENGINE.md#test-loss-recovery-against-linux-sctp) against the Rust and Go peers.

The entry point uses Bazel's `--define checked=off` for local checking and `--nocache_test_results` to rerun the test actions.

To run only the native Rust fixture, first build the referenced rust-sctp fork and pass its stage-1 directory.

```sh
tests/library/net/sctp_interop/run.sh \
  /path/to/rust-sctp/build/host/stage1
```

The fixture exchanges data on stream 1, checks the PPID `0x01020304`, and sends a reply in the opposite direction. It needs a Linux kernel with SCTP enabled and a supplied rust-sctp stage-1 compiler and its libraries. The supplied stage1 need not have been built from the reference commit above. The script compiles the Rust peer with whichever stage1 directory you provide.

For explicit UDP encapsulation, [`set_remote_udp_encaps_port`](../library/std/src/net/sctp/options.rt) follows [RFC 6951](https://www.rfc-editor.org/rfc/rfc6951). Call it before connecting. Run the dedicated fixture from `rattle`.

```sh
tests/library/net/sctp_udp/run.sh
```

This fixture requires a new Linux user and network namespace. The script brings up loopback and configures Linux's SCTP UDP listener inside that namespace. The namespace prevents it from changing the host's listener. It observes both IPv4 and IPv6 UDP-encapsulated DATA and rejects a native, unencapsulated fallback.

To check all ten SCTP models, run the following from `rattle/` after bootstrapping.

```sh
(
    set -e
    for crate in sctp sctp_association sctp_control sctp_delivery sctp_transport \
                 sctp_window sctp_exchange sctp_path sctp_engine sctp_lifecycle; do
        (cd "library/$crate" && ../../build/cargo/release/antt check --no-cache specs)
    done
)
```

These commands check each `specs/` directory. Run the Bazel build to check the Rattle implementations against their contracts. Linux SCTP remains outside the proof boundary.

## Proof to RFC map

The [machine-readable matrix](../tests/library/net/coverage/requirements.csv) indexes requirement keywords in RFCs 3758, 4895, 5061, 6525, 6951 and 9260. The [inventory guide](../tests/library/net/coverage/README.md) explains how to reproduce it from the RFC Editor texts. For each mapped occurrence, read the scope before following its implementation, test and optional proof links. A single requirement can span several occurrences. Row counts alone cannot establish conformance.

The [offline checker](../tests/library/net/coverage/check.py) also runs the [proof catalogue audit](../tests/library/net/coverage/catalogue.py) automatically. The [catalogue](SCTP_PROOFS.md) currently covers 293 symbols across the SCTP libraries, including 151 total functions and 142 named theorems. The audit checks each source link against the declaration's file, name and line number. Each row needs an explanation and an RFC section or appendix anchor. The audit checks the link format offline. It cannot establish that a theorem proves the cited requirement.

From `rattle/`, run the offline reference check with Python 3. Supply a baseline commit with `--base` to detect removed entries, downgraded coverage and missing proof links. The [CI workflow](../../.github/workflows/sctp-coverage.yml) checks the inventory, verifies evidence references and runs AnTT on the SCTP specifications. Use the local build and tests above to check executable contracts and exercise packet handling.

```sh
python3 tests/library/net/coverage/check.py
python3 tests/library/net/coverage/check.py --base origin/main
```

For association establishment, delivery, path verification, retransmission, shutdown and extensions, see the [engine proof map](SCTP_ENGINE.md#what-the-proofs-cover). The table below covers wire helpers and native sockets. Some rows point to runtime tests. These checks cover selected properties and leave overall RFC conformance open.

| RFC section | Rattle source | Model or proof pointer |
|---|---|---|
| [RFC 1982 §3.2](https://www.rfc-editor.org/rfc/rfc1982#section-3.2) and [RFC 9260 §1.6](https://www.rfc-editor.org/rfc/rfc9260#section-1.6) | [`tsn_before`](../library/sctp/src/lib.rt#L19) | [`before`](../library/sctp/specs/Lib.antt#L8) and [`serial_asymmetric` plus `half_range`](../library/sctp/specs/Lib.antt#L89) |
| [RFC 9260 §3.2](https://www.rfc-editor.org/rfc/rfc9260#section-3.2) | [`padded_length` and `parse_chunk`](../library/sctp/src/lib.rt#L28) | [`padded`, `extent_bounds`, and `chunk_progress`](../library/sctp/specs/Lib.antt#L16) and [`padded_length-default_tactic`](../library/sctp/proofs/Lib.antt#L4) |
| [RFC 9260 §3.3.1](https://www.rfc-editor.org/rfc/rfc9260#section-3.3.1) | [`data_flags` and `parse_data`](../library/sctp/src/lib.rt#L171) | [`has_data` and `nonempty_data`](../library/sctp/specs/Lib.antt#L45) |
| [RFC 9260 Appendix A](https://www.rfc-editor.org/rfc/rfc9260#appendix-A) and [§6.8](https://www.rfc-editor.org/rfc/rfc9260#section-6.8) | [`crc32c` and `packet_checksum`](../library/sctp/src/lib.rt#L234) | [`crc_bit`, `packet_crc`, and `masked_packet`](../library/sctp/specs/Lib.antt#L48) plus [`update_crc`](../library/sctp/proofs/Invariants.antt#L4) |
| [RFC 6458 §3.1.4](https://www.rfc-editor.org/rfc/rfc6458#section-3.1.4) and [§6](https://www.rfc-editor.org/rfc/rfc6458#section-6) | [`flags`, `receive`, and `SctpNotification::parse`](../library/std/src/net/sctp/record.rt#L45) | [`sctp_loopback.rt`](../tests/library/net/sctp_loopback.rt#L27) exercises record boundaries and shutdown notifications |
| [RFC 6458 §8.1.31](https://www.rfc-editor.org/rfc/rfc6458#section-8.1.31) | [`SctpSendInfo`](../library/std/src/net/sctp/options.rt#L27) and [`send`](../library/std/src/net/sctp/options/encoding.rt#L49) | [`sctp_options`](../library/std/tests/sctp_options/src/main.rt#L24) |
| [RFC 6458 §8.1.9](https://www.rfc-editor.org/rfc/rfc6458#section-8.1.9) and [§8.3.1](https://www.rfc-editor.org/rfc/rfc6458#section-8.3.1) | [`set_primary_addr` and `set_peer_primary_addr`](../library/std/src/net/sctp/options.rt#L317) with [`primary`](../library/std/src/net/sctp/options/encoding.rt#L107) | [`Sctp.antt`](../library/std/proofs/Sctp.antt#L1) |
| [RFC 6951 §5](https://www.rfc-editor.org/rfc/rfc6951#section-5) | [`set_remote_udp_encaps_port`](../library/std/src/net/sctp/options.rt#L255) with [`udp_port`](../library/std/src/net/sctp/options/encoding.rt#L120) | [`Sctp.antt`](../library/std/proofs/Sctp.antt#L20) and [`sctp_udp`](../tests/library/net/sctp_udp/src/main.rt#L9) |

## Native socket example

This example sends one record over a local one-to-one association.

```rattle
#![dialect(Rust)]

use std::io::{self, Read};
use std::net::{SctpListener, SctpStream};

fn main() -> io::Result<()> {
    let listener = SctpListener::bind("127.0.0.1:0")?;
    let client = SctpStream::connect(listener.local_addr()?)?;
    let (mut server, _) = listener.accept()?;
    client.send(b"hello")?;
    let mut bytes = [0; 5];
    server.read_exact(&mut bytes)?;
    Ok(())
}
```

For message metadata, set a default [`SctpSendInfo`](../library/std/src/net/sctp/options.rt) on an endpoint. Its `ppid` field is supplied in host order and encoded to Linux's wire order by the wrapper. The current receive API reports record flags and notifications, but does not return receive control-message metadata.

## Native API scope and assumptions

The wire crate contains local arithmetic and bounds contracts for the helpers it contains. The kernel-backed layer relies on foreign Linux calls and on the kernel's SCTP implementation. Kernel ABI layouts, socket-option numbers, native byte order, address encoding, scheduler behavior, and the host's SCTP configuration are external assumptions and are not checked by Rattle at runtime.

* Native sockets require Linux SCTP. UDP encapsulation is opt-in under RFC 6951. Applications select the [user-space engine](SCTP_ENGINE.md) explicitly. Native sockets never switch backends automatically.
* The receive path currently does not expose SCTP receive control messages, including `SCTP_RCVINFO`. The public send path has no per-send ancillary-info API. Use endpoint defaults where supported.
* Requesting data-I/O metadata can therefore make Linux set `MSG_CTRUNC`. The receive API exposes the control-truncated flag but cannot recover the omitted cmsg.
* The exposed options are a selected Linux and [RFC 6458](https://www.rfc-editor.org/rfc/rfc6458) surface. They include partial-reliability policies from [RFC 3758](https://www.rfc-editor.org/rfc/rfc3758) and [RFC 7496](https://www.rfc-editor.org/rfc/rfc7496), stream scheduling from [RFC 8260](https://www.rfc-editor.org/rfc/rfc8260), and AUTH key setup from [RFC 4895](https://www.rfc-editor.org/rfc/rfc4895). Unsupported options and platform variants are outside this implementation.
* SCTP serial-number reasoning follows [RFC 1982](https://www.rfc-editor.org/rfc/rfc1982). The repository does not provide a proof of the complete SCTP protocol, Linux's implementation, or end-to-end network behavior.

Use these research-preview targets only on a trusted, suitably configured Linux host.
