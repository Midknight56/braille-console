# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check the first row from a cold boot on the serial display."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host/tests"))
from test_rigs import Browser, expect_line, logged, wait_for

QVM = ROOT / "tools/qvm"
PROMPT = "console ready> "
BOOT_LIMIT = 12
# Expected computer braille plus the cursor and the remaining blank cells.
PROMPT_CELLS = bytes.fromhex("09 15 1d 0e 15 07 11 00 17 11 01 19 3d 1c 00 c0") + bytes(24)


def qvm(*args, **kwargs):
    return subprocess.run([QVM, *args], check=True, timeout=55, text=True,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, **kwargs).stdout


def start_guest(name, *options, **kwargs):
    for attempt in range(16):
        try:
            qvm("up", name, "--serial-link", *options, **kwargs)
            return
        except subprocess.CalledProcessError as error:
            if "limit reached" not in error.output or attempt == 15:
                raise
            print("Guest pool is full. Waiting for a free slot.")
            sleep(120)


def active():
    return sum(line.split()[1:2] == ["active"] for line in qvm("list").splitlines())


@contextmanager
def cold_guest(name, work, install=None):
    if any(line.split()[:2] == [name, "active"] for line in qvm("list").splitlines()):
        raise RuntimeError(f"{name} is already active")
    try:
        start_guest(name, "--", "-serial", "null")
        if install:
            install(name)
        qvm("down", name)

        # The normal launcher checks readiness with SSH. This run observes
        # readiness through the display, so bypass only that host probe.
        probe = work / "sshpass"
        probe.write_text('#!/bin/bash\n[[ "$1" == -p && "$3" == ssh && "${*: -1}" == true ]]\n',
                         encoding="utf-8")
        probe.chmod(0o700)
        env = {**os.environ, "PATH": f"{work}:{os.environ['PATH']}"}
        monitor = work / "monitor"
        console = work / "console.txt"
        # Connect observers before the guest can send its first row.
        start_guest(name, "--keep", "--", "-S",
                    "-qmp", f"unix:{monitor},server=on,wait=off",
                    "-serial", f"file:{console}", env=env)
        info = qvm("info", name)
        port = int(re.search(r"\bserial_link_tcp=(\d+)", info)[1])
        yield port, monitor, console
    finally:
        qvm("down", name)


def resume(monitor):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(5)
        connection.connect(str(monitor))
        with connection.makefile("rwb") as stream:
            if "QMP" not in json.loads(stream.readline()):
                raise RuntimeError("Missing machine monitor greeting")
            for command in ("qmp_capabilities", "cont"):
                start = monotonic()
                stream.write(json.dumps({"execute": command}).encode() + b"\n")
                stream.flush()
                while True:
                    reply = json.loads(stream.readline())
                    if "return" in reply:
                        break
                    if "error" in reply:
                        raise RuntimeError(f"Machine monitor rejected {command}")
            return start


def first_row(read_cells, start):
    while monotonic() - start < BOOT_LIMIT:
        cells = bytes(read_cells())
        seconds = monotonic() - start
        if seconds <= BOOT_LIMIT and cells == PROMPT_CELLS:
            print(f"PASS T12. Our 40 cell console row appeared within the {BOOT_LIMIT} s limit after power on, with no one logged in.")
            return seconds
        sleep(0.03)
    raise RuntimeError(f"T12 expected the 40 cells of {PROMPT.strip()!r}. No matching startup row.")


def browser_cells(page):
    return page.evaluate("""Array.from(document.querySelectorAll('.cell'), cell =>
      [...cell.querySelectorAll('.dot')].reduce((bits, dot, index) =>
        bits | (dot.classList.contains('on') << index), 0))""")


def verify(name, work, install):
    cached = Path.home() / ".cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell"
    browser = os.environ.get("BRAILLE_BROWSER")
    if not browser:
        browser = str(cached) if cached.is_file() else next(
            (path for command in ("chromium", "google-chrome", "chrome-headless-shell")
             if (path := shutil.which(command))), None)
    if not browser:
        raise RuntimeError("Set BRAILLE_BROWSER to a Linux Chromium or Chrome executable")
    log = work / "bridge.txt"
    with cold_guest(name, work, install) as (port, monitor, console):
        with logged(log, sys.executable, "-B", str(ROOT / "host/brl-view/bridge.py"),
                    "--serial-port", str(port), "--http-port", "0") as bridge:
            url = expect_line(log, r"^OPEN (http://127\.0\.0\.1:\d+)/$",
                              "Rig B page did not open", bridge)[1]
            with Browser(browser, work).open(url) as page:
                wait_for(lambda: page.evaluate(
                    "document.querySelector('#connection')?.textContent === 'Serial port connected'"),
                    "Rig B did not connect to the display port")
                if bytes(browser_cells(page)) != bytes(40):
                    raise RuntimeError("Rig B must show a blank row before power on")
                print(f"Active guests at observation start: {active()}. SSH commands after power on: 0.")
                first_row(lambda: browser_cells(page), resume(monitor))
                if PROMPT.encode("ascii") not in console.read_bytes():
                    raise RuntimeError("Local serial console did not show the same prompt")
                print("PASS Local serial console showed the same prompt.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", nargs="?", default="braille-console-g2-12")
    parser.add_argument("--stock", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", args.name):
        parser.error("Use a valid guest name")

    def install(name):
        subprocess.run(["bash", ROOT / "scripts/boot-install.sh", name], check=True, timeout=55)

    with tempfile.TemporaryDirectory(prefix="braille-boot-") as folder:
        verify(args.name, Path(folder), None if args.stock else install)


def interrupt(_signal, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except subprocess.CalledProcessError as error:
        sys.exit(f"FAIL T12. Command exited {error.returncode}. {error.output or ''}")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        sys.exit(f"FAIL T12. {error}")
