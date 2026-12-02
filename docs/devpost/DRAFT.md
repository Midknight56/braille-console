# Braille Console

A braille display for QNX 8.0. Read the shell by touch, and let any app write braille through one device file.
<!-- 110 characters -->

## Judging criteria at a glance

**Technological Implementation.** A QNX resource manager owns /dev/brl0. It sends each row to the display over a serial port and passes key events back to the program that owns the display. 128 key events passed on a fresh boot. [Check it](../../evidence/6-B/t4-after.txt)

**Design.** The console reader follows the cursor, pans along long lines and lets a routing key place the cursor in an editor. A routing key placed the cursor at cell 5. [Check it](../../evidence/6-D/t5-after.txt)

**Potential Impact.** Any program can show braille with one C call, and a blind engineer can read shell output by touch on the device itself. 200 text cases matched an independent reader. [Check it](../../evidence/6-B/t3-after.txt)

**Innovation & AI Creativity.** One device file gives the shell and every app a shared display that they take turns to own. A browser page shows the same dots and sends routing keys, so a judge can try both directions with no display hardware. In the judge run, a click on the page sent routing key 3 to the guest. [Check it](../../evidence/6-G/judge-path.txt)

## In short

Braille Console adds a 40 cell braille display to QNX 8.0. Run `brlterm` to read the shell by touch. Use `brlsay` or the C library to show a line of text from any program. Both go through one device file and take turns owning the display.

## What it does

The console reader shows the line under the cursor. Display keys move up and down and pan along a long line. A routing key above a cell moves the cursor there, so a reader can edit text at an exact place. [Console reader](../../src/brlterm/brlterm.c) [Scripted session](../../evidence/6-D/t5-after.txt)

An app calls the library to take the display, write a line and give it back. The driver passes each key event to the app that owns the display, and to no other app. [App library](../../src/libbrl/libbrl.h) [Turn taking checks](../../evidence/6-B/t2-t6-round2.txt)

## How it was built

A QNX resource manager creates /dev/brl0. Device control calls report the display size and identity, set raw cells and the cursor, and pass ownership between programs. Reads deliver key events, and select and notification calls wake a waiting program. [Driver](../../src/qnx/brl_resmgr.c) [Key event checks](../../evidence/6-B/t4-after.txt)

The driver speaks the display's packet protocol over a QNX serial port. Separate host code checks the packets, the escape bytes and the key reports. Text becomes braille cells through two tables. [Packets](../../src/core/baum.c) [Tables](../../src/core/tables.c)

The browser display connects to the same serial port from the host. It draws the 40 cells and sends display keys and routing keys back. [Browser display](../../host/brl-view/display.js)

## Challenges

It was tested with an independent reader program and a browser display. It has not yet been tested on a physical braille display. No braille reader has used it yet. [Build and run](../../BUILD.md)

Once only the owner could write, our first check broke: it wrote cells without taking the display. The fix made the check ask for the display first, the same way a real app does. [Device checks](../../evidence/6-B/t2-t6-round2.txt)

On a busy PC two checks failed at random. The reader program used fixed ports inside the range Linux gives out at random for outgoing connections. We moved those ports below that range. [Port fix](../../evidence/gate/port-fix-2026-12-02.md)

## What we learned

A display that many programs share needs one owner at a time. Without that rule, a shell and an app would write over each other's rows. [Turn taking checks](../../evidence/6-B/t2-t6-round2.txt)

Fault cases need their own checks. A dropped link, bad bytes and a silent display each end with the display working again and the next row complete. [Fault checks](../../evidence/6-F/t7-after.txt)

## What is next

Test on a physical serial braille display. Add contracted English braille. Add more display sizes.

## Built with

- QNX
- C
- Python
- JavaScript
- QEMU
- BRLTTY

## Codelab

Give a QNX device a braille display. [`codelab/give-a-qnx-device-a-braille-display/give-a-qnx-device-a-braille-display.md`](../../codelab/give-a-qnx-device-a-braille-display/give-a-qnx-device-a-braille-display.md)

## Video guide

- 0:00 A QNX console, read by touch.
- 0:10 List files. Pan along a long line. Jump to a cell.
- 0:32 An independent reader shows the same text.
- 0:40 Any app can write braille with one call.
- 0:48 The link drops. The display comes back.
- 1:01 Every test passes on a fresh boot.