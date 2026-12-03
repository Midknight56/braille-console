# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Record the live terminal and display together."""

import argparse
from contextlib import ExitStack, contextmanager
from decimal import Decimal
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
from threading import RLock

from boot import browser_cells, cold_guest, first_row, resume
from check import (ALARM_KEY, ALARM_LOGGED, ALARM_MESSAGE, ALARM_SHELL, ALARM_WAIT,
                   BANNED, BOOT_PROMPT, BOOT_START, CLIPS, OUTPUT, OWNER_ROW,
                   OWNER_WRITE, POLICY_LOADED, PROMPT, REFUSAL, check, join, probe)
from record import BrowserFrames, Terminal
from render import VIEWPORT, render, render_clip, write_captions


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host/tests"))
sys.path.insert(0, str(ROOT / "tests/target"))
from test_rigs import Browser, command, expect_line, logged, machine, wait_for
from t5_console import DOTS as CONSOLE_DOTS


DOTS = {**CONSOLE_DOTS, "@": 0x48, "I": 0x4A}
LOG = "power module ready. card reader online. service waiting for card."
EDIT = "start card reader service"
READER_TEXT = "service ready"
DIRECTORY = "/tmp/film-console"
POLICY_DIR = "/tmp/film-policy"
ALARM_DIR = "/tmp/film-alarm"
DURATIONS = {"01-console": 10, "02-route": 22, "03-reader": 8, "04-app": 8,
             "05-reconnect": 13, "06-gate": 10, "07-boot": 16, "08-alarm": 12}
POLICY_SCENE = f"""#!/bin/sh
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eu
cd {POLICY_DIR}
policy=$PWD/display.policy
test "$(secpol -Q)" = 'policy id:0'
test ! -e /dev/brl0
secpolpush "$policy"
on -d -S "$policy" -T brl_driver ./display -P "$policy" </dev/null >driver.log 2>&1
waitfor /dev/brl0 5
echo '{POLICY_LOADED}'
sleep 2
on -S "$policy" -T brl_owner -u 65534:65534 ./brlsay '{OWNER_ROW}'
echo '{OWNER_WRITE}'
sleep 2
on -S "$policy" -T default -u 65534:65534 ./write-check blocked
echo '{REFUSAL}'
"""
ALARM_SETUP = f"""set -eu
cd {ALARM_DIR}
policy=$PWD/display.policy
test "$(secpol -Q)" = 'policy id:0'
test ! -e /dev/brl0
secpolpush "$policy"
on -d -S "$policy" -T brl_driver ./brl-baum -P "$policy" -t english -p 24 \
    </dev/null >driver.log 2>&1
waitfor /dev/brl0 5
on -d -S "$policy" -T brl_alarm ./brlalert -b film_alarm -p 23 -n 20 \
    </dev/null >alert.log 2>&1
ENV= PS1='{ALARM_SHELL} ' on -p 18 -S "$policy" -T brl_owner -u 65534:65534 \
    ./brlterm </dev/null >shell.log 2>&1 &
"""


def cells(text, cursor=None, offset=0):
    values = [DOTS[char] for char in text[offset:offset + 40].ljust(40)]
    if cursor is not None and 0 <= cursor - offset < 40:
        values[cursor - offset] |= 0xC0
    return values


class Guest:
    def __init__(self, name, build):
        self.name = name
        self.programs = build / "build/x86_64"
        info = command("qvm", "info", self.name)
        self.ports = dict(re.findall(r"(\w+)=(\d+)\b", info))

    def ssh(self, script):
        return command("qvm", "ssh", self.name, script, timeout=15)

    def install(self):
        command("qvm", "put", self.name, *(self.programs / name for name in
                ("brl-baum", "brlterm", "brlsay")), "/tmp/")
        command("qvm", "sudo", self.name,
                "/tmp/brl-baum -d /dev/ser2 </dev/null >/tmp/film-driver.log 2>&1 &")
        self.ssh("waitfor /dev/brl0 8")

    def prepare_console(self):
        command("qvm", "sudo", self.name, "hostname qnx")
        identity = self.ssh("uname -a")
        if not identity.startswith("QNX qnx ") or BANNED.search(identity):
            raise RuntimeError("The guest identity is not ready to record")
        self.ssh(
            f"set -e; mkdir -p {DIRECTORY}/names {DIRECTORY}/terminfo/x; "
            f"cd {DIRECTORY}; touch names/events.log names/status.txt; "
            f"printf '%s\\n' {shlex.quote(LOG)} >service.log; "
            f"printf '%s\\n' {shlex.quote(EDIT)} >route.txt"
        )
        xterm = Path(os.environ["QNX_TARGET"]) / "usr/share/terminfo/x/xterm"
        command("qvm", "put", self.name, xterm, f"{DIRECTORY}/terminfo/x/")

    def terminal(self, program):
        # The machine runner reserves the port. The capture needs an interactive SSH channel.
        script = (f"cd {DIRECTORY} && exec env HOME={DIRECTORY} LC_ALL=C ENV= "
                  f"TERMINFO={DIRECTORY}/terminfo PATH=/tmp:$PATH PS1={shlex.quote(PROMPT)} "
                  f"PS2='> ' {program}")
        return ["sshpass", "-p", "qnxuser", "ssh", "-tt", "-o", "LogLevel=ERROR",
                "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                "-o", "ConnectTimeout=8", "-p", self.ports["ssh_port"],
                "qnxuser@127.0.0.1", script]

    def say(self, text):
        self.ssh(f"/tmp/brlsay {shlex.quote(text)}")


