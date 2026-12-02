# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Read the BRLTTY virtual display and forward key commands from stdin."""
import argparse
import os
from pathlib import Path
import selectors
import signal
import socket
import subprocess
import sys
import tempfile
import time


def connect(port, server):
    deadline = time.monotonic() + 8
    while server.poll() is None and time.monotonic() < deadline:
        try:
            return socket.create_connection(("127.0.0.1", port), timeout=1)
        except ConnectionRefusedError:
            time.sleep(0.1)
    raise RuntimeError(f"BRLTTY did not open local port {port}")


def read_display(display):
    display.settimeout(None)
    with selectors.SelectSelector() as events:
        events.register(display, selectors.EVENT_READ)
        events.register(sys.stdin, selectors.EVENT_READ)
        print("READY", flush=True)

        pending = bytearray()
        while True:
            for key, _ in events.select():
                if key.fileobj is display:
                    data = display.recv(4096)
                    if not data:
                        return
                    pending.extend(data)
                    while b"\n" in pending:
                        end = pending.index(b"\n")
                        print(pending[:end].rstrip(b"\r").decode("latin1"), flush=True)
                        del pending[:end + 1]
                else:
                    data = os.read(sys.stdin.fileno(), 4096)
                    if data:
                        display.sendall(data)
                    else:
                        events.unregister(sys.stdin)


def run(display_port, api_display):
    with tempfile.TemporaryDirectory(prefix="braille-display-") as work:
        log = Path(work) / "brltty.log"
        with log.open("wb") as output:
            server = subprocess.Popen([
                "brltty", "-n", "-q", "-e", "-f", "/dev/null", "-P", f"{work}/pid",
                "-W", work, "-b", "vr", "-d", f"server:127.0.0.1:{display_port}",
                "-x", "no", "-s", "no", "-o", "alert-tunes=no",
                "-A", f"auth=none,host=127.0.0.1:{api_display}",
            ], stdout=output, stderr=subprocess.STDOUT)
        try:
            with connect(display_port, server) as display:
                display.sendall(b"cells 40\n")
                with connect(4101 + api_display, server) as api:
                    if not api.recv(1):
                        raise RuntimeError("BrlAPI did not send a greeting")
                read_display(display)
                raise RuntimeError("BRLTTY closed the display socket")
        except (OSError, RuntimeError):
            print(log.read_text(errors="replace"), end="", file=sys.stderr)
            raise
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def stop(_signum, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--display-port", type=int, default=31754)
    parser.add_argument("--api-display", type=int, default=32)
    args = parser.parse_args()
    if not 1 <= args.display_port <= 65535 or not 0 <= args.api_display <= 61434:
        parser.error("Invalid local display number or port")
    signal.signal(signal.SIGTERM, stop)
    try:
        run(args.display_port, args.api_display)
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError) as error:
        sys.exit(f"Rig A: {error}")


if __name__ == "__main__":
    main()
