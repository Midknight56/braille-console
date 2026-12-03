# Build and run

Version 0.1.0 targets QNX 8.0 on x86_64.

## Judge path. Rig B

Rig B is the judge path. It uses stock QEMU and shows the dots in a browser page. Rig A below needs a QEMU build of your own with BrlAPI support, so judges can skip it.

Use Ubuntu 24.04 with stock QEMU 8.2.2 and access to `/dev/kvm`. Install QNX SDP 8.0 with the `qcc` toolchain under `~/qnx800`. Put the QNX 8.0 quick start image 0.5.0 files `disk-qemu` and `ifs.bin` in `~/qsti/qemu/output`. Keep the kit and image outside this project.

The host needs a C compiler, `make`, `python3`, `ssh`, `scp`, `sshpass` and a browser executable that can run without a window. Set `BRAILLE_BROWSER` to its full path if it is outside your command search path. Ports 2222 and 5556 must be free.

In a fresh clone, run this from the project folder.

```bash
python3 evidence/6-G/judge-path.py
```

The command loads the kit, builds with `qcc` and boots a fresh guest with `scripts/run-qemu.sh`. The boot uses a disposable snapshot. It starts the driver and the bridge in [host/brl-view](host/brl-view/). Then the command runs `brlsay hello` on the guest and checks all 40 cells in the page. The first five cells show dots `125 | 15 | 123 | 123 | 135`. The remaining 35 cells are blank.

The check clicks cell 3 in the page. The guest reads press and release events with code `0x102`. The command prints the result and stops the browser, bridge and guest. Use `--screenshot /tmp/brl-view.png` to save the page. Use `--image FOLDER` if your image is elsewhere. [Transcript](evidence/6-G/judge-path.txt) · [Page capture](evidence/6-G/brl-view.png)

## Build the guest programs

```bash
source ~/qnx800/qnxsdp-env.sh
scripts/build.sh
```

The driver, console reader, app library and text command are in `build/x86_64/`. Run `make -C tests/host test` for the host packet tests.

## Independent readout. Rig A

Use BRLTTY with its virtual display driver. Use a QEMU build with BrlAPI support at `~/qemu-local/bin/qemu-system-x86_64`. Set `BRAILLE_QEMU` to its full path if it is elsewhere. Ports 2222, 4133 and 31754 must be free.

Build the guest programs as above. Start the independent reader in one terminal and wait for `READY`.

```bash
python3 host/rig/virtual_display.py
```

Start a fresh guest in a second terminal.

```bash
BRLAPI_HOST=127.0.0.1:32 scripts/run-qemu.sh --rig-a ~/qsti/qemu/output
```

Copy the programs and sign in from a third terminal. The default guest account and password are both `qnxuser`. Use the same password when `sudo` prompts.

```bash
scp -P 2222 build/x86_64/{brl-baum,brlsay,brlterm} qnxuser@127.0.0.1:/tmp/
ssh -t -p 2222 qnxuser@127.0.0.1
```

Start the driver on the guest.

```bash
sudo /tmp/brl-baum -d /dev/ser2
```

Open another guest session with the same sign in command. Write a message.

```bash
/tmp/brlsay hello
```

Read the `Braille` row in the first terminal. It lists the dots for each cell, including spaces for blank cells. To try the console reader, run `/tmp/brlterm` in this guest session and type `ls`. In the display terminal enter `LnUp` to read the previous row, or `FwinRt` to pan across a long line. Enter `Route 2` on the cursor row to send the third routing key. The readout counts from zero.

Type `exit` to leave the shell in the reader. Stop the driver with Ctrl+C in its guest session. Press Ctrl+A then X in the QEMU terminal. Press Ctrl+C in the reader terminal.

The [display tests](host/tests/README.md) exercise both rigs. The [gate](scripts/gate.sh) lists the guest and host checks. Its rig A rows need that QEMU build too.

## Test machines

The project checks start named QNX test machines with [tools/qvm](tools/qvm). It is part of this project, so a fresh clone needs nothing else. Scripts call this copy, not one installed on the system. It needs no root and no systemd. It uses KVM when it can and runs without it when it cannot.

Install these packages.

```bash
sudo apt install qemu-system-x86 qemu-utils sshpass python3-pil
```

Set `QVM_IMG` to the quick start image output folder. That folder holds `ifs.bin` and `disk-qemu`. The default is `~/qsti/qemu/output`.

```bash
export QVM_IMG=~/qsti/qemu/output
tools/qvm up demo --serial-link
tools/qvm list
tools/qvm down demo
```

Machine files go to `~/qvm`. Set `QVM_STATE` to use another folder.

## Start the reader at boot

Build the guest programs first. Start a guest with one serial port for the display and a third port for the local console. Install the boot hook on that guest and keep its disk for the next start.

```bash
tools/qvm up demo --serial-link -- -serial pty
bash scripts/boot-install.sh demo
tools/qvm down demo
tools/qvm up demo --keep --serial-link -- -serial pty
```

The quick start image runs `/boot/onboot` from its writable boot partition. The hook runs the driver on `/dev/ser2` and opens a local shell on `/dev/ser3` as `qnxuser`. Use this console on a trusted bench. Keep the console port private because the shell opens without a password. The installer leaves any other boot hook in place.

Run `bash scripts/boot-install.sh demo --disable` on the running guest to skip the reader on the next boot. Keep the same disk and restart the guest. Use `tools/qvm down demo` when done.

Run `bash tests/target/t12_boot.sh` in Ubuntu to check that all 40 cells appear within 12 seconds. It opens the serial display before power on and sends no SSH commands during the check. Run `bash film/make.sh boot` to record the local prompt and display together. [Boot clip](evidence/film/07-boot.mp4)

## Run the whole gate

Run the gate three times on fresh machines from a clean tree. It writes `evidence/gate/gate-3-runs-<date>.md` and one table per run.

```bash
bash scripts/gate3.sh
```

Rows T0, T2, T3 and RIG need rig A, the QEMU build with BrlAPI support described above. Every other row uses rig B and stock QEMU. [Gate rows](scripts/gate.sh)

## Real displays

We have not run the driver on a physical display. These are the facts a technician needs to try one. [Sources](docs/research/REAL-DISPLAYS.md)

The driver speaks the Baum Escape protocol at 19,200 baud, 8 data bits, no parity. BRLTTY uses the same protocol and settings for its Baum displays. [Serial settings](src/qnx/serial.c)

| Display | Cells | Link | Adapter |
| --- | --- | --- | --- |
| Vario 40 | 40 | USB, FTDI serial chip | none |
| SuperVario 40 | 40 | USB, FTDI serial chip | none |
| PocketVario | 24 | USB, FTDI serial chip | none |
| Any Baum Escape display with a serial port | 40 or 80 | RS232 | a USB to RS232 adapter if the computer has no serial port |

On QNX, start the USB serial driver `devc-serusb`, which has FTDI, Prolific and CDC ACM modules. Find the new port with `ls /dev/ser*` and pass it to the driver with `-d`. Add `-w 80` for an 80 cell unit.

Two things we have not checked. We do not know if `devc-serusb` binds the Baum USB ids without extra options. The Orbit Reader models use USB HID (a keyboard style link), not this serial protocol, so this driver does not run them.
