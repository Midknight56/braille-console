# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Capture the six film clips from the running driver and the real gate output."""

import argparse
import codecs
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import select
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
from threading import Event, Thread

import pyte

from check import OUTPUT, check
from render import Film, VIEWPORT


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host/tests"))
sys.path.insert(0, str(ROOT / "tests/target"))
from test_rigs import Browser, command, expect_line, logged, machine, wait_for
from t5_console import DOTS as CONSOLE_DOTS
os.environ["PATH"] = str(Path(__file__).resolve().parents[1] / "tools") + os.pathsep + os.environ.get("PATH", "")  # PATH_TOOLS: repo copy of qvm first


DOTS = {**CONSOLE_DOTS, "@": 0x48, "I": 0x4A}
PROMPT = "qnxuser@qnx> "
LOG = "power module ready. card reader online. service waiting for card."
EDIT = "start card reader service"
READER_TEXT = "service ready"
GATE_LABELS = {
    "T0": "Three raw cells read back",
    "T1": "Packets and key decoding",
    "T2": "Raw writes and device identity",
    "T3": "200 text cases through the independent reader",
    "T4": "Key events and read notification",
    "T5": "Shell, long line and editor on the display",
    "T6": "Two clients take turns owning the display",
    "RIG": "Both displays show 40 cells and send keys",
    "T7": "Lost connection, bad bytes and silent display",
}


def cells(text, cursor=None, offset=0):
    values = [DOTS[char] for char in text[offset:offset + 40].ljust(40)]
    if cursor is not None and 0 <= cursor - offset < 40:
        values[cursor - offset] |= 0xC0
    return values