class FilmBrowser(Browser):
    def __init__(self, binary, work):
        super().__init__(binary, work)
        self.lock = RLock()

    def request(self, method, params, session=None):
        with self.lock:
            return super().request(method, params, session)


class Display:
    def __init__(self, page):
        self.page = page

    def cells(self):
        return browser_cells(self.page)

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


class Bridge:
    def __init__(self, work, serial_port):
        self.log = work / "bridge.txt"
        self.serial_port = serial_port
        self.port = "0"
        self.process = ExitStack()

    def start(self):
        bridge = self.process.enter_context(logged(
            self.log, sys.executable, "-B", str(ROOT / "host/brl-view/bridge.py"),
            "--serial-port", self.serial_port, "--http-port", self.port,
        ))
        match = expect_line(self.log, r"^OPEN (http://127\.0\.0\.1:(\d+))/$",
                            "Browser page did not open", bridge)
        self.port = match[2]
        return match[1]

    def stop(self):
        self.process.close()


@contextmanager
def independent_reader(work, build, name):
    lock_path = Path(f"/tmp/braille-film-reader-{os.getuid()}.lock")
    with lock_path.open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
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
                yield guest, log, reader


class Captures:
    def __init__(self, output, display):
        self.output = output
        self.display = display
        self.raw = output / "raw"
        self.raw.mkdir()
        self.takes = []

    @contextmanager
    def take(self, stem, terminal):
        with BrowserFrames(self.display.page, self.raw / stem).open() as camera:
            yield camera
            camera.at(DURATIONS[stem])
        self.takes.append((stem, terminal, camera))

    def save(self):
        for stem, terminal, camera in self.takes:
            source = {
                "asciicast": terminal.cast.relative_to(self.output).as_posix(),
                "browser_frames": camera.folder.relative_to(self.output).as_posix(),
                "start": round(camera.start - terminal.origin(), 6),
                "duration": DURATIONS[stem],
            }
            (self.output / f"{stem}.source.json").write_text(json.dumps(source, indent=2) + "\n",
                                                           encoding="utf-8")


def console_clips(captures, guest):
    display = captures.display
    terminal = Terminal(captures.raw / "console.cast")
    with ExitStack() as session:
        session.enter_context(terminal.open(guest.terminal("brlterm")))
        wait_for(lambda: any(line.startswith(PROMPT) for line in terminal.lines()),
                 "Guest prompt did not reach the terminal")
        display.expect(PROMPT, len(PROMPT))
        with captures.take("01-console", terminal) as camera:
            camera.at(1.4)
            terminal.send("uname -a\r")
            wait_for(lambda: any(line.startswith("QNX ") for line in terminal.lines()),
                     "Guest identity did not reach the terminal")
            for index, key in enumerate("echo console ready\r"):
                camera.at(3.6 + index * 0.045)
                terminal.send(key)
            wait_for(lambda: any(line.startswith("console ready") for line in terminal.lines()),
                     "Console message did not reach the terminal")
            display.expect(PROMPT, len(PROMPT))
            display.press('[data-display="3"]', "Line up sent.")
            display.expect("console ready")
        print("PASS Live console prompt, identity and matching display row.", flush=True)

        with captures.take("02-route", terminal) as camera:
            camera.at(0.8)
            terminal.send("ls -1 names\r")
            wait_for(lambda: any("status.txt" in line for line in terminal.lines()),
                     "File listing did not reach the terminal")
            display.expect(PROMPT, len(PROMPT))
            display.press('[data-display="3"]', "Line up sent.")
            display.expect("status.txt")
            camera.at(5)
            terminal.send("cat service.log\r")
            wait_for(lambda: any(LOG in line for line in terminal.lines()), "Long line missing")
            display.expect(PROMPT, len(PROMPT))
            display.press('[data-display="3"]', "Line up sent.")
            display.expect(LOG)
            camera.at(9)
            display.press("#pan-right", "Pan right sent.")
            display.expect(LOG, offset=40)
            camera.at(13)
            terminal.send("vi route.txt\r")
            display.expect(EDIT, 0)
            wait_for(lambda: terminal.lines()[0].startswith(EDIT) and terminal.cursor() == (0, 0),
                     "Editor did not open at the first cell")
            camera.at(16)
            display.press('[data-route="7"]', "Routing key 7 sent.")
            display.expect(EDIT, 6)
            wait_for(lambda: terminal.cursor() == (0, 6), "Terminal cursor did not move to cell 7")
            camera.at(19.5)
            terminal.send("rX:wq\r")
            display.expect(PROMPT, len(PROMPT))
        terminal.send("exit\r")
        terminal.wait()
    if guest.ssh(f"cat {DIRECTORY}/route.txt") != "start Xard reader service\n":
        raise RuntimeError("Edit was not saved at the routed cell")
    print("PASS Listed files, panned the long line, and saved the edit in cell 7.", flush=True)


