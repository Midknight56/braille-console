# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Compare every text write with the cells on the independent display."""
import queue
import select
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
import os
os.environ["PATH"] = str(Path(__file__).resolve().parents[2] / "tools") + os.pathsep + os.environ.get("PATH", "")  # PATH_TOOLS: repo copy of qvm first


def open_display(port):
    for _ in range(100):
        try:
            display = socket.create_connection(("127.0.0.1", port), timeout=1)
        except ConnectionRefusedError:
            time.sleep(0.1)
        else:
            display.settimeout(None)
            display.sendall(b"cells 40\n")
            return display
    raise RuntimeError("virtual display did not open")


def read_rows(display, rows):
    with display.makefile("r", encoding="latin1") as lines:
        for line in lines:
            if line.startswith('Braille "'):
                dots = line.rstrip("\r\n").removeprefix('Braille "').removesuffix('"')
                rows.put(bytes(sum(1 << (int(dot) - 1) for dot in cell.strip())
                               for cell in dots.split("|")))


def expect_row(rows, expected, label, previous, initial=False):
    end = time.monotonic() + 5
    want = expected.ljust(40, b"\0")
    last = previous
    while time.monotonic() < end:
        try:
            last = rows.get(timeout=max(0, end - time.monotonic()))
        except queue.Empty:
            break
        if last == want:
            return want
        # The display can show its own status row until the first app write.
        if not initial and last != previous:
            break
    raise RuntimeError(f"{label}: expected {want.hex()}, read {last.hex()}")


def run(machine, port, column, guest_ready, ready):
    rows = queue.Queue()
    fixture = Path(__file__).with_name("t3_cases.tsv")
    cases = [line.split() for line in fixture.read_text().splitlines()
             if line and not line.startswith("#")]
    assert len(cases) == 200
    assert len({case[0] for case in cases}) == len(cases)
    with open_display(port) as display:
        reader = threading.Thread(target=read_rows, args=(display, rows), daemon=True)
        reader.start()
        Path(ready).touch()
        # The host test launcher waits for the guest and service before signaling.
        while not Path(guest_ready).exists():
            time.sleep(0.1)
        # qvm ssh closes stdin. Use its guest port for the streaming caller.
        guest_port = Path(guest_ready).read_text().strip()
        command = ["sshpass", "-p", "qnxuser", "ssh", "-T",
                   "-o", "StrictHostKeyChecking=no",
                   "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
                   "-p", guest_port, "qnxuser@127.0.0.1", "/tmp/t3_client"]
        previous = bytes(40)
        with subprocess.Popen(command, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE) as client:
            try:
                for i, case in enumerate(cases, 1):
                    expected = bytes.fromhex(case[column])
                    assert expected.ljust(40, b"\0") != previous
                    client.stdin.write(bytes.fromhex(case[0]) + b"\n")
                    client.stdin.flush()
                    readable, _, _ = select.select([client.stdout], [], [], 5)
                    if not readable or client.stdout.readline() != b"WRITTEN\n":
                        raise RuntimeError(f"row {i}: library caller did not acknowledge write")
                    previous = expect_row(rows, expected, f"row {i}", previous,
                                          initial=i == 1)
                client.stdin.close()
                if client.wait(timeout=10):
                    raise RuntimeError("library caller exited with an error")
            finally:
                if client.poll() is None:
                    client.kill()
        subprocess.run(["qvm", "ssh", machine, "/tmp/brlsay 'Say now!'"],
                       check=True, timeout=15)
        want = bytes.fromhex("4e013d001d153a2e" if column == 1
                             else "200e013d001d153a16")
        expect_row(rows, want, "brlsay", previous)
        display.shutdown(socket.SHUT_RDWR)
        reader.join(timeout=2)
    print(f"PASS T3 {'computer' if column == 1 else 'english'}: "
          "200 library writes and brlsay matched the display")


if __name__ == "__main__":
    try:
        run(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), *sys.argv[4:])
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"T3: {error}") from error
