// SPDX-License-Identifier: Apache-2.0
// Compile with 3vilM33pl3/rust-sctp's stage1 compiler.
#![feature(sctp)]

use std::io;
use std::net::{SctpEventMask, SctpListener};
use std::time::Duration;

fn main() -> io::Result<()> {
    let listener = SctpListener::bind("127.0.0.1:0")?;
    listener.subscribe_events(SctpEventMask { data_io: true, ..Default::default() })?;
    println!("{}", listener.local_addr()?);
    let (server, _) = listener.accept()?;
    server.set_read_timeout(Some(Duration::from_secs(5)))?;
    let mut buf = [0; 64];
    let record = server.recv_message(&mut buf)?;
    assert!(record.flags.end_of_record);
    assert_eq!(&buf[..record.len], b"rattle");
    let info = record.info.expect("SCTP_RCVINFO");
    assert_eq!(info.stream, 1);
    // rust-sctp exposes the Linux PPID bytes in the native integer.
    assert_eq!(info.ppid.to_ne_bytes(), [1, 2, 3, 4]);
    assert_eq!(server.send_with_info(b"rust-sctp", None)?, 9);
    Ok(())
}
