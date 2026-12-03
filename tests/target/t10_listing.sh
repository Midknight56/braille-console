#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
source tests/target/t9_keys_load.sh

build_reader() {
    qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/core \
        src/brlterm/brlterm.c src/core/screen_model.c -o "$work/brlterm"
}

run_t10() {
    PYTHONPATH="$PWD/tests/target" python3 -Bu - "$@" <<'PY'
import shlex
import socket
import subprocess
import sys
import time

from t5_console import CELL_COUNT, DISPLAY, DISPLAY_KEYS, DOTS, Display, command, packet

DIRECTORY = "/tmp/t10/names"
LIST = "LC_ALL=C TZ=UTC0 ls -l"
NAMES = [f"reading-sample-file-{index:02d}.txt" for index in range(1, 21)]

DOTS = dict(DOTS)
DOTS.update({char.upper(): dots | 0x40 for char, dots in DOTS.items() if char.islower()})
DOTS.update(zip("0123456789-:+@_", bytes.fromhex("34 02 06 12 32 22 16 36 26 14 24 31 21 48 38")))


class ListingDisplay(Display):
    def expect(self, text, offset, cursor=None):
        wanted = bytearray(DOTS[char] for char in text[offset:offset + CELL_COUNT].ljust(CELL_COUNT))
        if cursor is not None:
            wanted[cursor] |= 0xc0
        deadline = time.monotonic() + 5
        last = b""
        try:
            while True:
                last = self.next_row(deadline)
                if last == wanted:
                    return
        except TimeoutError:
            raise RuntimeError(f"Expected {text!r} at cell {offset}; last frame {last.hex(' ')}") from None


def read_listing(display, lines):
    cells = keys = 0
    for line in reversed(lines):
        for offset in range(0, len(line), CELL_COUNT):
            display.key(DISPLAY_KEYS, 0x10 if offset else 0x08)
            keys += 1
            display.expect(line, offset)
            cells += min(CELL_COUNT, len(line) - offset)
    return len(lines), cells, keys


def fixture(machine):
    report = command("qvm", "ssh", machine, f"cd {DIRECTORY} && {LIST}",
                     capture_output=True, text=True).stdout.splitlines()
    entries = [line.rsplit(maxsplit=1)[-1] for line in report if line and not line.startswith("total ")]
    if (entries != NAMES or len(report) not in (20, 21) or
            not all(0 < len(line) <= 80 and all(char in DOTS for char in line) for line in report)):
        raise RuntimeError(f"Listing fixture would not fit on the reader: {report!r}")
    return report


def send(machine, text):
    command("qvm", "ssh", machine, f"printf %s {shlex.quote(text)} >/tmp/t10/input", timeout=10)


def live(machine, port):
    names = " ".join(NAMES)
    command("qvm", "ssh", machine, "set -e; chmod 755 /tmp/brlterm /tmp/brl-baum; "
            f"mkdir -p {DIRECTORY}; mkfifo /tmp/t10/input; cd {DIRECTORY}; touch {names}")
    lines = fixture(machine)
    guests = sum(line.split()[1:2] == ["active"] for line in
                 command("qvm", "list", capture_output=True, text=True).stdout.splitlines())
    with socket.create_connection(("127.0.0.1", int(port)), timeout=5) as link:
        command("qvm", "sudo", machine,
                "/tmp/brl-baum -d /dev/ser2 >/tmp/brl-driver.log 2>&1 </dev/null &")
        command("qvm", "ssh", machine, "waitfor /dev/brl0 5", stdout=subprocess.DEVNULL)
        with subprocess.Popen(
            ("qvm", "ssh", machine, f"cd {DIRECTORY} || exit 1; "
             "sleep 60 >/tmp/t10/input & keeper=$!; "
             "trap 'kill \"$keeper\" 2>/dev/null; wait \"$keeper\" 2>/dev/null' 0; "
             "env HOME=/tmp/t10 LC_ALL=C TZ=UTC0 ENV= PS1='brl> ' PS2='> ' "
             "/tmp/brlterm </tmp/t10/input"),
            stdout=subprocess.DEVNULL,
        ) as session:
            try:
                display = ListingDisplay(link)
                display.expect("brl> ", 0, cursor=5)
                send(machine, f"printf '\\033[2J\\033[H'; {LIST}; PS1='done> '\n")
                display.expect("done> ", 0, cursor=6)
                start = time.monotonic()
                rows, cells, presses = read_listing(display, lines)
                seconds = time.monotonic() - start
                send(machine, "exit\n")
                if session.wait(timeout=10):
                    raise RuntimeError("Console session did not finish")
            finally:
                if session.poll() is None:
                    session.kill()
    print(f"PASS T10: files={len(NAMES)} rows={rows} cells_read={cells} key_presses={presses} "
          f"seconds={seconds:.3f} active_guests={guests}")


if sys.argv[1:] == ["--self-test"]:
    class FakeDisplay:
        def __init__(self):
            self.actions = []

        def key(self, code, value):
            self.actions.append((code, value))

        def expect(self, text, offset):
            self.actions.append((text[offset:offset + 40], offset))

    display = FakeDisplay()
    lines = ["total 0", "a" * 40, "b" * 40 + "cd"]
    assert read_listing(display, lines) == (3, 89, 4)
    assert display.actions == [
        (0x24, 0x08), ("b" * 40, 0), (0x24, 0x10), ("cd", 40),
        (0x24, 0x08), ("a" * 40, 0), (0x24, 0x08), ("total 0", 0),
    ]
    sender, receiver = socket.socketpair()
    with sender, receiver:
        sender.sendall(packet(DISPLAY, bytes(40)) + packet(DISPLAY, b"\x09\x19" + bytes(38)))
        ListingDisplay(receiver).expect(lines[-1], 40)
    print("PASS T10 host dry run: navigation keys, page offsets, cell count and display frame")
else:
    live(*sys.argv[1:])
PY
}

if [[ ${1:-} == --self-test && $# == 1 ]]; then
    run_t10 "$1"
    exit
fi
if [[ ${1:-} == --check-build && $# == 1 ]]; then
    prepare
    build_reader
    exit
fi
machine=${1:-}
if [[ ! $machine =~ ^braille-console-g2-[0-9]+$ || $# != 1 ]]; then
    echo 'Usage: t10_listing.sh braille-console-g2-N' >&2
    exit 2
fi
(
    prepare
    build_driver
    build_reader
    start_guest
    qvm put "$machine" "$work/brl-baum" "$work/brlterm" /tmp/
    run_t10 "$machine" "$port"
) 2>&1 | tee evidence/6-R/t10-listing.txt
