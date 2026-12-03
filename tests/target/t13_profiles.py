# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check the 80 cell display with a guest and the Rig B page."""
import argparse
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import tempfile

from test_rigs import Browser, RIG_B, command, expect_line, logged, machine, wait_for

WIDTH = 80
DOTS = dict(zip(
    " >abcdefghijklmnopqrstuvwxyz",
    bytes.fromhex("00 1c 01 03 09 19 11 0b 1b 13 0a 1a 05 07 0d 1d 15 "
                  "0f 1f 17 0e 1e 25 27 3a 2d 3d 35"),
))
PAGE_CELLS = """Array.from(document.querySelectorAll('#cells button'), button =>
    Array.from(button.querySelectorAll('.dot')).reduce((mask, dot, index) =>
        mask | (Number(dot.classList.contains('on')) << index), 0))"""


def expect_row(page, text, label, cursor=None):
    expected = [DOTS[letter] for letter in text.ljust(WIDTH)]
    if cursor is not None:
        expected[cursor] |= 0xc0
    wait_for(lambda: page.evaluate(PAGE_CELLS) == expected, label)
    print(f"{label}. Verified {len(expected)} cells.")


def check_app(name, page, work):
    row = "abcdefghijklmnopqrstuvwxyz" * 3 + "az"
    command("qvm", "ssh", name, f"/tmp/brlsay {row}")
    expect_row(page, row, "Full text row reached the page")
    command("qvm", "ssh", name, "/tmp/brlsay short")
    expect_row(page, "short", "Short text cleared the rest of the row")
    command("qvm", "ssh", name, f"/tmp/brlsay {row}{'overflow' * 40}")
    expect_row(page, row, "Extra text was clipped")
    log = work / "route"
    with logged(log, "qvm", "ssh", name, "/tmp/t13-client") as guest:
        expect_line(log, r"^READY\s*$", "Guest reader did not take focus", guest)
        page.click('[data-route="80"]')
        if guest.wait(timeout=10):
            raise RuntimeError("Guest reader did not get both routing events")
        print(log.read_text().replace("READY\n", "").strip())


def check_console(name, page, work):
    command("qvm", "ssh", name, "mkdir /tmp/t13 && mkfifo /tmp/t13/input")
    prompt = "brl> "
    start = "abcdefghij" * 8
    tail = "secondpage"
    shell = (
        'cd /tmp/t13 || exit 1; sleep 600 >input & keeper=$!; '
        'trap \'kill "$keeper" 2>/dev/null; wait "$keeper" 2>/dev/null\' 0; '
        "env HOME=/tmp/t13 LC_ALL=C ENV= PS1='brl> ' /tmp/brlterm <input"
    )

    def send(data):
        command("qvm", "ssh", name, f"printf %s {shlex.quote(data)} > /tmp/t13/input")

    with logged(work / "console", "qvm", "ssh", name, shell) as guest:
        expect_row(page, prompt, "Console prompt", cursor=len(prompt))
        send(f"printf '\\033[2J\\033[H%s\\n' '{start}{tail}'\n")
        expect_line(work / "console", rf"^\x1b\[2J\x1b\[H{start}{tail}$",
                    "Console row missing", guest)
        expect_row(page, prompt, "Prompt after printing a long row", cursor=len(prompt))
        page.click('[data-display="3"]')
        expect_row(page, start, "Console columns 1 through 80")
        page.click('[data-display="4"]')
        expect_row(page, tail, "Pan right moved to column 81")
        page.click('[data-display="1"]')
        expect_row(page, start, "Pan left returned to column 1")
        send("exit\n")
        if guest.wait(timeout=10):
            raise RuntimeError("Console reader exited with an error")


def run(name, browser, work):
    client = work / "t13-client"
    command("qcc", "-Vgcc_ntox86_64", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
            "-Iinclude", "tests/target/t13_client.c", "-o", str(client))
    with machine(name, "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
        command("qvm", "put", name, "build/x86_64/brl-baum", "build/x86_64/brlsay",
                "build/x86_64/brlterm", str(client), "/tmp/")
        port = re.search(r"^serial_link_tcp=(\d+)\b", command("qvm", "info", name), re.M)
        if not port:
            raise RuntimeError("Rig B serial port missing")
        bridge_log = work / "bridge"
        with logged(bridge_log, sys.executable, "-B", str(RIG_B), "--serial-port", port[1],
                    "--http-port", "0", "--cells", "80") as bridge:
            url = expect_line(bridge_log, r"^OPEN (\S+)$", "Bridge did not start", bridge)[1]
            with Browser(browser, work).open(url) as page:
                wait_for(lambda: page.evaluate("document.querySelector('#connection.connected') !== null"),
                         "Rig B did not connect")
                command("qvm", "sudo", name,
                        "/tmp/brl-baum -w 80 -d /dev/ser2 >/tmp/t13-driver 2>&1 </dev/null &")
                command("qvm", "ssh", name, "waitfor /dev/brl0 5")
                check_app(name, page, work)
                check_console(name, page, work)


def interrupt(_signal, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", args.name):
        parser.error("invalid machine name")
    signal.signal(signal.SIGTERM, interrupt)
    browser = os.environ.get("BRAILLE_BROWSER", str(Path.home() /
        ".cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell"))
    try:
        with tempfile.TemporaryDirectory(prefix="brl-t13-") as work:
            run(args.name, browser, Path(work))
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"FAIL T13: {error}", file=sys.stderr)
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr.strip(), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    print("PASS T13. Rig B showed 80 cells, sent routing key 80 and panned by 80.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