def reader_clip(captures, guest, independent):
    reader_guest, log, reader = independent
    display = captures.display
    display.page.request("Page.reload", {}, display.page.session)
    display.link("Serial port connected")
    terminal = Terminal(captures.raw / "reader.cast")
    offset = log.stat().st_size
    arguments = [sys.executable, "-B", str(ROOT / "film/record.py"), str(log),
                 str(offset), READER_TEXT]
    with ExitStack() as session:
        with captures.take("03-reader", terminal) as camera:
            session.enter_context(terminal.open(arguments))
            camera.at(1.3)
            guest.say(READER_TEXT)
            reader_guest.say(READER_TEXT)
            display.expect(READER_TEXT)
            visual = rf'^Visual "{re.escape(READER_TEXT.ljust(40))}"$'
            expect_line(log, visual, "Independent reader did not report the expected text row", reader)
            wait_for(lambda: terminal.lines()[0].startswith(READER_TEXT),
                     "The matching reader text did not reach the recorded terminal")
            dots = ["".join(str(bit + 1) for bit in range(8) if value & (1 << bit)) or " "
                    for value in cells(READER_TEXT)]
            expect_line(log, rf'^Braille "{re.escape("|".join(dots))}"$',
                        "Independent dot readout differed", reader)
        terminal.wait()
    print("PASS Both live displays agree on all 40 cells.", flush=True)


def app_clips(captures, guest, bridge):
    display = captures.display
    terminal = Terminal(captures.raw / "app.cast")
    with ExitStack() as session:
        with captures.take("04-app", terminal) as camera:
            session.enter_context(terminal.open(guest.terminal("/bin/sh -i")))
            wait_for(lambda: any(line.startswith(PROMPT) for line in terminal.lines()),
                     "App session prompt did not appear")
            camera.at(1.3)
            terminal.send("brlsay 'Insert card'\r")
            display.expect("Insert card")
        print("PASS App wrote Insert card. All 40 cells agree.", flush=True)

        with captures.take("05-reconnect", terminal) as camera:
            camera.at(0.7)
            terminal.send("brlsay 'link ready'\r")
            display.expect("link ready")
            camera.at(3)
            bridge.stop()
            display.link("Display bridge unavailable")
            display.expect("")
            camera.at(6)
            bridge.start()
            display.link("Serial port connected")
            camera.at(8)
            terminal.send("brlsay 'service ready'\r")
            display.expect("service ready")
        terminal.send("exit\r")
        terminal.wait()
    print("PASS Bridge stopped and restarted. The next row matches all 40 cells.", flush=True)


def install_policy_scene(guest, work):
    policy = work / "display.policy"
    probe = work / "write-check"
    scene = work / "scene.sh"
    scene.write_text(POLICY_SCENE, encoding="utf-8")
    command("secpolcompile", "-m", "-p", "1806", "-o", policy, ROOT / "policy/brl.policy")
    command("qcc", "-Vgcc_ntox86_64", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
            "-Iinclude", ROOT / "tests/target/t8_client.c", "-o", probe)
    driver = work / "display"
    shutil.copy2(guest.programs / "brl-baum", driver)
    guest.ssh(f"mkdir -m 0755 {POLICY_DIR}")
    command("qvm", "put", guest.name, policy, probe, scene, driver, guest.programs / "brlsay",
            POLICY_DIR)
    command("qvm", "sudo", guest.name,
            f"chown 0 {POLICY_DIR} {POLICY_DIR}/* && chmod go-w {POLICY_DIR} {POLICY_DIR}/*")


