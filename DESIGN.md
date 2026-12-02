# QNX Braille design

A blind engineer needs to read a device console and move through its output. An application may also need to show its own message. Both use the same device file.

| Part | Role |
| --- | --- |
| `brlterm` | Runs a shell in a pseudo terminal. A screen model tracks rows and cursor position. Pan keys move the reading window. A routing key selects a cell. |
| `brlsay` and `libbrl` | Give scripts and applications access to the display. |
| `/dev/brl0` | Accepts text or dots. Returns key events. Device controls select mode, cursor and focus. |
| `brl-baum` | Owns the serial port. One dispatch loop serves clients. The full service will also consume serial input and timer events. |
| `src/core/` | Holds the portable packet, text table and screen interfaces. |
| Rig A | QEMU decodes a Baum packet and sends cells to BRLTTY through BrlAPI. The test reads the virtual display independently. |
| Rig B | Stock QEMU sends serial bytes to a local socket. The planned browser display will draw dots and send keys on that socket. |

## Six design decisions

1. Start with serial. The driver takes a character device with `-d`. The tested path is `/dev/ser2`. The console keeps the first port.
2. Keep both rigs. Rig A supplies an independent reader. Rig B lets a judge use stock QEMU.
3. Set the port to raw mode on open. Configure 19,200 baud, eight data bits, one stop bit and no parity. Each dot must reach the display as written.
4. Use one process and one dispatch loop. One open client owns the cells at a time. Other focus requests wait in arrival order. Release or close promotes the next live requester. Closing a queued client removes it.
5. Reserve a second transport for HID [Human Interface Device] braille page `0x41`. A future adapter would read report descriptors with `libhiddi`, map display cells and routing keys, and expose the same device interface. This is a design only. Hardware testing is open.
6. Check wire values against two sources before coding. Each supported code in [baum.h](src/core/baum.h) cites QEMU and the BRLTTY Baum driver. Direction matters. Code `01` sends cells in one direction and reports the cell count in the other.

## Device contract

[brl.h](include/brl.h) defines the byte layout. Only raw writes exist in the foundation. Each nonempty write of at most 40 dots replaces one row. Blank cells fill the unused tail. A zero length write does nothing. A longer write returns `EMSGSIZE`.

| Full service operation | Contract |
| --- | --- |
| `BRL_GET_SIZE`, `BRL_GET_IDENTITY` | Return columns and rows or a terminated device name. |
| `BRL_SET_RAW` | Set the mode for this open client. Value 1 selects raw dots. Value 0 selects UTF8 text. The full service starts in text mode. |
| `BRL_SET_CURSOR` | Focus owner sets a cell index, starting at zero. Use minus one to hide the cursor. |
| `BRL_TAKE_FOCUS`, `BRL_RELEASE_FOCUS` | The first request wins. A waiting request on a blocking open completes on promotion. A nonblocking request returns `EAGAIN` when busy and does not join the queue. A repeated request by the owner succeeds. |
| `write` | Only the focus owner changes cells in the full service. Another writer gets `EACCES`. One write supplies one row. |
| `read` | Read whole 16 byte key events. Each has a type, code, press flag and monotonic time in nanoseconds. An empty nonblocking read returns `EAGAIN`. A short event buffer returns `EINVAL`. The focus owner receives keys. |

Routing codes use a cell index starting at zero. The Baum routing value starts at one. A zero wire value releases the previous key. The public interface names pan, line, routing and numbered display keys. The host can include this header without the QNX kit.
