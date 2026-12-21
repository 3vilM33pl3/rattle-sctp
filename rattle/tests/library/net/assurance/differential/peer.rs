// SPDX-License-Identifier: Apache-2.0
// Build with rust-sctp stage1.
#![feature(sctp)]

use std::io;
use std::net::{SctpEventMask, SctpListener};

fn main() -> io::Result<()> {
    let listener = SctpListener::bind("127.0.0.1:29051")?;
    // Enable SCTP_RCVINFO without a second legacy SCTP_SNDRCV message.
    listener.subscribe_events(SctpEventMask::default())?;
    println!("ready");
    assert_eq!(io::stdin().lines().next().unwrap()?, "go");
    let (conn, _) = listener.accept()?;
    println!("accepted");
    let mut buf = [0; 8192];
    loop {
        let message = conn.recv_message(&mut buf)?;
        assert!(message.notification.is_none());
        assert!(!message.flags.truncated && !message.flags.control_truncated);
        if message.len == 0 {
            break;
        }
        assert!(message.flags.end_of_record);
        let info = message.info.expect("SCTP_RCVINFO");
        let seq = if info.flags & 1 != 0 {
            -1
        } else {
            i32::from(info.ssn)
        };
        print!("{} {} {} ", info.stream, seq, u32::from_be(info.ppid));
        for byte in &buf[..message.len] {
            print!("{byte:02x}");
        }
        println!();
    }
    println!("eof");
    Ok(())
}