def policy_clip(captures, guest):
    display = captures.display
    display.expect("")
    terminal = Terminal(captures.raw / "policy.cast")
    with captures.take("06-gate", terminal) as camera:
        with terminal.open(["qvm", "sudo", guest.name, f"sh {POLICY_DIR}/scene.sh"]):
            wait_for(lambda: any(line.rstrip() == POLICY_LOADED for line in terminal.lines()),
                     "Display policy load was not visible")
            display.expect(OWNER_ROW)
            wait_for(lambda: any(line.rstrip() == REFUSAL for line in terminal.lines()),
                     "Write refusal was not visible")
            terminal.wait()
        camera.at(DURATIONS["06-gate"])
        if display.cells() != cells(OWNER_ROW):
            raise RuntimeError("Browser row changed after the refused write")
    print("PASS The owner row reached all 40 cells and stayed after the refused write.", flush=True)


@contextmanager
def film_page(browser, work, bridge, fragment=""):
    try:
        with FilmBrowser(browser, work).open(bridge.start() + fragment) as page:
            width, height = VIEWPORT
            page.request("Emulation.setDeviceMetricsOverride",
                         {"width": width, "height": height, "deviceScaleFactor": 1,
                          "mobile": False}, page.session)
            page.request("Emulation.setScrollbarsHidden", {"hidden": True}, page.session)
            display = Display(page)
            display.link("Serial port connected")
            yield display
    finally:
        bridge.stop()


def boot_clip(build, work, output, name, browser, captures=None):
    work.mkdir()

    def install(guest):
        command("bash", build / "scripts/boot-install.sh", guest)
        # Commit the boot partition before the runner cuts power.
        command("qvm", "sudo", guest, "mount -ur /boot")

    with cold_guest(name, work, install) as (port, monitor, console):
        bridge = Bridge(work, str(port))
        with film_page(browser, work, bridge) as display:
            display.link("Serial port connected")
            display.expect("")
            if captures is None:
                captures = Captures(output, display)
            captures.display = display
            terminal = Terminal(captures.raw / "boot.cast")
            power = work / "power.txt"
            watcher = [
                "bash", "-c",
                'while [[ ! -f "$1" ]]; do sleep 0.03; done; cat "$1"; '
                'timeout 14 tail -n +1 -f -s 0.05 "$2" || [[ $? == 124 ]]',
                "local-console", str(power), str(console),
            ]
            with captures.take("07-boot", terminal) as camera, terminal.open(watcher):
                camera.at(0.6)
                power.write_text(BOOT_START + "\n\n", encoding="utf-8")
                first_row(display.cells, resume(monitor))
                wait_for(lambda: any(BOOT_PROMPT in line for line in terminal.lines()),
                         "The local serial console did not show the shell prompt")
                camera.at(DURATIONS["07-boot"])
                terminal.wait()
    return captures


def install_alarm_scene(guest, work):
    policy = work / "display.policy"
    writer = work / "alarm-writer"
    setup = work / "setup.sh"
    setup.write_text(ALARM_SETUP, encoding="utf-8")
    command("secpolcompile", "-m", "-p", "1806", "-o", policy, ROOT / "policy/brl.policy")
    command("qcc", "-Vgcc_ntox86_64", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
            ROOT / "film/alarm-writer.c", "-lslog2", "-o", writer)
    guest.ssh(f"mkdir -m 0755 {ALARM_DIR}")
    command("qvm", "put", guest.name, policy, writer, setup, *(guest.programs / name for name in
            ("brl-baum", "brlterm", "brlalert")), ALARM_DIR)
    command("qvm", "sudo", guest.name,
            f"chown 0 {ALARM_DIR} {ALARM_DIR}/* && chmod go-w {ALARM_DIR} {ALARM_DIR}/* "
            f"&& sh {ALARM_DIR}/setup.sh")


