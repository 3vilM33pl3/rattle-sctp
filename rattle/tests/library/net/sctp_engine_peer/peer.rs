// SPDX-License-Identifier: Apache-2.0
// Compile with 3vilM33pl3/rust-sctp's stage1 compiler.
#![feature(sctp)]

use std::io::{self, Read};
use std::net::{SctpEventMask, SctpListener};
use std::time::Duration;

fn main() -> io::Result<()> {
    let listener = SctpListener::bind("127.0.0.1:29051")?;
    listener.subscribe_events(SctpEventMask { data_io: true, ..Default::default() })?;
    println!("ready");
    let (mut server, _) = listener.accept()?;
    server.set_read_timeout(Some(Duration::from_secs(10)))?;
    let mut bytes = [0; 64];
    let message = server.recv_message(&mut bytes)?;
    assert!(message.flags.end_of_record);
    assert_eq!(&bytes[..message.len], b"rattle");
    let info = message.info.expect("SCTP_RCVINFO");
    assert_eq!(info.stream, 1);
    // RFC 6458 §5.3.5. Linux delivers the four opaque PPID octets unchanged.
    assert_eq!(info.ppid.to_ne_bytes(), [1, 2, 3, 4]);
    assert_eq!(server.send_with_info(b"rust-sctp", None)?, 9);
    assert_eq!(server.read(&mut bytes)?, 0, "expected EOF after one record");
    Ok(())
}
