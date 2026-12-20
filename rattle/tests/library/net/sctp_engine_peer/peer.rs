// SPDX-License-Identifier: Apache-2.0
// Compile with 3vilM33pl3/rust-sctp's stage1 compiler.
#![feature(sctp)]

use std::io::{self, Read};
use std::net::{SctpEventMask, SctpListener, SctpMultiAddr};
use std::time::Duration;

fn main() -> io::Result<()> {
    let addresses = SctpMultiAddr::new(vec![
        ([127, 0, 0, 1], 29051).into(),
        ([127, 0, 0, 2], 29051).into(),
    ])?;
    let listener = SctpListener::bind_multi(&addresses)?;
    listener.subscribe_events(SctpEventMask { data_io: true, ..Default::default() })?;
    println!("ready");
    let (mut server, _) = listener.accept()?;
    server.set_read_timeout(Some(Duration::from_secs(10)))?;
    let mut bytes = [0; 16384];
    let message = server.recv_message(&mut bytes)?;
    assert!(message.flags.end_of_record);
    assert_eq!(&bytes[..message.len], b"rattle");
    let info = message.info.expect("SCTP_RCVINFO");
    assert_eq!(info.stream, 1);
    // RFC 6458 §5.3.5. Linux delivers the four opaque PPID octets unchanged.
    assert_eq!(info.ppid.to_ne_bytes(), [1, 2, 3, 4]);
    let second = server.recv_message(&mut bytes)?;
    assert!(second.flags.end_of_record);
    assert_eq!(second.len, bytes.len());
    let metadata = second.info.expect("second SCTP_RCVINFO");
    assert_eq!(metadata.stream, 1);
    assert_eq!(metadata.ppid.to_ne_bytes(), [1, 2, 3, 4]);
    for (index, byte) in bytes.iter().enumerate() {
        assert_eq!(*byte, (index % 251) as u8);
    }
    assert_eq!(server.send_with_info(b"rust-sctp", None)?, 9);
    assert_eq!(server.read(&mut bytes)?, 0, "expected EOF after two records");
    Ok(())
}
