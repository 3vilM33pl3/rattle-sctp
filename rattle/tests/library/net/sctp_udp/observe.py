# SPDX-License-Identifier: Apache-2.0
"""Require peer delivery and observe UDP encapsulation, ruling out native fallback."""

import socket
import struct
import subprocess
import sys
import time


def observe(sock):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        sock.settimeout(deadline - time.monotonic())
        packet = sock.recv(65535)
        # Linux raw IPv4 sockets include the IP header. IPv6 sockets start at UDP.
        udp = packet[(packet[0] & 15) * 4:] if sock.family == socket.AF_INET else packet
        src, dst, length, _ = struct.unpack_from("!HHHH", udp)
        if (src, dst, length) != (9899, 9899, len(udp)):
            continue
        # RFC 6951 §5.2 and RFC 9260 §3.3.1. Walk aligned chunks after both headers.
        offset = 8 + 12
        while offset + 4 <= length:
            kind, _, size = struct.unpack_from("!BBH", udp, offset)
            if size < 4 or offset + size > length:
                raise ValueError("invalid SCTP chunk extent")
            if kind == 0 and udp[offset + 16:offset + size] == b"rattle/udp":
                return
            offset += (size + 3) & ~3
    raise TimeoutError("no UDP-encapsulated SCTP DATA")


with socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_UDP) as v4, \
     socket.socket(socket.AF_INET6, socket.SOCK_RAW, socket.IPPROTO_UDP) as v6:
    subprocess.run([sys.argv[1]], timeout=15, check=True)
    observe(v4)
    observe(v6)
    print("Observed SCTP DATA inside UDP on IPv4 and IPv6")
