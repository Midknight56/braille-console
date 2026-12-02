# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Record the virtual display for one skeleton test."""
import socket
import time

for attempt in range(100):
    try:
        display = socket.create_connection(("127.0.0.1", 35752), timeout=1)
        break
    except ConnectionRefusedError:
        time.sleep(0.1)
else:
    raise SystemExit("Virtual display did not open")

with display:
    display.settimeout(None)
    display.sendall(b"cells 40\n")
    print("READY", flush=True)
    with display.makefile("r", encoding="latin1") as lines:
        for line in lines:
            print(line.rstrip("\r\n"), flush=True)
