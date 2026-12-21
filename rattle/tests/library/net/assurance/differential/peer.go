// SPDX-License-Identifier: Apache-2.0
// Build with go-sctp. Report actual records, including Linux PPID octets.
package main

import (
	"encoding/binary"
	"fmt"
	"io"
	"net"
	"syscall"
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
	var signal string
	_, err = fmt.Scanln(&signal)
	check(err)
	if signal != "go" {
		panic(signal)
	}
	conn, err := listener.AcceptSCTP()
	check(err)
	defer conn.Close()
	check(conn.SetRecvRcvInfo(true))
	fmt.Println("accepted")
	buf := make([]byte, 8192)
	for {
		n, _, flags, _, info, err := conn.ReadFromSCTP(buf)
		if err == io.EOF && n == 0 {
			break
		}
		check(err)
		if info == nil || flags&syscall.MSG_EOR == 0 || flags&(net.SCTPMsgNotification|syscall.MSG_TRUNC|syscall.MSG_CTRUNC) != 0 {
			panic("missing metadata, notification or incomplete record")
		}
		seq := int(info.SSN)
		if info.Flags&net.SCTPUnordered != 0 {
			seq = -1
		}
		var ppid [4]byte
		binary.NativeEndian.PutUint32(ppid[:], info.PPID)
		fmt.Printf("%d %d %d %x\n", info.Stream, seq, binary.BigEndian.Uint32(ppid[:]), buf[:n])
	}
	fmt.Println("eof")
}
