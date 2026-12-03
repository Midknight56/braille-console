# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Build the entry, read its browser cells and send a routing key."""
import argparse
import base64
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/tests"))
from test_rigs import Browser, expect_line, logged, machine, wait_for
os.environ["PATH"] = str(Path(__file__).resolve().parents[2] / "tools") + os.pathsep + os.environ.get("PATH", "")  # PATH_TOOLS: repo copy of qvm first

DOTS = [0x13, 0x11, 0x07, 0x07, 0x15] + [0] * 35
STOCK_QEMU = "/usr/bin/qemu-system-x86_64"


def run(*args):
    print("$ " + shlex.join(map(str, args)), flush=True)
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=90).stdout


@contextmanager
def guest(args, work):
    if args.machine:
        print(f"$ qvm up {args.machine} --serial-link --qemu {STOCK_QEMU}")
        with machine(args.machine, "--serial-link", "--qemu", STOCK_QEMU):
            info = run("qvm", "info", args.machine)
            serial_port = re.search(r"^serial_link_tcp=(\d+)\b", info, re.M)[1]
            yield ["qvm", "ssh", args.machine], ["qvm", "put", args.machine], serial_port
        return

    ssh_args = ["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=2"]
    login = "qnxuser@127.0.0.1"
    auth = ["sshpass", "-p", "qnxuser"]
    ssh = auth + ["ssh", *ssh_args, "-p", "2222", login]
    scp = auth + ["scp", *ssh_args, "-P", "2222"]
    launcher = ("scripts/run-qemu.sh", str(args.image))
    print("$ " + shlex.join(launcher))
    os.environ["QEMU"] = STOCK_QEMU
    with logged(work / "guest.log", *launcher) as vm:
        def reachable():
            if vm.poll() is not None:
                log = (work / "guest.log").read_text(errors="replace")
                lines = log.strip().splitlines()
                raise RuntimeError("Guest launcher exited. " + (lines[-1] if lines else ""))
            return subprocess.run([*ssh, "true"], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=5).returncode == 0

        wait_for(reachable, "Could not reach the fresh guest on port 2222", timeout=180)
        yield ssh, scp, "5556"
    print("Stopped the judge guest.")


def check(args, work, route_read):
    with guest(args, work) as (ssh, transfer, serial_port):
        destination = "/tmp/" if args.machine else "qnxuser@127.0.0.1:/tmp/"
        run(*transfer, "build/x86_64/brl-baum", "build/x86_64/brlsay", route_read, destination)
        start_driver = (
            "echo qnxuser | sudo -S -p '' sh -c "
            "'/tmp/brl-baum -d /dev/ser2 </dev/null >/tmp/brl-baum.log 2>&1 &'"
            " && waitfor /dev/brl0 10"
        )
        run(*ssh, start_driver)
        bridge_args = (sys.executable, "host/brl-view/bridge.py", "--serial-port",
                       serial_port, "--http-port", "0")
        bridge_log = work / "bridge.log"
        print("$ " + shlex.join(bridge_args))
        with logged(bridge_log, *bridge_args) as bridge:
            url = expect_line(bridge_log, r"^OPEN (http://127\.0\.0\.1:\d+)/$",
                              "The page did not open", bridge)[1]
            with Browser(args.browser, work).open(url) as page:
                page.request("Emulation.setDeviceMetricsOverride",
                             {"width": 1040, "height": 780, "deviceScaleFactor": 1,
                              "mobile": False}, page.session)
                wait_for(lambda: page.evaluate(
                    "document.querySelector('#connection')?.classList.contains('connected')"
                ), "The page did not show a serial connection")
                run(*ssh, "/tmp/brlsay hello")
                wait_for(lambda: page.evaluate("""Array.from(document.querySelectorAll('.cell'),
                    cell => Array.from(cell.querySelectorAll('.dot')).reduce(
                      (bits, dot, index) => bits | (dot.classList.contains('on') << index), 0))""")
                    == DOTS, "The page did not draw the 40 expected cells")
                print("Page drew hello: 125 | 15 | 123 | 123 | 135, then 35 blank cells.")

                route_log = work / "route.log"
                print("$ " + shlex.join([*ssh, "/tmp/route-read"]))
                with logged(route_log, *ssh, "/tmp/route-read") as reader:
                    expect_line(route_log, "^READY$", "Guest reader did not take focus", reader)
                    page.click('[data-route="3"]')
                    wait_for(lambda: page.evaluate(
                        "document.querySelector('#key-status').textContent === 'Routing key 3 sent.'"
                    ), "The page did not send routing key 3")
                    print("Page sent routing key 3.")
                    if reader.wait(timeout=12):
                        raise RuntimeError(route_log.read_text().strip())
                    for line in route_log.read_text().splitlines()[1:]:
                        print(line)
                if args.screenshot:
                    shot = page.request("Page.captureScreenshot", {"format": "png"}, page.session)
                    args.screenshot.write_bytes(base64.b64decode(shot["data"]))
                    print(f"Saved {args.screenshot}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, default=Path.home() / "qsti/qemu/output")
    parser.add_argument("--browser", default=os.environ.get("BRAILLE_BROWSER") or
                        shutil.which("chrome-headless-shell") or shutil.which("chromium"))
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--machine", help="Use the shared named guest runner")
    args = parser.parse_args()
    if not args.browser:
        parser.error("Set BRAILLE_BROWSER to the path of a browser executable")
    os.chdir(ROOT)
    commit = run("git", "rev-parse", "--short", "HEAD").strip()
    print(f"Commit {commit}" + (" with uncommitted changes" if run("git", "-c", "core.autocrlf=true", "status", "--porcelain", "--untracked-files=no").strip() else ""))
    print(run(STOCK_QEMU, "--version").splitlines()[0])
    print(run("bash", "-c", 'source ~/qnx800/qnxsdp-env.sh && scripts/build.sh').strip())
    with tempfile.TemporaryDirectory(prefix="braille-judge-") as directory:
        work = Path(directory)
        route_read = work / "route-read"
        run("bash", "-c", 'source ~/qnx800/qnxsdp-env.sh && qcc -Vgcc_ntox86_64 '
            '-std=gnu11 -Wall -Wextra -Werror -Iinclude evidence/6-G/route-read.c -o "$1"',
            "build-route-read", route_read)
        check(args, work, route_read)
    print("PASS judge path. The page showed hello and the guest received routing key 3.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"FAIL judge path: command exited {error.returncode}. {(error.stderr or '').strip()}")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"FAIL judge path: {error}")
