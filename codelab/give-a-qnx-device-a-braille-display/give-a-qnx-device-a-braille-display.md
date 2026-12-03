summary: Write a small QNX resource manager that sends Baum braille cells to a serial display.
id: give-a-qnx-device-a-braille-display
categories: qnx, accessibility
status: Published
authors: Adrian Ferguson

# Give a QNX device a braille display

## What you will build

Duration: 02:00

Build a QNX resource manager, a service that gives an app a file it can write. Your service accepts up to 40 raw dot bytes at `/dev/brl-lab` and shows them on a Baum display.

Use the kit and image listed in [Build and run](../../BUILD.md), section Judge path. Rig B. The live step uses stock QEMU and shows the cells in a browser page, so you need no display hardware and no QEMU build of your own.

Open [the lab source](brl-lab.c) alongside this guide. Write the pieces below in order or build the supplied source at the end.

## Open the serial port

Duration: 03:00

In `main`, take the serial device path as an argument and call `serial_open`. The lab passes `/dev/ser2`, the second serial port. The first port stays with the guest console.

Use the entry's [serial helper](../../src/qnx/serial.c). It opens the device and sets raw mode at 19,200 baud. Raw mode sends each byte as supplied.

## Turn a write into one display row

Duration: 05:00

Start `write_cells` with `iofunc_write_verify`. Use `_IO_WRITE_GET_NBYTES` to get the write length. Make a zero filled array of 40 cell bytes. Reject extra bytes with `EMSGSIZE`. An empty write leaves the row alone.

For a nonempty write, copy the payload with `resmgr_msgread`. Start after the write message header. Check that the call copied the full payload. As the array started at zero, a short write leaves the other cells blank.

Each byte is one cell. Its lowest bit stands for dot 1. For example, the three cell values `01 03 09` represent dots `1 | 12 | 14`, or `abc`.

## Send the Baum packet

Duration: 04:00

Use [baum_encode_display](../../src/core/baum.c) to write the command bytes `1B 01` followed by the 40 cells. Double any `1B` inside the cell data. Allow for every cell to need two bytes, plus the two command bytes.

Call `serial_send` with the packet and its actual length. Return the error if the send fails. On success tell QNX how many input bytes were written with `_IO_SET_WRITE_NBYTES` and return `_RESMGR_NPARTS(0)`.

## Give the handler a file name

Duration: 04:00

In `main`, create a dispatch object that waits for client messages. Use `iofunc_func_init` to set the default file handlers. Set `io.write` to `write_cells`.

Use `resmgr_attach` to bind `/dev/brl-lab` to the handlers as a write only character device. Allocate the dispatch context. Loop through `dispatch_block` and `dispatch_handler` to wait for each message and run its handler.

## Build and show three cells

Duration: 05:00

Run this from the project folder on the host. It builds the lab with `qcc`, boots a fresh guest with stock QEMU, starts the lab service on the second serial port and opens the browser page on the other end of that port.

```bash
source ~/qnx800/qnxsdp-env.sh
python3 codelab/give-a-qnx-device-a-braille-display/run-lab.py
```

When the guest is up, the script runs the same write you would type in a guest shell:

```bash
printf '\001\003\011' > /dev/brl-lab
```

The page shows `abc` (dots 1, 12 and 14) in the first three cells and 37 blank cells. The script checks every cell, prints `PASS codelab`, then stops the browser, bridge and guest. Use `--image FOLDER` if your image is elsewhere. [Transcript](run-lab.txt)

To try it by hand, start a guest as in the build guide, copy `brl-lab` to it, run `sudo /tmp/brl-lab /dev/ser2` and write the bytes from a second guest session. Keep the full entry driver stopped so the lab service has the serial port to itself.

## Read the full driver

Duration: 03:00

The lab sends raw dots. In the [full driver](../../src/qnx/brl_resmgr.c), find the extra branches in `display_write` for text and cursor dots. Then see how `serial_ready` decodes key input and how `display_read` gives key events to the app with focus.
