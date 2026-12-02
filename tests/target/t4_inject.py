#!/usr/bin/env python3
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
import socket
import subprocess
import sys
import os
from pathlib import Path
os.environ["PATH"] = str(Path(__file__).resolve().parents[2] / "tools") + os.pathsep + os.environ.get("PATH", "")  # PATH_TOOLS: repo copy of qvm first


def report(command, *data):
    return bytes((0x1B, command)) + bytes(data).replace(b"\x1b", b"\x1b\x1b")


def key_reports():
    yield report(0x27, 27)  # Changes route 1 to 27. The payload must be escaped.
    yield report(0x27, 0)
    for cell in range(2, 41):
        if cell != 27:
            yield report(0x27, cell)
            yield report(0x27, 0)
    for bit in range(8):
        if bit != 1:
            yield report(0x24, 1 << bit)
            yield report(0x24, 0)
    for bit in range(16):
        mask = 1 << bit
        yield report(0x33, mask >> 8, mask & 255)
        yield report(0x33, 0, 0)


def run(machine, port):
    phases = [
        ("SELECT", report(0x24, 0x02)),
        ("NOTIFY", report(0x24, 0x00)),
        ("READ", report(0x27, 1)),
        ("KEYS", b"".join(key_reports())),
        ("TRANSFER", report(0x24, 0x80)),
    ]
    with socket.create_connection(("127.0.0.1", int(port)), timeout=5) as link:
        with subprocess.Popen(
            ["qvm", "ssh", machine, "/tmp/brl-t4"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as client:
            try:
                for phase, payload in phases:
                    line = client.stdout.readline().rstrip("\n")
                    if line != phase:
                        print(line, flush=True)
                        raise ValueError(f"Expected client stage {phase}")
                    print(f"Inject {phase}", flush=True)
                    link.sendall(payload)
                output, _ = client.communicate(timeout=10)
                print(output, end="", flush=True)
                return client.returncode
            finally:
                if client.poll() is None:
                    client.terminate()
                    try:
                        client.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        client.kill()


if __name__ == "__main__":
    try:
        sys.exit(run(*sys.argv[1:]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"T4: {error}")
