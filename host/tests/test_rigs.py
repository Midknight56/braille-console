# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Read both displays independently and send keys from their controls."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import selectors
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
os.environ["PATH"] = str(Path(__file__).resolve().parents[2] / "tools") + os.pathsep + os.environ.get("PATH", "")  # PATH_TOOLS: repo copy of qvm first

CELLS = list(range(38)) + [0x80, 0xFF]
PAN_BYTES = "DISPLAY 1B 24 10 1B 24 00"
RIG_A = Path("host/rig/virtual_display.py")
RIG_B = Path("host/brl-view/bridge.py")


def wait_for(check, label, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = check()
        if result:
            return result
        time.sleep(0.1)
    raise RuntimeError(label)


def command(*args, timeout=45):
    return subprocess.run(args, check=True, capture_output=True, text=True,
                          timeout=timeout).stdout


def machine_state(name):
    return command("systemctl", "show", "-p", "ActiveState", "--value",
                   f"qvm-{name}").strip()


@contextmanager
def machine(name, *args):
    if machine_state(name) in ("active", "activating"):
        raise RuntimeError(f"Machine name already in use: {name}")
    owned = False
    try:
        for attempt in range(16):
            owned = True
            boot = subprocess.run(["qvm", "up", name, *args], capture_output=True,
                                  text=True, timeout=200)
            if boot.returncode == 0:
                break
            detail = boot.stderr.strip() or boot.stdout.strip()
            if "qvm: limit reached:" in detail:
                owned = False
                if attempt == 15:
                    raise RuntimeError("No free test machine slot after 30 minutes")
                print("Waiting two minutes for a test machine slot.")
                time.sleep(120)
                continue
            if f"qvm: {name} is already up" in detail:
                owned = False
            raise RuntimeError(f"Could not start named test machine: {name}")
        yield
    finally:
        if owned:
            command("qvm", "down", name)
            if machine_state(name) != "inactive":
                raise RuntimeError(f"Test machine is still active: {name}")
            print(f"Stopped test machine {name}.")


@contextmanager
def logged(log, *args):
    with log.open("wb") as output:
        process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=output,
                                   stderr=subprocess.STDOUT)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            process.stdin.close()


def match_log(log, pattern):
    return re.search(pattern, log.read_text(errors="replace"), re.MULTILINE)


def expect_line(log, pattern, label, process=None):
    def check():
        match = match_log(log, pattern)
        if match:
            return match
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"Display launcher exited {process.returncode}")
        return None

    try:
        return wait_for(check, label, timeout=20)
    except RuntimeError as error:
        raise RuntimeError(f"{error}\n{log.read_text(errors='replace').strip()}") from error


def expect_exit(process, log, expected):
    if process.wait(timeout=15) or not match_log(log, f"^{expected}$"):
        raise RuntimeError(f"Serial key bytes did not match. {log.read_text().strip()}")
    print(expected)


