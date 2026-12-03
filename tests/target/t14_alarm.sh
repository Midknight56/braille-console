#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail
cd -- "$(dirname -- "$0")/../.."
export PATH="$PWD/tools:$PATH"

if [[ $# != 2 || $1 != --focus-probe || ! $2 =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]]; then
    echo 'Usage: bash tests/target/t14_alarm.sh --focus-probe MACHINE' >&2
    exit 2
fi

source ~/qnx800/qnxsdp-env.sh >/dev/null
work=$(mktemp -d)
trap 'rm -f -- "$work"/{brl-baum,brlsay,brlterm,console,writer}; rmdir -- "$work"' EXIT
flags=(-Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/core -Isrc/libbrl)
qcc "${flags[@]}" src/qnx/*.c src/core/baum.c src/core/tables.c -lsecpol -o "$work/brl-baum"
qcc "${flags[@]}" src/brlterm/brlterm.c src/core/screen_model.c -o "$work/brlterm"
qcc "${flags[@]}" tools/brlsay.c src/libbrl/libbrl.c -o "$work/brlsay"

PYTHONPATH=tests/target:host/tests python3 -Bu - "$2" "$work" <<'PY'
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time

from t5_console import DOTS, Display
from test_rigs import command, logged, machine, wait_for


def probe(name, work):
    with machine(name, "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
        info = command("qvm", "info", name)
        port = re.search(r"^serial_link_tcp=(\d+)\b", info, re.M)
        if not port:
            raise RuntimeError("Rig B serial port is missing")
        command("qvm", "put", name, *(str(work / file) for file in
                ("brl-baum", "brlsay", "brlterm")), "/tmp/")
        command("qvm", "ssh", name, "mkfifo /tmp/t14-input")
        with socket.create_connection(("127.0.0.1", int(port[1])), timeout=5) as link:
            display = Display(link)
            command("qvm", "sudo", name, "/tmp/brl-baum -p 16 </dev/null >/tmp/t14-driver 2>&1 &")
            command("qvm", "ssh", name, "waitfor /dev/brl0 5")
            shell = (
                "sleep 30 >/tmp/t14-input & keeper=$!; "
                "trap 'kill \"$keeper\" 2>/dev/null; wait \"$keeper\" 2>/dev/null' 0; "
                "env LC_ALL=C ENV= PS1='brl> ' /tmp/brlterm </tmp/t14-input"
            )
            with logged(work / "console", "qvm", "ssh", name, shell) as console:
                display.expect("T14 focus probe shell", "brl> ", 5, 0)
                writer_cmd = "on -p 20 /bin/sh -c 'echo ready; exec /tmp/brlsay alarm'"
                writer_log = work / "writer"
                with logged(writer_log, "qvm", "ssh", name, writer_cmd) as writer:
                    def ready():
                        output = writer_log.read_text().splitlines()
                        if writer.poll() is not None:
                            raise RuntimeError(f"Raised priority writer exited: {' '.join(output)}")
                        return "ready" in output

                    wait_for(ready, "Raised priority writer did not start", timeout=5)
                    try:
                        row = display.next_row(time.monotonic() + 2)
                    except TimeoutError:
                        if writer.poll() is not None or console.poll() is not None:
                            raise RuntimeError("Writer or console exited during focus probe")
                        command("qvm", "ssh", name, "printf 'exit\\n' >/tmp/t14-input")
                        display.expect("T14 focus probe after shell exit", "alarm", None, 0)
                        if writer.wait(timeout=5) != 0:
                            raise RuntimeError("Writer did not finish after shell exit")
                        raise RuntimeError("Raised priority writer waited for brlterm to exit") from None
                    if row != bytes(DOTS[char] for char in "alarm".ljust(40)):
                        raise RuntimeError("Focus probe received an unexpected row")
                    display.expect("T14 focus probe shell restored", "brl> ", 5, 0)


signal.signal(signal.SIGTERM, signal.default_int_handler)
try:
    probe(sys.argv[1], Path(sys.argv[2]))
except (OSError, RuntimeError, subprocess.SubprocessError) as error:
    sys.exit(f"FAIL T14 focus probe. {error}")
PY
