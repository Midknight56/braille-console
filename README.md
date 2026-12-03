# Braille Console

## Judging criteria at a glance

**Technological Implementation.** A QNX resource manager receives text, sends one row of 40 Baum cells over a serial port and delivers key events to the app that owns the display. 128 key events passed on a fresh boot. A QNX timer sends a pulse (a short notice) to the driver every 10 ms to mark a silent display and resend a stalled row, and `-p` runs the driver at a fixed priority. Check it: [Driver](src/qnx/brl_resmgr.c) · [Key test](evidence/6-B/t4-after.txt)

**Design.** The console reader follows the cursor. It lets a reader review earlier rows, pan across a long line and use a routing key to place the cursor in an editor. One scripted session covers a file listing, a long line and a saved edit. A routing key placed the cursor at cell 5. Check it: [Console reader](src/brlterm/brlterm.c) · [Scripted session](evidence/6-D/t5-after.txt)

**Potential Impact.** The user is a blind field technician who has to read a shell on an embedded unit with no screen, such as a controller in a plant or a vehicle. In the US alone, 4.6 million adults aged 18 to 64 have vision difficulty, and only 47% of people aged 16 to 64 with vision difficulty are in the labour force, against 75% of others. In the US, 35,640 working age college graduates with visual impairments hold engineering degrees and 30,733 hold computer, mathematics or statistics degrees, the people most likely to service such units. Among braille readers in a 1996 study, 44% were unemployed, against 77% of blind people who read print, and the US EEOC names a braille display as a workplace accommodation. With Braille Console the technician read a 20 file listing (21 rows, 1507 cells) with 41 key presses, and 0 of 10000 key presses were lost while two busy loops held both CPUs at the display owner's priority. Under the same kind of load, a routing key took at worst 52.071 ms to change all 40 cells with the driver at a raised priority, against 75.956 ms at its default priority (1000 presses each). The median at raised priority was 44.017 ms. These times are our software path on an emulated serial port; a real 19,200 baud display adds up to 21.9 ms per 40 cell row for the wire. On a real unit the control loops run above an operator's tools, and the driver must still answer a key press while they are busy. QNX fits because the unit needs no screen or desktop: the driver is an ordinary QNX resource manager, so any app can show braille through one device file. Check it: the [sources](docs/research/IMPACT-SOURCES.md), the [listing run](evidence/6-R/t10-listing.txt), the [key load run](evidence/6-R/t9-keys-load.txt), the [latency run](evidence/6-T/t11-latency.txt), the [latency budget](DESIGN.md) and the [app interface](src/libbrl/libbrl.h).

**Innovation & AI Creativity.** One device file gives shell users and apps a shared braille display. A browser page shows the same dots and sends routing keys, so a judge can try both directions without display hardware. With a QNX security policy loaded, the driver checks a permission of its own on every write, key read and request to own the display, so only programs of the owner type can use it; others get a refusal and the dots do not change. A boot hook on the guest disk starts the driver and the console reader at power on, so the display shows a shell prompt with no one logged in, as on a unit with no screen. Braille also works as an alarm channel on a unit with no screen: `brlalert` watches the QNX system log and takes the display ahead of the shell for critical messages, and only programs of the alarm type in the policy may do that. Under busy loops on both CPUs, 200 of 200 critical alarms reached all 40 cells (estimated median 6.199 ms, worst at most 263.007 ms), lower severity messages never showed, and the shell row came back after each. [Alarm run](evidence/6-X/t14-alarm.txt) [Alarm watcher](tools/brlalert.c) No AI is used: a braille reader trusts every dot, so the same text must give the same cells every time, and a guessed cell would be a wrong letter under a finger. All 14 gate rows passed in each of 3 runs on fresh machines, on commit cefff31. In the judge run, a click on the page sent routing key 3 to the guest. Check it: [Browser display](host/brl-view/display.js) · [Judge proof](evidence/6-G/judge-path.txt) · [Gate, 3 runs](evidence/gate/gate-3-runs-2026-12-03.md)

## In short

Braille Console 0.1.0 adds a 40 cell braille display to QNX 8.0. Run `brlterm` to read a shell or use `brlsay` to show one line of text. Both use `/dev/brl0` and take turns owning the display. [Build](BUILD.md) · [Design](DESIGN.md)

## Try it

Set up the build kit, image and browser in [Build and run](BUILD.md). Run this from the project folder.

```bash
python3 evidence/6-G/judge-path.py
```

## Check it

- [Judge transcript](evidence/6-G/judge-path.txt), run on commit 65dd0e0, and [browser capture](evidence/6-G/brl-view.png) show the dots for `hello` and a routing key press and release.
- [Packet test](evidence/6-A/t1-after.txt) checks escape bytes and key reports. [Device test](evidence/6-B/t2-t6-round2.txt) checks raw cells and the order in which clients get the display.
- [Text test](evidence/6-B/t3-after.txt) covers 200 cases per table. [Display tests](host/tests/evidence/6-E/rigs-after.txt) check 40 cells in each rig.
- [Console test](evidence/6-D/t5-after.txt) shows a file listing, a long line and a saved edit made at a cell selected by a routing key.
- [Fault test](evidence/6-F/t7-after.txt) covers bad bytes, a silent display, removal during use and reconnection. The next row arrives with all 40 cells.
- [Entry gate, 3 runs](evidence/gate/gate-3-runs-2026-12-03.md) shows all 14 rows pass in each run on commit cefff31, including the display owner policy (T8), latency under load (T11), cold boot (T12), the second display profile (T13) and the system alarm (T14).
- [Film](evidence/film/braille-console.mp4): one silent film of 99.00 s, eight live clips. Each cell on the page shows its letter. [Film check](evidence/film/check-after.txt)
- [Cold boot run](evidence/6-U/t12-boot.txt) shows the console row on all 40 cells after power on, with no SSH command sent. [Boot clip](evidence/film/07-boot.mp4)
- [Alarm run](evidence/6-X/t14-alarm.txt) shows 200 of 200 critical system log alarms on all 40 cells and the shell row restored after each.

## Limits

The driver defaults to the 40 cell Baum Vario profile. Start it with `-w 80` for the 80 cell profile on Rig B. Both profiles use one row and the same Baum row command, with 40 or 80 cells. Rig B plays either size with `--cells`. [80 cell test](evidence/6-V/t13-80-cells.txt) · [Profiles](src/libbrl/profile.h)

Tests used virtual displays over a serial link. A physical display and a braille reader playtest are still pending. The English table uses uncontracted braille and a limited character set. The rig needs no USB setup.

[Device design](DESIGN.md) · [Codelab](codelab/give-a-qnx-device-a-braille-display/give-a-qnx-device-a-braille-display.md) · [License](LICENSE)
