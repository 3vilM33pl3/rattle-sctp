# SCTP in this Rattle fork

This is experimental SCTP support for x86-64 Linux. It has two layers.

* [`library/sctp`](../library/sctp) contains wire-format helpers and associated contracts from [RFC 9260](https://www.rfc-editor.org/rfc/rfc9260): header and chunk parsing, DATA flags, serial-number helpers, and CRC32C packet checksums.
* [`library/std/src/net/sctp.rt`](../library/std/src/net/sctp.rt) and its `sctp/` modules expose native Linux one-to-one and one-to-many endpoints, record boundaries, notifications, multihoming, and selected socket options from [RFC 6458](https://www.rfc-editor.org/rfc/rfc6458). The SCTP state machine, congestion control, retransmission, and association management remain in the Linux kernel.

The implementation is a fork-side adaptation of [3vilM33pl3/rust-sctp at `b81351507`](https://github.com/3vilM33pl3/rust-sctp/commit/b81351507). The interop fixture compares a Rattle endpoint with that fork's stage-1 compiler, not with an independently implemented SCTP stack.

## Bootstrap from scratch

Build the modified Rattle toolchain before building the SCTP targets. The host needs x86-64 Linux with AVX2, 16 GiB of memory, about 10 GB of disk, network access, and gcc. Install [Bazelisk](https://bazel.build/install/bazelisk) on `PATH` as `bazel`. The bootstrap also needs [rustup](https://rustup.rs), Bash 4.4 or later, GNU coreutils 8.31 or later, and the x86 model in `../x86-model`. From `rattle` run:

```sh
(cd ../antt && rustup target add x86_64-unknown-linux-musl)
./bootstrap.sh
```

This is the normal source bootstrap and can take hours. If an existing `rattle/build/rattle` is available, the incremental form is `./bootstrap.sh build/rattle`. The bootstrap must include the current Rattle, standard-library, SCTP, and AnTT logic sources. Do not use a stale compiler or a previously generated library artifact when evaluating a modified logic file.

## Build

From `rattle`, build the SCTP and standard-library crates with:

```sh
bazel build //library/sctp //library/std
```

## Tests

Use these commands from `rattle` after bootstrapping:

```sh
bazel test --define checked=off //library/sctp:sctp_test
bazel test --define checked=off //tests/library/net:sctp_loopback_test
bazel test --define checked=off //library/std/tests/sctp_options:sctp_options_test
bazel test --define checked=off //compiler/backend/refinement/linux:linux_test
bazel test --define checked=off //compiler/backend/refinement/linux/tests:linux_tests_test
```

The loopback tests cover one-to-one and one-to-many associations, IPv4/IPv6, record boundaries, shutdown notifications, multihoming, and selected option behavior. `sctp_options` exercises option layouts and rejects oversized variable-length inputs. The test definitions require Linux SCTP and loopback access.

For cross-compiler interoperation, first build the referenced rust-sctp fork and pass its stage-1 directory:

```sh
tests/library/net/sctp_interop/run.sh \
  /path/to/rust-sctp/build/host/stage1
```

The fixture exchanges data on stream 1, checks the PPID `0x01020304`, and sends a reply in the opposite direction. It needs a Linux kernel with SCTP enabled and a supplied rust-sctp stage-1 compiler and its libraries. The supplied stage1 need not have been built from the reference commit above. The script compiles the Rust peer with whichever stage1 directory you provide.

For explicit UDP encapsulation, [`set_remote_udp_encaps_port`](../library/std/src/net/sctp/options.rt) follows [RFC 6951](https://www.rfc-editor.org/rfc/rfc6951). Run the dedicated fixture from `rattle/`:

```sh
tests/library/net/sctp_udp/run.sh
```

This fixture requires a new Linux user and network namespace. The script brings up loopback and configures Linux's SCTP UDP listener inside that namespace; the namespace prevents it from changing the host's listener. It observes both IPv4 and IPv6 UDP-encapsulated DATA and rejects a native, unencapsulated fallback.

The wire-model check is separate from the kernel-backed implementation tests. From `rattle/`, check the AnTT specifications directly with:

```sh
cd library/sctp && ../../build/cargo/release/antt check --no-cache specs
```

This command checks the model in `specs/`; it does not establish correctness of the native socket wrapper or of the Linux kernel.

## Small example

The standard-library endpoint API is intentionally close to the existing TCP-style API:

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

## Scope and assumptions

This is not a complete SCTP protocol implementation or a full protocol proof. The wire crate contains local arithmetic and bounds contracts for the helpers it contains; the kernel-backed layer relies on foreign Linux calls and on the kernel's SCTP implementation. Kernel ABI layouts, socket-option numbers, native byte order, address encoding, scheduler behavior, and the host's SCTP configuration are external assumptions and are not checked by Rattle at runtime.

In particular:

* Linux SCTP is a hard dependency. UDP encapsulation is opt-in through RFC 6951; there is no automatic user-space fallback and no user-space SCTP implementation in this fork.
* The receive path currently does not expose SCTP receive control messages (including `SCTP_RCVINFO`), and the public send path has no per-send ancillary-info API; use endpoint defaults where supported.
* Requesting data-I/O metadata can therefore make Linux set `MSG_CTRUNC`; the receive API exposes the control-truncated flag but cannot recover the omitted cmsg.
* The exposed options are a selected Linux/RFC 6458 surface, plus partial-reliability policies from [RFC 3758](https://www.rfc-editor.org/rfc/rfc3758) and [RFC 7496](https://www.rfc-editor.org/rfc/rfc7496), stream scheduling from [RFC 8260](https://www.rfc-editor.org/rfc/rfc8260), and AUTH key setup from [RFC 4895](https://www.rfc-editor.org/rfc/rfc4895). Unsupported options and platform variants are outside this slice.
* SCTP serial-number reasoning follows [RFC 1982](https://www.rfc-editor.org/rfc/rfc1982), but the repository does not provide a proof of the complete SCTP protocol, Linux's implementation, or end-to-end network behavior.

Treat these targets as research-preview experiments on a trusted, suitably configured Linux host, not as a portable or security-audited SCTP stack.
