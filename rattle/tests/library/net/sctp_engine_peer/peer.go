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
	// BindAddrs is a method on SCTPConn only. Add the second address
	// to the one-to-one listener before accept via Linux SCTP_BINDX.
	const sctpSockoptBindxAdd = 100
	var addr [16]byte // sockaddr_in
	binary.NativeEndian.PutUint16(addr[:2], syscall.AF_INET)
	binary.BigEndian.PutUint16(addr[2:4], uint16(address.Port))
	copy(addr[4:8], net.IPv4(127, 0, 0, 2).To4())
	raw, err := listener.SyscallConn()
	check(err)
	var bindErr error
	check(raw.Control(func(fd uintptr) {
		bindErr = syscall.SetsockoptString(int(fd), syscall.IPPROTO_SCTP, sctpSockoptBindxAdd, string(addr[:]))
	}))
	check(bindErr)
	fmt.Println("ready")
	conn, err := listener.AcceptSCTP()
	check(err)
	defer conn.Close()
	check(conn.SetDeadline(time.Now().Add(10 * time.Second)))
	check(conn.SetRecvRcvInfo(true))
	buf := make([]byte, 16384)
	n, _, flags, _, info, err := conn.ReadFromSCTP(buf)
	check(err)
	if flags&syscall.MSG_EOR == 0 || flags&net.SCTPMsgNotification != 0 || string(buf[:n]) != "rattle" {
		panic(fmt.Sprintf("unexpected record %q, flags %#x", buf[:n], flags))
	}
	// RFC 6458 §5.3.5. Check the actual PPID octets in the Linux structure.
	if info == nil || info.Stream != 1 || info.PPID != binary.NativeEndian.Uint32([]byte{1, 2, 3, 4}) {
		panic(fmt.Sprintf("unexpected SCTP_RCVINFO %+v", info))
	}
	n, _, flags, _, info, err = conn.ReadFromSCTP(buf)
	check(err)
	if n != len(buf) || flags&syscall.MSG_EOR == 0 || flags&net.SCTPMsgNotification != 0 ||
		info == nil || info.Stream != 1 || info.PPID != binary.NativeEndian.Uint32([]byte{1, 2, 3, 4}) {
		panic(fmt.Sprintf("invalid second record size %d, flags %#x, metadata %+v", n, flags, info))
	}
	for i, b := range buf {
		if b != byte(i%251) {
			panic(fmt.Sprintf("bad byte at %d", i))
		}
	}
	n, err = conn.Write([]byte("go-sctp"))
	check(err)
	if n != len("go-sctp") {
		panic(io.ErrShortWrite)
	}
	if n, err := conn.Read(buf); n != 0 || err != io.EOF {
		panic(fmt.Sprintf("expected EOF after two records, got %d, %v", n, err))
	}
}