def record_alarm(captures, display, guest):
    shell = cells(ALARM_SHELL, len(ALARM_SHELL) + 1)
    # The English table uses two capital signs for ALARM and one cell for the colon.
    alarm = [0x20, 0x20, *(DOTS[letter] for letter in "alarm"), 0x12,
             0, *(DOTS[letter] for letter in ALARM_MESSAGE)]
    alarm += [0] * (40 - len(alarm))

    def expect_row(text, dots):
        def reading():
            return display.page.evaluate("document.querySelector('#row-text').textContent")

        try:
            wait_for(lambda: display.cells() == dots and reading() == text,
                     f"Display text or dots differed for {text!r}", timeout=4)
        except RuntimeError as error:
            raise RuntimeError(f"{error}. Read {reading()!r} with cells {display.cells()}.") from error

    expect_row(ALARM_SHELL, shell)
    terminal = Terminal(captures.raw / "alarm.cast")
    # qvm sudo wraps its command in single quotes. Pass the writer's message
    # using double quotes inside that command.
    watcher = ["bash", "-ec", 'printf "%s\\n" "$1"; read -r trigger; shift; exec "$@"',
               "alarm", ALARM_WAIT, "qvm", "sudo", guest.name,
               f'{ALARM_DIR}/alarm-writer "{ALARM_MESSAGE}"']
    with terminal.open(watcher):
        wait_for(lambda: any(line.rstrip() == ALARM_WAIT for line in terminal.lines()),
                 "Log writer did not become ready")
        with captures.take("08-alarm", terminal) as camera:
            camera.at(2.5)
            terminal.send("\r")
            wait_for(lambda: any(line.rstrip() == ALARM_LOGGED for line in terminal.lines()),
                     "Critical log entry was not written", timeout=4)
            terminal.wait()
            expect_row(f"ALARM: {ALARM_MESSAGE}", alarm)
            camera.at(7)
            expect_row(f"ALARM: {ALARM_MESSAGE}", alarm)
            display.press('[data-route="3"]', ALARM_KEY)
            expect_row(ALARM_SHELL, shell)
            camera.at(11.5)
            expect_row(ALARM_SHELL, shell)
    print("PASS Critical log entry reached all 40 cells. The routing key restored the shell row.")


def alarm_clip(build, work, output, name, browser, captures=None):
    work.mkdir()
    with machine(name, "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
        guest = Guest(name, build)
        bridge = Bridge(work, guest.ports["serial_link_tcp"])
        try:
            with film_page(browser, work, bridge, "#english") as display:
                install_alarm_scene(guest, work)
                if captures is None:
                    captures = Captures(output, display)
                captures.display = display
                record_alarm(captures, display, guest)
        except RuntimeError:
            print(guest.ssh(f"cd {ALARM_DIR} && cat shell.log 2>/dev/null || true").strip(),
                  file=sys.stderr)
            raise
    return captures


def live_clips(build, work, output, prefix, browser):
    with machine(f"{prefix}-1", "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
        guest = Guest(f"{prefix}-1", build)
        guest.install()
        guest.prepare_console()
        bridge = Bridge(work, guest.ports["serial_link_tcp"])
        with film_page(browser, work, bridge) as display:
            captures = Captures(output, display)
            console_clips(captures, guest)
            with independent_reader(work, build, f"{prefix}-2") as independent:
                reader_clip(captures, guest, independent)
            app_clips(captures, guest, bridge)

    policy_work = work / "policy"
    policy_work.mkdir()
    with machine(f"{prefix}-3", "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
        guest = Guest(f"{prefix}-3", build)
        install_policy_scene(guest, policy_work)
        bridge = Bridge(policy_work, guest.ports["serial_link_tcp"])
        with film_page(browser, policy_work, bridge) as display:
            captures.display = display
            policy_clip(captures, guest)
    boot_clip(build, work / "boot", output, f"{prefix}-4", browser, captures)
    alarm_clip(build, work / "alarm", output, f"{prefix}-5", browser, captures)
    captures.save()


def interrupt(_signal, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--prefix", default="braille-console-g3")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--boot-only", action="store_true")
    options.add_argument("--alarm-only", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,26}", args.prefix):
        parser.error("Invalid guest name prefix")
    browser = os.environ.get("BRAILLE_BROWSER") or str(
        Path.home() / ".cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell")
    with tempfile.TemporaryDirectory(prefix="braille-film-") as temporary:
        work = Path(temporary)
        output = work / "evidence"
        output.mkdir()
        if args.boot_only or args.alarm_only:
            if args.boot_only:
                boot_clip(args.build, work / "boot", output, f"{args.prefix}-4", browser).save()
                selected = "07-boot"
            else:
                alarm_clip(args.build, work / "alarm", output, f"{args.prefix}-5", browser).save()
                selected = "08-alarm"
            duration = render_clip(output, work, selected)
            durations = [duration if stem == selected else
                         Decimal(probe(OUTPUT / f"{stem}.mp4")["streams"][0]["duration"])
                         for stem in CLIPS]
            write_captions(output, durations)
        else:
            live_clips(args.build, work, output, args.prefix, browser)
            render(output, work)
            join(output)
            check(output)
        shutil.copytree(output, OUTPUT, dirs_exist_ok=True)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL film capture: {error}")
