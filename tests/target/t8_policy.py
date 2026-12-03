# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check display access and the observed Rig B cells with a fresh guest."""
import argparse
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time

from bridge import Decoder, DISPLAY
from test_rigs import command, machine


HELLO = bytes.fromhex("13 11 07 07 15") + bytes(35)
CASES = (
    ("a", "Owner brlsay hello shows all 40 cells on Rig B"),
    ("b", "Default type gets EPERM on focus, write and read. The row stays the same"),
    ("c", "Default type gets EPERM after the owner exits"),
)
GUEST_SCRIPT = """#!/bin/sh
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eu
cd /tmp/brl-t8
policy=$PWD/brl.policy.bin
test "$(secpol -Q)" = 'policy id:0'
test ! -e /dev/brl0
secpolpush "$policy"
on -d -S "$policy" -T brl_driver ./brl-baum -P "$policy" </dev/null >driver.log 2>&1
if ! waitfor /dev/brl0 5; then
    cat driver.log >&2
    exit 1
fi

if on -S "$policy" -T brl_owner -u 65534:65534 ./brlsay hello; then
    echo OWNER_WRITE_OK
fi
on -S "$policy" -T brl_owner -u 65534:65534 ./t8-client hold "$PWD/release" >holder.log &
holder=$!
i=0
until grep -qx HOLDING holder.log; do
    if [ "$i" -ge 6 ]; then
        echo 'Owner focus was not confirmed' >&2
        exit 1
    fi
    i=$((i + 1))
    sleep 1
done
if on -S "$policy" -T default -u 65534:65534 ./t8-client blocked; then
    echo DEFAULT_BLOCKED
fi
touch release
wait "$holder"
if on -S "$policy" -T default -u 65534:65534 ./t8-client after &&
    on -S "$policy" -T brl_owner -u 65534:65534 ./t8-client hold; then
    echo DEFAULT_AFTER_EXIT_BLOCKED
fi
"""


def build(work):
    cc = ("qcc", "-Vgcc_ntox86_64", "-std=gnu11", "-Wall", "-Wextra", "-Werror")
    command("secpolcompile", "-m", "-p", "1806", "-o", work / "brl.policy.bin", "policy/brl.policy")
    command(*cc, "-Iinclude", "-Isrc/core", "src/qnx/brl_resmgr.c", "src/qnx/serial.c",
            "src/core/baum.c", "src/core/tables.c", "-lsecpol", "-o", work / "brl-baum")
    command(*cc, "-Iinclude", "-Isrc/libbrl", "tools/brlsay.c", "src/libbrl/libbrl.c",
            "-o", work / "brlsay")
    command(*cc, "-Iinclude", "tests/target/t8_client.c", "-o", work / "t8-client")


def read_rows(peer, guest_log, name):
    decoder = Decoder()
    rows = []
    deadline = time.monotonic() + 30
    with guest_log.open("w+") as output:
        guest = subprocess.Popen(["qvm", "sudo", name, "sh /tmp/brl-t8/guest.sh"],
                                 stdout=output, stderr=subprocess.STDOUT)
        try:
            while time.monotonic() < deadline:
                try:
                    data = peer.recv(4096)
                except TimeoutError:
                    if guest.poll() is not None:
                        break
                    continue
                if not data:
                    raise RuntimeError("Rig B peer closed")
                rows.extend(row for code, row in decoder.feed(data) if code == DISPLAY)
            status = guest.wait(timeout=1)
        finally:
            if guest.poll() is None:
                guest.kill()
                guest.wait()
        output.seek(0)
        return status, output.read().splitlines(), rows


def guest_test(work, name):
    (work / "guest.sh").write_text(GUEST_SCRIPT)
    with machine(name, "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
        port = re.search(r"^serial_link_tcp=(\d+)\b", command("qvm", "info", name), re.M)
        if not port:
            raise RuntimeError("Rig B serial port missing")
        command("qvm", "ssh", name, "mkdir -m 0755 /tmp/brl-t8")
        command("qvm", "put", name, *work.iterdir(), "/tmp/brl-t8")
        command("qvm", "sudo", name,
                "chown 0 /tmp/brl-t8 /tmp/brl-t8/* && chmod go-w /tmp/brl-t8 /tmp/brl-t8/*")
        with socket.create_connection(("127.0.0.1", int(port[1])), timeout=3) as peer:
            peer.settimeout(0.5)
            return read_rows(peer, work / "guest.log", name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", nargs="?", default="braille-console-g1-8")
    parser.add_argument("--build-only", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"braille-console-g1-[0-9]{1,12}", args.name):
        parser.error("Use braille-console-g1 followed by a machine number")

    results = (False, False, False)
    try:
        with tempfile.TemporaryDirectory(prefix="brl-t8-") as temporary:
            work = Path(temporary)
            build(work)
            if args.build_only:
                print("PASS T8 build. Policy, driver and clients compiled.")
                return 0
            status, output, rows = guest_test(work, args.name)
        markers = ("OWNER_WRITE_OK", "DEFAULT_BLOCKED", "DEFAULT_AFTER_EXIT_BLOCKED")
        results = (markers[0] in output and rows[:1] == [HELLO],
                   markers[1] in output and rows == [HELLO],
                   markers[2] in output and status == 0)
        if status or not all(results):
            for line in output:
                if line not in markers:
                    print(line, file=sys.stderr)
            print(f"T8 guest script exit {status}, display rows {len(rows)}", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        print(error.stderr.strip() or f"{error.cmd[0]} exited {error.returncode}", file=sys.stderr)
    except subprocess.TimeoutExpired:
        print("T8 test command did not finish", file=sys.stderr)
    except (OSError, RuntimeError) as error:
        print(error, file=sys.stderr)
    if args.build_only:
        print("FAIL T8 build")
        return 1
    for (case, label), passed in zip(CASES, results):
        print(f"{'PASS' if passed else 'FAIL'} T8{case} {label}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    sys.exit(main())
