# First checks, entry 6

| Check | Result | Detail |
| --- | --- | --- |
| C1 keys from the display reach the guest | running (l3-sol-d) | |
| C2 a shell in a pseudo terminal on the guest | PASS, 2 Dec | `openpty` + `login_tty` from libc (headers `unix.h`, `stdlib.h`); `hello-pty` and `ls /` came back; terminal `/dev/ttyp0`; window size set (rows 37, columns 91). [C2.md](first-checks/C2.md) |
| C3 stock QEMU with a TCP serial port (rig B) | running (l3-sol-e) | |
