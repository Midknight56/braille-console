# Braille Console

A braille display for QNX 8.0. Read the shell by touch, and let any app write braille through one device file. [Build](../../BUILD.md)
<!-- 110 characters -->

## Judging criteria at a glance

**Technological Implementation.** A QNX resource manager receives text, sends one row of 40 Baum cells over a serial port and delivers key events to the app that owns the display. 128 key events passed on a fresh boot. Check it: [Driver](../../src/qnx/brl_resmgr.c) · [Key test](../../evidence/6-B/t4-after.txt)

**Design.** The console reader follows the cursor. It lets a reader review earlier rows, pan across a long line and use a routing key to place the cursor in an editor. One scripted session covers a file listing, a long line and a saved edit. A routing key placed the cursor at cell 5. Check it: [Console reader](../../src/brlterm/brlterm.c) · [Scripted session](../../evidence/6-D/t5-after.txt)

**Potential Impact.** The user is a blind field technician who has to read a shell on an embedded unit with no screen, such as a controller in a plant or a vehicle. In the US alone, 4.6 million adults aged 18 to 64 have vision difficulty, and only 47% of people aged 16 to 64 with vision difficulty are in the labour force, against 75% of others. Among braille readers in one study, 44% were unemployed, against 77% of blind people who read print, and the US EEOC names a braille display as a workplace accommodation. With Braille Console the technician read a 20 file listing (21 rows, 1507 cells) with 41 key presses, and 0 of 10000 key presses were lost while two busy loops held both CPUs at the display owner's priority. QNX fits because the unit needs no screen or desktop: the driver is an ordinary QNX resource manager, so any app can show braille through one device file. Check it: the [sources](../../docs/research/IMPACT-SOURCES.md), the [listing run](../../evidence/6-R/t10-listing.txt), the [key load run](../../evidence/6-R/t9-keys-load.txt) and the [app interface](../../src/libbrl/libbrl.h).

**Innovation & AI Creativity.** One device file gives shell users and apps a shared braille display. A browser page shows the same dots and sends routing keys, so a judge can try both directions without display hardware. With a QNX security policy loaded, the driver checks a permission of its own on every write, key read and request to own the display, so only programs of the owner type can use it; others get a refusal and the dots do not change. No AI is used: a braille reader trusts every dot, so the same text must give the same cells every time, and a guessed cell would be a wrong letter under a finger. All 13 gate rows passed in each of 3 runs on fresh machines, on commit f9ab429. In the judge run, a click on the page sent routing key 3 to the guest. Check it: [Browser display](../../host/brl-view/display.js) · [Judge proof](../../evidence/6-G/judge-path.txt) · [Gate, 3 runs](../../evidence/gate/gate-3-runs-2026-12-03.md)

## In short

Braille Console adds a 40 cell braille display to QNX 8.0. Run `brlterm` to read the shell by touch. Use `brlsay` or the C library to show a line of text from any program. Both go through one device file and take turns owning the display. [Build](../../BUILD.md) · [Design](../../DESIGN.md)

## What it does

The console reader shows the line under the cursor. Display keys move up and down and pan along a long line. A routing key above a cell moves the cursor there, so a reader can edit text at an exact place. [Console reader](../../src/brlterm/brlterm.c) [Scripted session](../../evidence/6-D/t5-after.txt)

An app calls the library to take the display, write a line and give it back. The driver passes each key event to the app that owns the display, and to no other app. [App library](../../src/libbrl/libbrl.h) [Turn taking checks](../../evidence/6-B/t2-t6-round2.txt)

## How it was built

A QNX resource manager creates /dev/brl0. Device control calls report the display size and identity, set raw cells and the cursor, and pass ownership between programs. Reads deliver key events, and select and notification calls wake a waiting program. [Driver](../../src/qnx/brl_resmgr.c) [Key event checks](../../evidence/6-B/t4-after.txt)

The driver speaks the display's packet protocol over a QNX serial port. Separate host code checks the packets, the escape bytes and the key reports. Text becomes braille cells through two tables. [Packets](../../src/core/baum.c) [Tables](../../src/core/tables.c)

The browser display connects to the same serial port from the host. It draws the 40 cells and sends display keys and routing keys back. [Browser display](../../host/brl-view/display.js) · [Bridge](../../host/brl-view/bridge.py)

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

- 0:00 A QNX console, read by touch. [Captions](../../evidence/film/captions.srt)
- 0:10 List files. Pan along a long line. Jump to a cell. [Captions](../../evidence/film/captions.srt)
- 0:32 An independent reader shows the same text. [Captions](../../evidence/film/captions.srt)
- 0:40 Any app can write braille with one call. [Captions](../../evidence/film/captions.srt)
- 0:48 The link drops. The display comes back. [Captions](../../evidence/film/captions.srt)
- 1:01 The owner writes. The other app is refused by the security policy. [Captions](../../evidence/film/captions.srt)
