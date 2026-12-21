// SPDX-License-Identifier: Apache-2.0
// Use Linux UAPI directly, without libsctp or a language's SCTP binding.
#include <arpa/inet.h>
#include <linux/sctp.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>

static int checked(int value, const char *operation) {
    if (value < 0) {
        perror(operation);
        exit(EXIT_FAILURE);
    }
    return value;
}

int main(void) {
    struct sockaddr_in addr = {
        .sin_family = AF_INET, .sin_port = htons(29051),
        .sin_addr.s_addr = htonl(INADDR_LOOPBACK)
    };
    int fd = checked(socket(AF_INET, SOCK_STREAM, IPPROTO_SCTP), "socket");
    int on = 1;
    checked(setsockopt(fd, IPPROTO_SCTP, SCTP_RECVRCVINFO, &on, sizeof(on)), "RCVINFO");
    checked(bind(fd, (struct sockaddr *)&addr, sizeof(addr)), "bind");
    checked(listen(fd, 1), "listen");
    puts("ready");
    fflush(stdout);
    if (getchar() != 'g') return EXIT_FAILURE;
    int conn = checked(accept(fd, NULL, NULL), "accept");
    puts("accepted");
    fflush(stdout);
    for (;;) {
        unsigned char data[8192];
        struct iovec io = {data, sizeof(data)};
        union {
            struct cmsghdr align;
            unsigned char bytes[CMSG_SPACE(sizeof(struct sctp_rcvinfo))];
        } control;
        struct msghdr msg = {
            .msg_iov = &io, .msg_iovlen = 1,
            .msg_control = control.bytes, .msg_controllen = sizeof(control)
        };
        int n = checked(recvmsg(conn, &msg, 0), "recvmsg");
        if (n == 0) break;
        struct cmsghdr *c = CMSG_FIRSTHDR(&msg);
        if (!(msg.msg_flags & MSG_EOR) ||
            (msg.msg_flags & (MSG_NOTIFICATION | MSG_TRUNC | MSG_CTRUNC)) ||
            !c || c->cmsg_level != IPPROTO_SCTP || c->cmsg_type != SCTP_RCVINFO ||
            c->cmsg_len < CMSG_LEN(sizeof(struct sctp_rcvinfo))) {
            fputs("expected a complete SCTP record with RCVINFO\n", stderr);
            return EXIT_FAILURE;
        }
        struct sctp_rcvinfo info;
        memcpy(&info, CMSG_DATA(c), sizeof(info));
        int seq = info.rcv_flags & SCTP_UNORDERED ? -1 : info.rcv_ssn;
        printf("%u %d %u ", info.rcv_sid, seq, ntohl(info.rcv_ppid));
        for (int i = 0; i < n; ++i) printf("%02x", data[i]);
        putchar('\n');
    }
    close(conn);
    close(fd);
    puts("eof");
    return EXIT_SUCCESS;
}
