# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Run the codelab service on a fresh guest and read its cells in the browser page (Rig B)."""
import importlib.util
import os
from pathlib import Path
import shlex
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("judge_path", ROOT / "evidence/6-G/judge-path.py")
judge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(judge)
Browser, expect_line, logged, wait_for = judge.Browser, judge.expect_line, judge.logged, judge.wait_for

LAB = "codelab/give-a-qnx-device-a-braille-display/brl-lab.c"
DOTS = [0x01, 0x03, 0x09] + [0] * 37
READ_CELLS = """Array.from(document.querySelectorAll('.cell'),
    cell => Array.from(cell.querySelectorAll('.dot')).reduce(
      (bits, dot, index) => bits | (dot.classList.contains('on') << index), 0))"""


def lab(args, work):
    binary = work / "brl-lab"
    judge.run("bash", "-c", "source ~/qnx800/qnxsdp-env.sh && qcc -Vgcc_ntox86_64 -std=gnu11 "
              "-Wall -Wextra -Werror -Iinclude -Isrc/core -Isrc/qnx " + LAB +
              ' src/core/baum.c src/qnx/serial.c -o "$1"', "build-lab", binary)
    with judge.guest(args, work) as (ssh, transfer, serial_port):
        destination = "/tmp/" if args.machine else "qnxuser@127.0.0.1:/tmp/"
        judge.run(*transfer, binary, destination)
        judge.run(*ssh, "echo qnxuser | sudo -S -p '' sh -c "
                  "'/tmp/brl-lab /dev/ser2 </dev/null >/tmp/brl-lab.log 2>&1 &'"
                  " && waitfor /dev/brl-lab 10")
        bridge_args = (sys.executable, "host/brl-view/bridge.py", "--serial-port", serial_port,
                       "--http-port", "0")
        bridge_log = work / "bridge.log"
        print("$ " + shlex.join(bridge_args))
        with logged(bridge_log, *bridge_args) as bridge:
            url = expect_line(bridge_log, r"^OPEN (http://127\.0\.0\.1:\d+)/$",
                              "The page did not open", bridge)[1]
            with Browser(args.browser, work).open(url) as page:
                wait_for(lambda: page.evaluate(
                    "document.querySelector('#connection')?.classList.contains('connected')"
                ), "The page did not show a serial connection")
                judge.run(*ssh, r"printf '\001\003\011' > /dev/brl-lab")
                wait_for(lambda: page.evaluate(READ_CELLS) == DOTS,
                         "The page did not show abc and 37 blank cells")
                print("Page drew abc: 1 | 12 | 14, then 37 blank cells.")


def main():
    parser = judge.argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, default=Path.home() / "qsti/qemu/output")
    parser.add_argument("--browser", default=os.environ.get("BRAILLE_BROWSER") or
                        judge.shutil.which("chrome-headless-shell") or judge.shutil.which("chromium"))
    parser.add_argument("--machine", help="Use the shared named guest runner")
    args = parser.parse_args()
    if not args.browser:
        parser.error("Set BRAILLE_BROWSER to the path of a browser executable")
    os.chdir(ROOT)
    print(judge.run(judge.STOCK_QEMU, "--version").splitlines()[0])
    with tempfile.TemporaryDirectory(prefix="braille-lab-") as directory:
        lab(args, Path(directory))
    print("PASS codelab. The lab service drew abc in the browser page.")


if __name__ == "__main__":
    try:
        main()
    except judge.subprocess.CalledProcessError as error:
        sys.exit(f"FAIL codelab: command exited {error.returncode}. {(error.stderr or '').strip()}")
    except (OSError, RuntimeError, judge.subprocess.TimeoutExpired) as error:
        sys.exit(f"FAIL codelab: {error}")
