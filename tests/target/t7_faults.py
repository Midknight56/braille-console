# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check the braille service across bad input and loss of the Rig B peer."""
import argparse
from collections import deque
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time

from bridge import Decoder, DISPLAY, REPLIES, ROUTING_KEY, packet
from test_rigs import command, logged, machine
import os
os.environ["PATH"] = str(Path(__file__).resolve().parents[2] / "tools") + os.pathsep + os.environ.get("PATH", "")  # PATH_TOOLS: repo copy of qvm first

STATUS = "DEVICE 40x1 WITH IDENTITY"
WAITING = "WAITING FOR KEY"
DEVICE_ERROR = "READ RETURNED A DEVICE ERROR"
KEY = "KEY ROUTE 3 PRESS AND RELEASE"
INITIAL = bytes(range(40))
RECOVERED = bytes(range(0xc0, 0xc0 + 40))


class Peer:
    def __init__(self, connection):
        self.connection = connection
        self.connection.settimeout(0.1)
        self.decoder = Decoder()
        self.rows = deque(maxlen=16)
        self.respond = True

    def pump(self):
        try:
            incoming = self.connection.recv(4096)
        except TimeoutError:
            return
        if not incoming:
            raise RuntimeError("Rig B peer closed unexpectedly")
        for code, payload in self.decoder.feed(incoming):
            if code == DISPLAY:
                self.rows.append(payload)
            elif self.respond and code in REPLIES:
                self.send(packet(code, REPLIES[code]))

    def send(self, data):
        self.connection.sendall(data)


def wait_until(check, peer, failure, seconds=8):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        peer.pump()
    raise RuntimeError(failure)


def connect(port):
    return socket.create_connection(("127.0.0.1", port), timeout=3)


def check_client(initial_connection, port, name, client, log):
    def lines():
        output = log.read_text(errors="replace").splitlines()
        if client.poll() not in (None, 0):
            raise RuntimeError("; ".join(output) or f"Client exited {client.returncode}")
        return output

    with initial_connection as connection:
        peer = Peer(connection)
        wait_until(lambda: INITIAL in peer.rows and WAITING in lines(), peer,
                   "Initial row or waiting client missing")
        if STATUS not in lines():
            raise RuntimeError("Initial device status missing")
        print("Initial device status, all 40 cells and pending read checked.")

        # An incomplete entry packet, an unknown command and bytes outside a frame.
        peer.send(bytes.fromhex("7f 00 1b 33 01 1b fe 24 10"))
        deadline = time.monotonic() + 0.5
        while time.monotonic() < deadline:
            if KEY in lines() or DEVICE_ERROR in lines():
                raise RuntimeError("Invalid frames completed the read")
            peer.pump()
        print("Invalid framing produced no key.")

        peer.respond = False
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            if KEY in lines():
                raise RuntimeError("Silent peer produced a key")
            peer.pump()
        print("Responses suppressed on the connected peer.")

    if STATUS not in command("qvm", "ssh", name, "/tmp/brl-t7-client status", timeout=8).splitlines():
        raise RuntimeError("Device status missing while the peer was removed")
    if KEY in lines():
        raise RuntimeError("Disconnected peer produced a key")
    print("Peer removed during use. Device status stayed available.")

    with connect(port) as connection:
        peer = Peer(connection)
        command("qvm", "ssh", name, "touch /tmp/brl-t7-reconnected", timeout=8)
        wait_until(lambda: RECOVERED in peer.rows, peer, "Reconnected peer missed the new row")
        print("Reconnected peer received all 40 cells of the new row.")
        if KEY in lines():
            raise RuntimeError("Reader reported a key before the peer sent it")
        peer.send(packet(ROUTING_KEY, b"\x04") + packet(ROUTING_KEY, b"\x00"))
        wait_until(lambda: KEY in lines(), peer, "Client did not receive the expected key after reconnect")
        if client.wait(timeout=5):
            raise RuntimeError(f"Client exited {client.returncode}")
        if lines().count(STATUS) != 2:
            raise RuntimeError("Recovered device status missing")
        if DEVICE_ERROR in lines():
            print("Pending read returned a device error. The next read received the expected key.")
        else:
            print("Pending read received the expected key after reconnect.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("machine")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", args.machine):
        parser.error("Invalid machine name")
    driver = Path("build/x86_64/brl-baum")
    if not driver.is_file():
        raise RuntimeError("Build build/x86_64/brl-baum first")
    name = args.machine
    with tempfile.TemporaryDirectory(prefix="brl-t7-") as temporary:
        work = Path(temporary)
        binary = work / "brl-t7-client"
        command("qcc", "-Vgcc_ntox86_64", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Iinclude",
                "tests/target/t7_client.c", "-o", str(binary))
        with machine(name, "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
            port = re.search(r"^serial_link_tcp=(\d+)\b", command("qvm", "info", name), re.M)
            if not port:
                raise RuntimeError("Rig B serial port is missing")
            command("qvm", "put", name, str(driver), str(binary), "/tmp/")
            port_number = int(port[1])
            with connect(port_number) as connection:
                command("qvm", "sudo", name,
                        "/tmp/brl-baum -d /dev/ser2 </dev/null >/tmp/brl-driver.log 2>&1 &", timeout=8)
                log = work / "client"
                with logged(log, "qvm", "ssh", name, "waitfor /dev/brl0 5 && /tmp/brl-t7-client") as client:
                    check_client(connection, port_number, name, client, log)
    print("PASS T7: bad input, silence, removal and recovery.")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"FAIL T7: {error.cmd[0]} exited {error.returncode}. {error.stderr.strip()}")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"FAIL T7: {error}")
