#!/usr/bin/env python3
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
import selectors
import socket
import subprocess
import sys
import time


def connect(port):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            return socket.create_connection(("127.0.0.1", port), timeout=1)
        except ConnectionRefusedError:
            time.sleep(0.1)
    raise RuntimeError(f"No loopback listener on port {port}")


def start_guest(machine, emulator):
    deadline = time.monotonic() + 120
    while True:
        boot = subprocess.run(
            ["qvm", "up", machine, "--braille", "--qemu", emulator],
            capture_output=True, text=True, timeout=200,
        )
        if boot.returncode == 0:
            return
        if "qvm: limit reached:" not in boot.stderr or time.monotonic() >= deadline:
            raise RuntimeError(boot.stderr.strip() or "qvm up did not complete")
        time.sleep(0.5)


def check(machine, display_port, api_port, emulator):
    with connect(display_port) as display:
        display.sendall(b"cells 40\n")
        print("TX cells 40", flush=True)
        with connect(api_port) as api:
            if not api.recv(1):
                raise RuntimeError("No BrlAPI greeting")
        start_guest(machine, emulator)
        subprocess.run(
            ["qvm", "put", machine, emulator.rsplit("/", 1)[0] + "/read_serial", "/tmp/"],
            check=True, timeout=40,
        )
        with subprocess.Popen(
            ["qvm", "sudo", machine, "/tmp/read_serial"],
            stdout=subprocess.PIPE, text=True,
        ) as guest, selectors.DefaultSelector() as ready:
            ready.register(guest.stdout, selectors.EVENT_READ)
            if not ready.select(25):
                guest.kill()
                raise RuntimeError("No serial reader output")
            line = guest.stdout.readline().strip()
            print(line, flush=True)
            if line != "READY /dev/ser2 version 1B 05 01":
                guest.kill()
                raise RuntimeError("Serial reader did not confirm the version reply")
            for command in ("FwinRt", "Route 3"):
                display.sendall(f"{command}\n".encode("ascii"))
                print(f"TX {command}", flush=True)
            rest, _ = guest.communicate(timeout=10)
            print(rest, end="", flush=True)
            if guest.returncode:
                raise RuntimeError("Serial reader exited early")

    expected = "RX 1B 24 10 1B 24 00 1B 27 04 1B 27 00"
    if rest.strip() != expected:
        print(f"FAIL C1: expected {expected}")
        return 1
    print("PASS C1: FwinRt and Route 3 reached /dev/ser2")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(check(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]))
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"Probe setup: {error}")
