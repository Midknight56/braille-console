# Braille Console design

Version 0.1.0. One device file serves a console reader and apps that need to show short messages.

## Data path

1. An app opens `/dev/brl0` and takes focus. Focus is the right to change the cells and receive keys.
2. The [resource manager](src/qnx/brl_resmgr.c) reads the write request. It turns text into dots or uses the raw cells supplied by the app. A short row clears the remaining cells.
3. The [Baum encoder](src/core/baum.c) puts `1B 01` before the 40 cells. It doubles any `1B` in the cell data so the receiver can tell it apart from the start of a packet.
4. The driver sends the packet on `/dev/ser2` by default. The [serial setup](src/qnx/serial.c) uses raw mode at 19,200 baud, with eight data bits, one stop bit and no parity.
5. Key bytes return on the same line. The driver decodes them and wakes pending reads or read notifications for the client with focus. One dispatch loop handles client requests and serial input.

Rig A sends the cells through the Baum device in QEMU to BRLTTY. It provides an independent readout of the dots. Rig B sends serial bytes through a local socket. The [browser display](host/brl-view/) draws the cells and sends key presses and releases. The rig needs no USB setup.

## Serial deadlines and priority

A timer sends a pulse, a short notice, to the driver's dispatch loop every 10 ms. After 500 ms without bytes, the driver marks the peer silent and discards any unfinished input packet. The next input clears the silence mark. Clients keep access to the device while the peer is quiet.

On a write, the driver offers the row to the serial port at once. If the port is full, the first pulse at or after 50 ms retries the pending bytes. An unfinished row keeps its place so bytes from different packets cannot mix. A newer row can replace one that has yet to start. The retry ends when the port has accepted the whole packet. Rig B checks when the cells arrive at the other end.

The default dispatch thread keeps its launch priority and uses QNX message inheritance. QNX can change its working priority to match a sender when it receives a request or pulse. Use `-p PRIORITY` to set the thread and timer pulse to the same chosen priority. This mode uses a channel with fixed priority so a request from an app or the serial port cannot lower the dispatch thread's priority. QNX still queues requests and pulses by priority. [QNX message priorities](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.sys_arch/topic/ipc_Priority_inheritance_messages.html)

## Device contract

[brl.h](include/brl.h) defines the interface.

| Operation | Result |
| --- | --- |
| `BRL_GET_SIZE`, `BRL_GET_IDENTITY` | Return 40 columns, one row and the profile name `Baum Vario 40`. |
| `BRL_SET_RAW` | Select text with 0 or raw dots with 1 for this open client. Text is the default. |
| `BRL_SET_CURSOR` | The focus owner sets a cell index from 0 to 39 or uses minus one to hide the cursor. The next text write adds dots 7 and 8 at that cell. |
| `BRL_TAKE_FOCUS` | The first request wins. A blocking request waits in order. A nonblocking request gets `EAGAIN` when another client owns the display. |
| `BRL_RELEASE_FOCUS` | The owner releases the display. Release or close promotes the next waiter and clears pending keys from the old owner. |
| `write` | The owner replaces one row. A nonempty write from another client gets `EACCES`. An oversized row gets `EMSGSIZE`. An empty write leaves the row alone. |
| `read` | Returns whole 16 byte key events. Each includes a type, code, press flag and time of receipt. A buffer smaller than one event gets `EINVAL`. A nonblocking read with no event gets `EAGAIN`. |

## Who may write the display

The [security policy](policy/brl.policy) gives the driver type the right to register `/dev/brl0`. Start `brlterm`, `brlsay` and trusted apps that use `libbrl` with the owner type. The driver checks the type of the process that sent each request. Other types get `EPERM` when they ask for focus, write cells or read keys. A denied write leaves the row alone. An owner still needs focus to use the display.

Load the policy before starting the driver. The driver reads the system policy file by default. Use `-P` to give it a different path to the loaded policy. Restart the driver after changing the policy. With no policy loaded, the usual focus rules apply.

The alarm watcher `brlalert` reads new system log entries through `slog2_parse_all`. It shows critical entries by default and can watch one named set of log buffers. The alarm type has permission to take the display through libbrl. With no policy loaded, only root can take it. The driver holds the shell's latest row in memory and sends keys to the watcher during the alarm. A key press, a time limit, or the watcher closing restores the shell row. Set the watcher and driver above the unit's busy loops so both can run while those loops occupy every CPU. Raising the watcher alone still leaves it waiting for the driver.

## Key codes

| Input | Code |
| --- | --- |
| Pan left, pan right, line up, line down | 1, 2, 3, 4 |
| Routing | `0x100` plus the cell index, starting at zero |
| Other display keys | `0x200` plus the bit index |
| Entry keys | `0x300` plus the bit index |

The browser labels cells from 1 to 40. The wire value starts at one too. A wire value of zero releases the previous routing key. The third cell becomes `0x102` in an app event. The [key test](tests/target/t4_run.sh) checks delivery, read notifications and isolation between clients.

## Text tables

The [converter](src/core/tables.c) maps UTF8 text to cells. Each cell uses one byte. Its low bit is dot 1 and its high bit is dot 8. The default computer table covers printable ASCII and Latin 1 letters and symbols. Start the driver with `-t english` to use uncontracted English braille for printable ASCII. This table can use extra cells for capitals and numbers. Both tables use a question mark for unsupported characters and reject invalid UTF8. [Table notes](tables/README.md)

[libbrl](src/libbrl/libbrl.c) opens the device, waits for focus, writes one text row and releases focus. [brlsay](tools/brlsay.c) calls this function for scripts. Exit the console reader before running `brlsay` from that console.

## Console reader

[brlterm](src/brlterm/brlterm.c) runs a shell in a pseudo terminal, which gives the shell a terminal it can read and write. It mirrors shell output to the console and keeps a 24 row by 80 column screen model. It shows one window of the current row on the display.

Pan keys move across a long row. Line keys review visible rows. Typing or returning to the cursor row resumes cursor tracking. A routing key on the cursor row sends arrow keys to the shell or editor. The cursor moves when that program draws its new position. [Console controls](src/brlterm/README.md) · [Console test](evidence/6-D/t5-after.txt)

## Who it is for

Designed for a blind field technician who must read a shell on an embedded unit that has no screen. No blind reader has tested it yet; the runs below use a scripted reader. The console reader follows the cursor, so a command and its output can be read row by row without a sighted helper. In our runs a 20 file listing (21 rows, 1507 cells) took 41 key presses to read in full, and 0 of 10000 key presses were lost while busy loops held both CPUs at the display owner's priority. The size of the group and the sources are in [the impact sources](docs/research/IMPACT-SOURCES.md).

## Where the latency goes

A 40 cell row is 42 bytes on the wire (the escape byte, the row command and 40 cells). At 19,200 baud with 10 bits per byte that is 21.9 ms. The test machines use QEMU's emulated serial port, which does not hold bytes to the set speed: in T14 our driver's path on QEMU took a median of 5.878 to 6.215 ms across 3 runs from the alarm to all 40 cells, less than the 21.9 ms a real 19,200 baud line needs. So the T11 and T14 times are our driver's path on QEMU, not a timing of QNX; on a real display, add up to 21.9 ms per row for the wire. Both tests check a 100 ms deadline at the 99th percentile that was committed before the runs; every run is in the [deadline runs](evidence/6-AA/summary.md). Priority matters on a real unit because its own control loops run above an operator's tools: the driver must still answer a key press while those loops are busy, which is what the load in T11 stands for.