class Guest:
    def __init__(self, name, build):
        self.name = name
        self.programs = build / "build/x86_64"

    def ssh(self, script):
        return command("qvm", "ssh", self.name, script, timeout=15)

    def install(self):
        command("qvm", "put", self.name, *(self.programs / name for name in
                ("brl-baum", "brlterm", "brlsay")), "/tmp/")

    def start_driver(self):
        command("qvm", "sudo", self.name,
                "/tmp/brl-baum -d /dev/ser2 </dev/null >/tmp/film-driver.log 2>&1 &")
        self.ssh("waitfor /dev/brl0 8")

    def say(self, text, trace=False):
        invocation = f"/tmp/brlsay {shlex.quote(text)}"
        if not trace:
            self.ssh(invocation)
            return []
        result = subprocess.run(
            ["qvm", "ssh", self.name, f"set -x; {invocation}"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            check=True, timeout=15,
        )
        lines = result.stdout.splitlines()
        if len(lines) != 1 or "/tmp/brlsay" not in lines[0] or text not in lines[0]:
            raise RuntimeError("Expected the guest shell to trace the app invocation")
        return lines

    def port(self):
        info = command("qvm", "info", self.name)
        port = re.search(r"^serial_link_tcp=(\d+)\b", info, re.M)
        if not port:
            raise RuntimeError("The display connection was not listed")
        return int(port[1])


class Terminal:
    DIRECTORY = "/tmp/film-console"

    def __init__(self, guest, log):
        self.guest = guest
        self.log = log
        self.screen = pyte.Screen(80, 24)
        self.stream = pyte.Stream(self.screen)
        self.decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.offset = 0

    @contextmanager
    def open(self):
        self.guest.ssh(
            f"set -e; mkdir -p {self.DIRECTORY}/names {self.DIRECTORY}/terminfo/x; "
            f"cd {self.DIRECTORY}; touch names/events.log names/status.txt; "
            f"printf '%s\\n' {shlex.quote(LOG)} >service.log; "
            f"printf '%s\\n' {shlex.quote(EDIT)} >route.txt; mkfifo input"
        )
        xterm = Path(os.environ["QNX_TARGET"]) / "usr/share/terminfo/x/xterm"
        command("qvm", "put", self.guest.name, xterm, f"{self.DIRECTORY}/terminfo/x/")
        with logged(
            self.log, "qvm", "ssh", self.guest.name,
            f"cd {self.DIRECTORY} || exit 1; sleep 150 >input & keeper=$!; "
            "trap 'kill \"$keeper\" 2>/dev/null; wait \"$keeper\" 2>/dev/null' 0; "
            f"env HOME={self.DIRECTORY} LC_ALL=C ENV= TERMINFO={self.DIRECTORY}/terminfo "
            f"PS1={shlex.quote(PROMPT)} PS2='> ' /tmp/brlterm <input",
        ) as shell:
            yield shell

    def send(self, data):
        self.guest.ssh(f"printf %s {shlex.quote(data)} >{self.DIRECTORY}/input")

    def read(self):
        with self.log.open("rb") as raw:
            raw.seek(self.offset)
            self.stream.feed(self.decoder.decode(raw.read()))
            self.offset = raw.tell()
        return self.screen.display

    def frame(self, film, stem, seconds, title, page, size=23):
        lines = [line.rstrip() for line in self.read()]
        cursor = self.screen.cursor
        first = next((row for row, line in enumerate(lines) if line), cursor.y)
        last = max(row for row, line in enumerate(lines) if line or row == cursor.y)
        rows = 570 // (size + 13)
        first = max(first, cursor.y - rows + 1)
        last = min(last, first + rows - 1)
        film.frame(stem, seconds, title, "QNX shell", lines[first:last + 1], page,
                   (cursor.y - first, cursor.x), size)


class Relay:
    """Leave the web server running while both ends of its serial link close."""

    def __init__(self, target):
        self.target = target
        self.port = 0
        self.stop = Event()
        self.worker = None

    def connect(self):
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", self.port))
        listener.listen(1)
        self.port = listener.getsockname()[1]
        self.stop.clear()
        self.worker = Thread(target=self.forward, args=(listener,))
        self.worker.start()

    def forward(self, listener):
        with listener:
            while not self.stop.is_set():
                if not select.select([listener], [], [], 0.1)[0]:
                    continue
                client, _ = listener.accept()
                with client:
                    try:
                        with socket.create_connection(("127.0.0.1", self.target), timeout=1) as peer:
                            self.exchange(client, peer)
                    except OSError:
                        pass

    def exchange(self, client, peer):
        destinations = {client: peer, peer: client}
        client.settimeout(1)
        while not self.stop.is_set():
            for sender in select.select([client, peer], [], [], 0.1)[0]:
                data = sender.recv(4096)
                if not data:
                    return
                destinations[sender].sendall(data)

    def close(self):
        self.stop.set()
        if self.worker:
            self.worker.join()
            self.worker = None


class Display:
    def __init__(self, page):
        self.page = page

    def cells(self):
        return self.page.evaluate("""Array.from(document.querySelectorAll('.cell'), cell =>
          [...cell.querySelectorAll('.dot')].reduce((bits, dot, index) =>
            bits | (dot.classList.contains('on') << index), 0))""")

    def expect(self, text, cursor=None, offset=0):
        wanted = cells(text, cursor, offset)
        wait_for(lambda: self.cells() == wanted, f"Display row differed for {text!r}")
        return wanted

    def link(self, message):
        wait_for(lambda: self.page.evaluate("document.querySelector('#connection')?.textContent")
                 == message, f"Display did not say {message}")

    def press(self, selector, message):
        self.page.click(selector)
        wait_for(lambda: self.page.evaluate("document.querySelector('#key-status')?.textContent")
                 == message, f"Display did not report sending {message}")


def independent_row(work, build, name):
    # Keep this reader apart from the ports used by the gate and other lane runs.
    with Path(f"/tmp/braille-film-reader-{os.getuid()}.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return read_row(work, build, name)


def read_row(work, build, name):
    executable = os.environ.get("BRAILLE_QEMU", str(Path.home() / "qemu-local/bin/qemu-system-x86_64"))
    launcher = work / "reader-launcher"
    launcher.write_text("#!/usr/bin/env bash\nexport BRLAPI_HOST=127.0.0.1:39\n"
                        f"exec {shlex.quote(executable)} \"$@\"\n", encoding="utf-8")
    launcher.chmod(0o700)
    log = work / "independent.txt"
    with logged(log, sys.executable, "-B", str(ROOT / "host/rig/virtual_display.py"),
                "--display-port", "31759", "--api-display", "39") as reader:
        expect_line(log, r"^READY$", "Independent reader did not open", reader)
        with machine(name, "--braille", "--qemu", str(launcher)):
            guest = Guest(name, build)
            guest.install()
            guest.start_driver()
            guest.say(READER_TEXT)
            visual = expect_line(log, rf'^Visual "({READER_TEXT}) {{27}}"$',
                                 "Independent text readout differed", reader)
            dots = ["".join(str(bit + 1) for bit in range(8) if value & (1 << bit))
                    or " " for value in cells(READER_TEXT)]
            pattern = re.escape("|".join(dots))
            observed = expect_line(log, rf'^Braille "({pattern})"$',
                                   "Independent dot readout differed", reader)
    values = [sum(1 << (int(bit) - 1) for bit in value.strip())
              for value in observed[1].split("|")]
    return visual[0].rstrip('" ') + '"', values


def console_clips(film, terminal, display):
    page = display.page
    display.expect("")
    film.frame("01-console", 2, "A console in braille", "QNX shell", [], page)
    with terminal.open() as shell:
        display.expect(PROMPT, len(PROMPT))
        wait_for(lambda: any(line.startswith(PROMPT) for line in terminal.read()),
                 "Signed in prompt did not reach the terminal")
        terminal.frame(film, "01-console", 8, "A console in braille", page, size=29)
        print("PASS Console sign in. Shell prompt and all 40 browser cells agree.", flush=True)

        terminal.send("ls -1 names\n")
        wait_for(lambda: any("status.txt" in line for line in terminal.read()),
                 "File listing did not reach the terminal")
        display.press('[data-display="3"]', "Line up sent.")
        display.expect("status.txt")
        terminal.frame(film, "02-route", 4, "List files", page)

        terminal.send("cat service.log\n")
        wait_for(lambda: any(LOG in line for line in terminal.read()), "Long log line missing")
        display.expect(PROMPT, len(PROMPT))
        display.press('[data-display="3"]', "Line up sent.")
        display.expect(LOG)
        terminal.frame(film, "02-route", 5, "Read the long line", page, size=20)
        display.press("#pan-right", "Pan right sent.")
        display.expect(LOG, offset=40)
        terminal.frame(film, "02-route", 5, "Pan right", page, size=20)

        terminal.send("vi route.txt\n")
        display.expect(EDIT, 0)
        wait_for(lambda: terminal.read()[0].startswith(EDIT) and terminal.screen.cursor.x == 0,
                 "Editor did not open at the first cell")
        terminal.frame(film, "02-route", 4, "Move the editor cursor", page)
        display.press('[data-route="7"]', "Routing key 7 sent.")
        display.expect(EDIT, 6)
        wait_for(lambda: terminal.read()[0].startswith(EDIT) and
                 (terminal.screen.cursor.y, terminal.screen.cursor.x) == (0, 6),
                 "Terminal cursor did not move to cell 7")
        # The edit is proof of the cursor position. The still shows the move before the edit.
        terminal.frame(film, "02-route", 6, "Jump to cell 7", page)
        terminal.send("rX:wq\n")
        display.expect(PROMPT, len(PROMPT))
        terminal.send("exit\n")
        if shell.wait(timeout=10):
            raise RuntimeError("Console reader did not exit cleanly")
    if terminal.guest.ssh(f"cat {terminal.DIRECTORY}/route.txt") != "start Xard reader service\n":
        raise RuntimeError("Edit was not saved at the routed cell")
    print("PASS Listed files, read both ends of the log line, and edited at routed cell 7.", flush=True)


def message_clips(film, guest, display, relay, readout):
    page = display.page
    page.request("Page.reload", {}, page.session)
    wait_for(lambda: page.evaluate("document.querySelector('#key-status')?.textContent") == "",
             "The new display page did not open")
    display.link("Serial port connected")
    readout_line, readout_cells = readout
    guest.say(READER_TEXT)
    if display.expect(READER_TEXT) != readout_cells:
        raise RuntimeError("Independent readout and browser did not agree")
    film.frame("03-reader", 12, "The same row, read independently", "Independent reader",
               [readout_line], page, size=31)
    print("PASS Independent reader and browser agree on all 40 cells.", flush=True)

    trace = guest.say("Insert card", trace=True)
    display.expect("Insert card")
    film.frame("04-app", 12, "An app sends a message", "QNX shell", trace, page, size=30)
    print("PASS App wrote Insert card. All 40 browser cells agree.", flush=True)

    trace = guest.say("link ready", trace=True)
    display.expect("link ready")
    film.frame("05-reconnect", 4, "Serial link recovery", "QNX shell", trace, page, size=30)
    relay.close()
    display.link("Waiting for the serial port")
    display.expect("")
    film.frame("05-reconnect", 5, "Serial link recovery", "QNX shell", trace, page, size=30)
    relay.connect()
    display.link("Serial port connected")
    trace += guest.say("service ready", trace=True)
    display.expect("service ready")
    film.frame("05-reconnect", 7, "Serial link recovery", "QNX shell", trace, page, size=30)
    print("PASS Link closed, came back, and carried the correct next row.", flush=True)


def browser_clips(film, build, work, name, browser, readout):
    with machine(name, "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
        guest = Guest(name, build)
        guest.install()
        relay = Relay(guest.port())
        relay.connect()
        try:
            log = work / "bridge.txt"
            with logged(log, sys.executable, "-B", str(ROOT / "host/brl-view/bridge.py"),
                        "--serial-port", str(relay.port), "--http-port", "0") as bridge:
                url = expect_line(log, r"^OPEN (http://127\.0\.0\.1:\d+)/$",
                                  "Browser page did not open", bridge)[1]
                guest.start_driver()
                with Browser(browser, work).open(url) as page:
                    width, height = VIEWPORT
                    page.request("Emulation.setDeviceMetricsOverride",
                                 {"width": width, "height": height,
                                  "deviceScaleFactor": 1, "mobile": False}, page.session)
                    page.request("Emulation.setScrollbarsHidden", {"hidden": True}, page.session)
                    display = Display(page)
                    display.link("Serial port connected")
                    console_clips(film, Terminal(guest, work / "console.txt"), display)
                    message_clips(film, guest, display, relay, readout)
        finally:
            relay.close()


def gate_clip(film, table):
    rows = re.findall(r"^\| (\w+) \| [^\n|]+ \| (PASS|RED) \|$",
                      table.read_text(encoding="utf-8"), re.M)
    if rows != [(name, "PASS") for name in GATE_LABELS]:
        raise RuntimeError("A complete passing gate table is required")
    lines = [f"{'Test':<7}{'Checks':<56}Result", ""]
    lines.extend(f"{name:<7}{GATE_LABELS[name]:<56}{status}" for name, status in rows)
    film.frame("06-gate", 9, "The full test gate", "Fresh guest runs", lines, size=31)
    print("PASS All 9 gate rows came from the fresh run.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--prefix", default="l3-sol-a")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,26}", args.prefix):
        parser.error("Invalid guest name prefix")
    browser = os.environ.get("BRAILLE_BROWSER") or str(
        Path.home() / ".cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell")
    with tempfile.TemporaryDirectory(prefix="braille-film-") as temporary:
        work = Path(temporary)
        output = work / "evidence"
        output.mkdir()
        film = Film(work, output)
        table = args.build / "film-gate.table"
        if not table.is_file():
            raise RuntimeError("Run the fresh gate before capturing the film")
        readout = independent_row(work, args.build, f"{args.prefix}-2")
        browser_clips(film, args.build, work, f"{args.prefix}-1", browser, readout)
        gate_clip(film, table)
        film.render()
        check(output)
        args.output.mkdir(parents=True, exist_ok=True)
        for artifact in sorted(output.iterdir()):
            shutil.copyfile(artifact, args.output / artifact.name)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL film capture: {error}")
