# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
import argparse
from collections import deque
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "host" / "brl-view"))
from bridge import CELL_COUNT, DISPLAY, DISPLAY_KEYS, REPLIES, ROUTING_KEY, Decoder, packet
os.environ["PATH"] = str(Path(__file__).resolve().parents[2] / "tools") + os.pathsep + os.environ.get("PATH", "")  # PATH_TOOLS: repo copy of qvm first


CURSOR = 0xc0
STOCK = "/usr/bin/qemu-system-x86_64"
SOURCES = ("src/brlterm/brlterm.c", "src/core/screen_model.c")
DOTS = dict(zip(
    " .>abcdefghijklmnopqrstuvwxyz",
    bytes.fromhex("00 28 1c 01 03 09 19 11 0b 1b 13 0a 1a 05 07 0d 1d 15 "
                  "0f 1f 17 0e 1e 25 27 3a 2d 3d 35"),
))


def command(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


@contextmanager
def guest(name):
    if subprocess.run(("systemctl", "is-active", "--quiet", f"qvm-{name}")).returncode == 0:
        raise RuntimeError(f"Guest {name} is already in use")
    started = False
    try:
        for attempt in range(16):
            started = True
            result = subprocess.run(
                ("qvm", "up", name, "--serial-link", "--qemu", STOCK),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            if result.returncode == 0:
                break
            if "limit reached" not in result.stdout:
                raise RuntimeError(f"Guest setup exited {result.returncode}")
            started = False
            if attempt == 15:
                raise RuntimeError("Guest pool remained full")
            print("Guest pool is full. Waiting for a free slot.")
            time.sleep(120)
        yield
    finally:
        if started:
            command("qvm", "down", name, stdout=subprocess.DEVNULL)


class Display:
    def __init__(self, link):
        self.link = link
        self.decoder = Decoder()
        self.rows = deque()

    def next_row(self, deadline):
        while not self.rows:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            self.link.settimeout(remaining)
            data = self.link.recv(4096)
            if not data:
                raise RuntimeError("Display link closed")
            for code, payload in self.decoder.feed(data):
                if code == DISPLAY:
                    self.rows.append(payload)
                elif code in REPLIES:
                    self.link.sendall(packet(code, REPLIES[code]))
        return self.rows.popleft()

    def expect(self, step, text, cursor, offset):
        visible = text[offset:offset + CELL_COUNT]
        expected = bytearray(DOTS[char] for char in visible.ljust(CELL_COUNT))
        visible_cursor = cursor - offset if cursor is not None else -1
        if 0 <= visible_cursor < CELL_COUNT:
            expected[visible_cursor] |= CURSOR
        deadline = time.monotonic() + 5
        last = b""
        try:
            while True:
                last = self.next_row(deadline)
                if last == expected:
                    print(f"PASS {step}: row {visible!r}, cursor {cursor}, pan {offset}")
                    return
        except TimeoutError:
            expected_hex = expected.hex(" ")
            raise RuntimeError(
                f"{step}: expected {expected_hex}; last row {last.hex(' ') or 'none'}"
            ) from None

    def key(self, code, press):
        self.link.sendall(packet(code, bytes((press,))) + packet(code, b"\0"))


def interact(name, display):
    def send(data):
        command("qvm", "ssh", name, f"printf %s {shlex.quote(data)} >/tmp/t5/input",
                timeout=10)

    prompt = "brl> "
    display.expect("shell prompt", prompt, len(prompt), 0)
    send("printf '\\033[2J\\033[H'; ls -1 names\n")
    display.expect("after listing", prompt, len(prompt), 0)
    display.key(DISPLAY_KEYS, 0x08)
    display.expect("line up", "zebra.txt", None, 0)
    display.key(DISPLAY_KEYS, 0x08)
    display.expect("line up again", "alpha.txt", None, 0)
    display.key(DISPLAY_KEYS, 0x20)
    display.expect("line down", "zebra.txt", None, 0)
    display.key(DISPLAY_KEYS, 0x20)
    display.expect("line down to prompt", prompt, len(prompt), 0)

    long_line = "abcdefghij" * 4 + "tail.of.long.line"
    send(f"printf '\\033[2J\\033[H%s\\n' '{long_line}'\n")
    display.expect("after long line", prompt, len(prompt), 0)
    display.key(DISPLAY_KEYS, 0x08)
    display.expect("long line start", long_line, None, 0)
    display.key(DISPLAY_KEYS, 0x10)
    display.expect("pan right", long_line, None, 40)
    display.key(DISPLAY_KEYS, 0x02)
    display.expect("pan left", long_line, None, 0)
    display.key(DISPLAY_KEYS, 0x20)
    display.expect("back to prompt", prompt, len(prompt), 0)

    send("vi edit.txt\n")
    display.expect("editor at start", "abcdefghij", 0, 0)
    display.key(ROUTING_KEY, 6)
    display.expect("route to cell five", "abcdefghij", 5, 0)
    display.key(ROUTING_KEY, 3)
    display.expect("route back to cell two", "abcdefghij", 2, 0)
    send("rX:wq\n")
    display.expect("after saving", prompt, len(prompt), 0)
    send("exit\n")


def run(name, driver, work):
    missing = [path for path in SOURCES if not Path(path).is_file()]
    if missing:
        raise RuntimeError(f"reader source missing: {', '.join(missing)}")
    reader = work / "brlterm"
    command("qcc", "-Vgcc_ntox86_64", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
            "-Iinclude", "-Isrc/core", *SOURCES, "-o", str(reader))
    if driver is None:
        driver = work / "brl-baum"
        command("qcc", "-Vgcc_ntox86_64", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                "-Iinclude", "-Isrc/core", *map(str, sorted(Path("src/qnx").glob("*.c"))),
                "src/core/baum.c", "src/core/tables.c", "-o", str(driver))
    else:
        driver = Path(shutil.copyfile(driver, work / "brl-baum"))
    with guest(name):
        info = command("qvm", "info", name, capture_output=True, text=True).stdout
        port = re.search(r"^serial_link_tcp=(\d+)\b", info, re.M)
        if not port:
            raise RuntimeError("Guest has no display port")
        command("qvm", "put", name, str(reader), str(driver), "/tmp/",
                stdout=subprocess.DEVNULL)
        command("qvm", "ssh", name, "set -e; chmod 755 /tmp/brlterm /tmp/brl-baum; "
                "mkdir -p /tmp/t5/names /tmp/t5/terminfo/x; cd /tmp/t5; "
                "touch names/alpha.txt names/zebra.txt; printf 'abcdefghij\\n' > edit.txt; "
                "mkfifo input")
        xterm = Path(os.environ["QNX_TARGET"]) / "usr/share/terminfo/x/xterm"
        command("qvm", "put", name, str(xterm), "/tmp/t5/terminfo/x/",
                stdout=subprocess.DEVNULL)
        with socket.create_connection(("127.0.0.1", int(port[1])), timeout=5) as link:
            command("qvm", "sudo", name,
                    "/tmp/brl-baum -d /dev/ser2 >/tmp/t5-driver.log 2>&1 </dev/null &")
            command("qvm", "ssh", name, "waitfor /dev/brl0 5")
            with (work / "session").open("w+b") as log, subprocess.Popen(
                # The guest runner closes standard input. Keep one pipe writer open.
                ("qvm", "ssh", name, "cd /tmp/t5 || exit 1; "
                 "sleep 600 >input & keeper=$!; "
                 "trap 'kill \"$keeper\" 2>/dev/null; wait \"$keeper\" 2>/dev/null' 0; "
                 "env HOME=/tmp/t5 LC_ALL=C ENV= TERMINFO=/tmp/t5/terminfo "
                 "PS1='brl> ' PS2='> ' /tmp/brlterm <input"),
                stdout=log, stderr=log,
            ) as session:
                try:
                    interact(name, Display(link))
                    if session.wait(timeout=10):
                        raise RuntimeError("Console reader exited with an error")
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    if session.poll() is None:
                        session.terminate()
                    session.wait(timeout=5)
                    log.seek(0)
                    print(f"Reader output: {log.read()[-2000:]!r}")
                    raise
        check = command("qvm", "ssh", name, "cat /tmp/t5/edit.txt", capture_output=True)
        if check.stdout != b"abXdefghij\n":
            raise RuntimeError(f"Routed edit did not save at cell two: {check.stdout!r}")


def interrupt(_signal, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("machine")
    parser.add_argument("--driver", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", args.machine):
        parser.error("invalid machine name")
    signal.signal(signal.SIGTERM, interrupt)
    try:
        with tempfile.TemporaryDirectory(prefix="brl-t5-") as work:
            run(args.machine, args.driver, Path(work))
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"FAIL T5: {error}")
        return 1
    except KeyboardInterrupt:
        return 130
    print("PASS T5: found a file, read a long line, and saved an edit at the routed cell")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
