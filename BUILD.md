# Build and run

Version 0.1.0 targets QNX SDP 8.0 on x86_64. Use the QNX 8.0 quick start image for QEMU, version 0.5.0. Build on Ubuntu with Bash, GCC and make. The named guest tests use the lane's `qvm` runner. Run these commands in WSL Ubuntu 24.04 from the project folder.

## Host tests

```bash
scripts/build.sh --host-only
make -C tests/host test
```

## Guest build and deployment

```bash
source ~/qnx800/qnxsdp-env.sh
scripts/build.sh
```

The host test program is in `build/host/`. The guest driver is `build/x86_64/brl-baum`. For a running named guest, `scripts/deploy.sh MACHINE` copies it to `/tmp/brl-baum`.

## Independent display test

Use BRLTTY with the virtual display driver, Python 3, and a QEMU build with BrlAPI support at `~/qemu-local/bin/qemu-system-x86_64`. Set `BRAILLE_QEMU` to use another build. The test reserves virtual display port 35752 on the local host and BrlAPI local display number 31. Choose an unused guest name.

```bash
tests/target/t0_skeleton.sh brl-check
scripts/gate.sh brl-check
```

Each command starts the display server and reader, boots a fresh guest, deploys the driver and checks the cells. Both stop their guest and display processes on exit. The gate returns 1 while any row is red. T1 through T7 belong to the feature packages.

## Judge launch

```bash
scripts/run-qemu.sh ~/qsti/qemu/output
```

This starts stock QEMU with a disposable disk snapshot and no window. SSH listens on local port 2222. The console takes the first serial port. A host display can connect to port 5556 to use the second port. The browser display belongs to package 6 E.

For a manual run, copy the built driver with `scp -P 2222 build/x86_64/brl-baum qnxuser@127.0.0.1:/tmp/`. Sign in with `ssh -p 2222 qnxuser@127.0.0.1`. On the guest run `sudo /tmp/brl-baum -d /dev/ser2`. From another guest shell, run `printf '\001\003\011' > /dev/brl0`. This writes the dots for abc. Exit the emulator with its console command Ctrl+A then X.

For manual rig A, start the two host processes below in separate terminals. The reader records the virtual display. Then use the last command in a third terminal.

```bash
brltty -n -e -f /dev/null -P /tmp/brl-manual.pid -b vr -d server:127.0.0.1:35752 -x no -s no -A host=:31,auth=none
python3 -u tests/target/t0_reader.py
BRLAPI_HOST=:31 scripts/run-qemu.sh --rig-a ~/qsti/qemu/output
```

Stop both host processes after the manual run. The automated test handles this itself.