class Browser:
    def __init__(self, binary, work):
        self.binary = binary
        self.work = work
        self.buffer = b""
        self.next_id = 0

    @contextmanager
    def open(self, url):
        with (self.work / "browser.log").open("wb") as stderr:
            self.process = subprocess.Popen(
                ["bash", "-c", 'exec "$@" 3<&0 4>&1', "browser", self.binary,
                 "--headless", "--disable-gpu", "--no-first-run",
                 "--no-default-browser-check", "--disable-background-networking",
                 "--remote-debugging-pipe", f"--user-data-dir={self.work / 'profile'}"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
            )
            try:
                target = self.request("Target.createTarget", {"url": "about:blank"})
                attachment = self.request(
                    "Target.attachToTarget", {"targetId": target["targetId"], "flatten": True}
                )
                self.session = attachment["sessionId"]
                self.request("Page.navigate", {"url": url}, self.session)
                yield self
            finally:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
                self.process.stdin.close()
                self.process.stdout.close()

    def request(self, method, params, session=None):
        self.next_id += 1
        request = {"id": self.next_id, "method": method, "params": params}
        if session:
            request["sessionId"] = session
        self.process.stdin.write(json.dumps(request).encode() + b"\0")
        self.process.stdin.flush()
        with selectors.DefaultSelector() as read:
            read.register(self.process.stdout, selectors.EVENT_READ)
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                while b"\0" in self.buffer:
                    packet, self.buffer = self.buffer.split(b"\0", 1)
                    reply = json.loads(packet)
                    if reply.get("id") == self.next_id:
                        if "error" in reply:
                            raise RuntimeError(f"{method}: {reply['error']}")
                        return reply["result"]
                if not read.select(max(0, deadline - time.monotonic())):
                    break
                data = os.read(self.process.stdout.fileno(), 65536)
                if not data:
                    break
                self.buffer += data
        raise RuntimeError(f"Browser did not answer {method}. "
                           f"{(self.work / 'browser.log').read_text().strip()}")

    def evaluate(self, expression):
        result = self.request("Runtime.evaluate",
                              {"expression": expression, "returnByValue": True},
                              self.session)
        if "exceptionDetails" in result:
            raise RuntimeError(f"Page script error: {result['result'].get('description')}")
        return result["result"].get("value")

    def click(self, selector):
        x, y = self.evaluate(f"""(() => {{
          const button = document.querySelector({json.dumps(selector)});
          button.scrollIntoView({{block: 'center'}});
          const box = button.getBoundingClientRect();
          return [box.x + box.width / 2, box.y + box.height / 2];
        }})()""")
        for action in ("mousePressed", "mouseReleased"):
            self.request("Input.dispatchMouseEvent",
                         {"type": action, "x": x, "y": y, "button": "left",
                          "clickCount": 1}, self.session)


def rig_a(prefix, work, guest):
    qemu = os.environ.get("BRAILLE_QEMU", str(Path.home() / "qemu-local/bin/qemu-system-x86_64"))
    wrapper = work / "rig-a-qemu"
    wrapper.write_text(f"#!/bin/bash\nexport BRLAPI_HOST=127.0.0.1:32\nexec {shlex.quote(qemu)} \"$@\"\n")
    wrapper.chmod(0o700)
    name = f"{prefix}-1"
    log = work / "rig-a.log"
    guest_log = work / "guest-a.log"
    with logged(log, sys.executable, str(RIG_A)) as display:
        expect_line(log, r"^READY$", "Rig A display did not open", display)
        with machine(name, "--braille", "--qemu", str(wrapper)):
            command("qvm", "put", name, str(guest), "/tmp/")
            with logged(guest_log, "qvm", "ssh", name, "/tmp/display_guest a") as serial:
                dots = ["".join(str(bit + 1) for bit in range(8) if cell & (1 << bit))
                        or " " for cell in CELLS]
                expected = f'Braille "{chr(124).join(dots)}"'
                expect_line(log, f"^{re.escape(expected)}$",
                            "Independent display row did not match all 40 cells", display)
                print(expected)
                print("PASS Rig A: independent reader matched all 40 dots.")
                display.stdin.write(b"FwinRt\n")
                display.stdin.flush()
                expect_line(guest_log, f"^{PAN_BYTES}$", "Pan right did not reach the guest")
                print(PAN_BYTES)
                display.stdin.write(b"Route 3\n")
                display.stdin.flush()
                expect_exit(serial, guest_log, "ROUTE 1B 27 04 1B 27 00")
                print("PASS Rig A: display and routing keys reached the guest.")


def rig_b(prefix, work, guest, browser_bin):
    name = f"{prefix}-2"
    log = work / "rig-b.log"
    guest_log = work / "guest-b.log"
    with machine(name, "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
        port = re.search(r"^serial_link_tcp=(\d+)\b", command("qvm", "info", name), re.M)
        if not port:
            raise RuntimeError("No second port listed for the test machine")
        with logged(log, sys.executable, str(RIG_B), "--serial-port", port[1],
                    "--http-port", "0") as bridge:
            url = expect_line(log, r"^OPEN (http://127\.0\.0\.1:\d+)/$",
                              "Rig B page did not open", bridge)[1]

            def connected():
                with urllib.request.urlopen(url + "/state", timeout=2) as response:
                    return json.load(response)["connected"]

            wait_for(connected, "Rig B did not connect to the second serial port")
            command("qvm", "put", name, str(guest), "/tmp/")
            with Browser(browser_bin, work).open(url) as browser, logged(
                guest_log, "qvm", "ssh", name, "/tmp/display_guest b"
            ) as serial:
                def rendered():
                    dots = browser.evaluate("""Array.from(document.querySelectorAll('.cell'),
                      cell => Array.from(cell.querySelectorAll('.dot'), dot =>
                        [dot.classList.contains('on'), getComputedStyle(dot).backgroundColor]))""")
                    if not dots or len(dots) != 40 or any(len(cell) != 8 for cell in dots):
                        return None
                    actual = [sum(1 << bit for bit, dot in enumerate(cell) if dot[0]) for cell in dots]
                    if actual != CELLS:
                        return None
                    colors = {on: {color for cell in dots for state, color in cell if on == state}
                              for on in (False, True)}
                    if not colors[False].isdisjoint(colors[True]):
                        raise RuntimeError("Lit and unlit dots have the same visible style")
                    return actual

                cells = wait_for(rendered, "Browser did not draw all 40 expected cells")
                print("CELLS", bytes(cells).hex(" ").upper())
                print("PASS Rig B: browser drew all 40 cells from stock QEMU.")
                for selector, message in (("#pan-right", "Pan right sent."),
                                          ('[data-route="27"]', "Routing key 27 sent.")):
                    browser.click(selector)
                    wait_for(lambda: browser.evaluate(
                        f"document.querySelector('#key-status').textContent === {json.dumps(message)}"
                    ), "Browser click was not sent")
                expect_line(guest_log, f"^{PAN_BYTES}$", "Pan right did not reach the guest")
                print(PAN_BYTES)
                expect_exit(serial, guest_log, "ROUTE 1B 27 1B 1B 1B 27 00")
                print("PASS Rig B: browser click sent both press and release packets.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("machine_prefix", nargs="?", default="braille-console-g4")
    parser.add_argument("--browser", default=os.environ.get("BRAILLE_BROWSER") or
                        next((exe for name in ("chrome-headless-shell", "chromium", "google-chrome")
                              if (exe := shutil.which(name))), None))
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,28}", args.machine_prefix):
        parser.error("Invalid machine prefix")
    missing = [str(entry) for entry in (RIG_A, RIG_B) if not entry.is_file()]
    if missing:
        raise RuntimeError("Missing display launchers: " + ", ".join(missing))
    if not args.browser:
        parser.error("Set BRAILLE_BROWSER to a Linux Chromium or Chrome executable")
    with tempfile.TemporaryDirectory(prefix="qnx-braille-rigs-") as temp:
        work = Path(temp)
        guest = work / "display_guest"
        command("qcc", "-Vgcc_ntox86_64", "-Wall", "-Wextra", "-Werror",
                "host/tests/display_guest.c", "-o", str(guest))
        rig_a(args.machine_prefix, work, guest)
        rig_b(args.machine_prefix, work, guest, args.browser)
    print("PASS 6 E: both displays and both key paths.")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"FAIL 6 E: command {error.cmd[0]} exited {error.returncode}: {error.stderr.strip()}")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"FAIL 6 E: {error}")
