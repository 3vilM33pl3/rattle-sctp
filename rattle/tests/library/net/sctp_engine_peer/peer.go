// SPDX-License-Identifier: Apache-2.0
// Compile with 3vilM33pl3/go-sctp.
package main

import (
	"encoding/binary"
	"fmt"
	"io"
	"net"
	"syscall"
	"time"
)

func check(err error) {
	if err != nil {
		panic(err)
	}
}

func main() {
	address, err := net.ResolveSCTPAddr("sctp4", "127.0.0.1:29051")
	check(err)
	listener, err := net.ListenSCTPOneToOne("sctp4", address)
	check(err)
	defer listener.Close()
	fmt.Println("ready")
	conn, err := listener.AcceptSCTP()
	check(err)
	defer conn.Close()
	check(conn.SetDeadline(time.Now().Add(10 * time.Second)))
	check(conn.SetRecvRcvInfo(true))
	buf := make([]byte, 64)
	n, _, flags, _, info, err := conn.ReadFromSCTP(buf)
	check(err)
	if flags&syscall.MSG_EOR == 0 || flags&net.SCTPMsgNotification != 0 || string(buf[:n]) != "rattle" {
		panic(fmt.Sprintf("unexpected record %q, flags %#x", buf[:n], flags))
	}
	// RFC 6458 §5.3.5. Check the actual PPID octets in the Linux structure.
	if info == nil || info.Stream != 1 || info.PPID != binary.NativeEndian.Uint32([]byte{1, 2, 3, 4}) {
		panic(fmt.Sprintf("unexpected SCTP_RCVINFO %+v", info))
	}
	n, err = conn.Write([]byte("go-sctp"))
	check(err)
	if n != len("go-sctp") {
		panic(io.ErrShortWrite)
	}
	if n, err := conn.Read(buf); n != 0 || err != io.EOF {
		panic(fmt.Sprintf("expected EOF after one record, got %d, %v", n, err))
	}
}
