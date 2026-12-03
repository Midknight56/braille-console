# Braille Console

## Judging criteria at a glance

**Technological Implementation.** A QNX resource manager receives text, sends one row of 40 Baum cells over a serial port and delivers key events to the app that owns the display. 128 key events passed on a fresh boot. Check it: [Driver](src/qnx/brl_resmgr.c) · [Key test](evidence/6-B/t4-after.txt)

**Design.** The console reader follows the cursor. It lets a reader review earlier rows, pan across a long line and use a routing key to place the cursor in an editor. One scripted session covers a file listing, a long line and a saved edit. A routing key placed the cursor at cell 5. Check it: [Console reader](src/brlterm/brlterm.c) · [Scripted session](evidence/6-D/t5-after.txt)

**Potential Impact.** A device app can show a short prompt in braille through one C call. The same driver lets a blind engineer read shell output by touch on a compatible display. 200 text cases matched an independent reader. Check it: [App interface](src/libbrl/libbrl.h) · [Text test](evidence/6-B/t3-after.txt)

**Innovation & AI Creativity.** One device file gives shell users and apps a shared braille display. A browser page shows the same dots and sends routing keys, so a judge can try both directions without display hardware. With a QNX security policy loaded, the driver checks a permission of its own on every write, key read and request to own the display, so only programs of the owner type can use it; others get a refusal and the dots do not change. No AI is used: a braille reader trusts every dot, so the same text must give the same cells every time, and a guessed cell would be a wrong letter under a finger. All 9 gate rows pass on fresh machines. In the judge run, a click on the page sent routing key 3 to the guest. Check it: [Browser display](host/brl-view/display.js) · [Judge proof](evidence/6-G/judge-path.txt) · [Gate](evidence/gate/gate-2026-12-02.md)

## In short

Braille Console 0.1.0 adds a 40 cell braille display to QNX 8.0. Run `brlterm` to read a shell or use `brlsay` to show one line of text. Both use `/dev/brl0` and take turns owning the display.

## Try it

Set up the build kit, image and browser in [Build and run](BUILD.md). Run this from the project folder.

```bash
python3 evidence/6-G/judge-path.py
```

## Check it

- [Judge transcript](evidence/6-G/judge-path.txt) and [browser capture](evidence/6-G/brl-view.png) show the dots for `hello` and a routing key press and release.
- [Packet test](evidence/6-A/t1-after.txt) checks escape bytes and key reports. [Device test](evidence/6-B/t2-t6-round2.txt) checks raw cells and the order in which clients get the display.
- [Text test](evidence/6-B/t3-after.txt) covers 200 cases per table. [Display tests](host/tests/evidence/6-E/rigs-after.txt) check 40 cells in each rig.
- [Console test](evidence/6-D/t5-after.txt) shows a file listing, a long line and a saved edit made at a cell selected by a routing key.
- [Fault test](evidence/6-F/t7-after.txt) covers bad bytes, a silent display, removal during use and reconnection. The next row arrives with all 40 cells.
- [Entry gate](evidence/gate/gate-2026-12-02.md) shows all 9 rows pass on fresh machines.

## Limits

Still open, said plainly: no physical display has been tested yet, and no braille reader has used it. Testing used virtual displays over a serial link that follow the Baum protocol. The driver supports one profile: a 40 cell, one row Baum display on a serial port. Other sizes and other makers are not supported yet. The English table is uncontracted braille with a limited character set. The rig needs no USB setup.

[Device design](DESIGN.md) · [Codelab](codelab/give-a-qnx-device-a-braille-display/give-a-qnx-device-a-braille-display.md) · [License](LICENSE)
