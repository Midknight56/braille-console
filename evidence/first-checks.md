# First checks, entry 6

| Check | Result | Detail |
| --- | --- | --- |
| C1 keys from the display reach the guest | PASS, 2 Dec | Rig A: `FwinRt` and `Route 3` gave press and release Baum packets on `/dev/ser2`: `1B 24 10 1B 24 00 1B 27 04 1B 27 00`. QEMU adds 1 to the routing key (`chardev/baum.c` lines 563 to 565), so `Route 3` arrives as 04. [C1.md](first-checks/C1.md) |
| C2 a shell in a pseudo terminal on the guest | PASS, 2 Dec | `openpty` + `login_tty` from libc (headers `unix.h`, `stdlib.h`); `hello-pty` and `ls /` came back; terminal `/dev/ttyp0`; window size set (rows 37, columns 91). [C2.md](first-checks/C2.md) |
| C3 stock QEMU with a TCP serial port (rig B) | PASS, 2 Dec | Stock QEMU 8.2.2, `-serial tcp`: the guest read the full 18 byte Baum identity reply; the host got all 40 dot bytes, and a `1B` dot byte arrived doubled as `1B 1B`. `brl-view` does not exist yet, so the check reads bytes, not a view. [C3.md](first-checks/C3.md) |
