# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Serve the local braille display and connect it to QEMU's serial socket."""
import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import signal
import socket
import threading

HOST = "127.0.0.1"
ESC = 0x1B
ESC_BYTE = bytes([ESC])
CELL_COUNT = 40
DISPLAY = 0x01
DISPLAY_KEYS = 0x24
ROUTING_KEY = 0x27

# A Baum display row carries no length: the display knows its own cell count.
# Rig B plays a 40 or an 80 cell Vario, chosen with --cells.
REQUESTS = {DISPLAY: CELL_COUNT, 0x05: 0, 0x08: 0, 0x12: 2, 0x15: 1, 0x84: 0, 0x8A: 0}
REPLIES = {0x05: b"\x01", 0x84: b"Baum Vario40".ljust(16, b"\0"), 0x8A: b"00000000"}


def use_cells(count):
    """Play a display of this many cells: rows of that length and a matching identity."""
    global CELL_COUNT
    CELL_COUNT = count
    REQUESTS[DISPLAY] = count
    REPLIES[0x84] = f"Baum Vario{count}".encode().ljust(16, b"\0")
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/display.css": ("display.css", "text/css; charset=utf-8"),
    "/display.js": ("display.js", "text/javascript; charset=utf-8"),
}


def packet(code, payload):
    return bytes([ESC, code]) + payload.replace(ESC_BYTE, ESC_BYTE * 2)


class Decoder:
    def __init__(self):
        self.escape = False
        self.code = None
        self.data = bytearray()

    def feed(self, chunk):
        for byte in chunk:
            if self.escape:
                self.escape = False
                if byte != ESC:
                    self.code = None
                    self.data.clear()
                    length = REQUESTS.get(byte)
                    if length == 0:
                        yield byte, b""
                    elif length is not None:
                        self.code = byte
                    continue
            elif byte == ESC:
                self.escape = True
                continue
            if self.code is not None:
                self.data.append(byte)
                if len(self.data) == REQUESTS[self.code]:
                    yield self.code, bytes(self.data)
                    self.code = None
                    self.data.clear()


class SerialLink:
    def __init__(self, port):
        self.port = port
        self.peer = None
        self.cells = bytes(CELL_COUNT)
        self.lock = threading.Lock()
        self.stop = threading.Event()

    def snapshot(self):
        with self.lock:
            return {"connected": self.peer is not None, "cells": list(self.cells)}

    def press(self, code, value):
        with self.lock:
            if code == ROUTING_KEY and not 1 <= value <= len(self.cells):
                raise ValueError("Routing key outside the current row")
            if self.peer is None:
                return False
            data = packet(code, bytes([value])) + packet(code, b"\0")
            try:
                self.peer.sendall(data)
                return True
            except OSError:
                self.peer.close()
                self.peer = None
                self.cells = bytes(CELL_COUNT)
                return False

    def read(self, peer):
        decoder = Decoder()
        while not self.stop.is_set():
            try:
                data = peer.recv(4096)
            except TimeoutError:
                continue
            if not data:
                return
            for code, payload in decoder.feed(data):
                with self.lock:
                    if self.peer is not peer:
                        return
                    if code == DISPLAY:
                        self.cells = payload
                    elif code in REPLIES:
                        peer.sendall(packet(code, REPLIES[code]))

    def run(self):
        while not self.stop.is_set():
            try:
                with socket.create_connection((HOST, self.port), timeout=0.5) as peer:
                    with self.lock:
                        self.peer = peer
                    try:
                        self.read(peer)
                    finally:
                        with self.lock:
                            self.peer = None
                            self.cells = bytes(CELL_COUNT)
            except OSError:
                pass
            self.stop.wait(0.3)


class PageHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(2)
        super().setup()

    def log_message(self, *_args):
        pass

    def reply(self, status, contents=b"", kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(contents)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(contents)

    def do_GET(self):
        if self.headers.get("Host") != self.server.authority:
            self.reply(HTTPStatus.FORBIDDEN)
        elif self.path == "/state":
            state = self.server.link.snapshot()
            self.reply(HTTPStatus.OK, json.dumps(state).encode())
        elif self.path in ASSETS:
            name, kind = ASSETS[self.path]
            self.reply(HTTPStatus.OK, self.server.assets[name], kind)
        else:
            self.reply(HTTPStatus.NOT_FOUND)

    def do_POST(self):
        if (self.headers.get("Host") != self.server.authority or
                self.headers.get("Origin") != f"http://{self.server.authority}"):
            self.reply(HTTPStatus.FORBIDDEN)
            return
        if self.path != "/key":
            self.reply(HTTPStatus.NOT_FOUND)
            return
        try:
            count = int(self.headers.get("Content-Length", "0"))
            if not 0 < count <= 128 or self.headers.get_content_type() != "application/json":
                raise ValueError
            body = json.loads(self.rfile.read(count))
            kind, value = body["kind"], body["value"]
            if type(value) is not int:
                raise ValueError
            if kind == "display" and 0 <= value < 6:
                code, value = DISPLAY_KEYS, 1 << value
            elif kind == "route":
                code = ROUTING_KEY
            else:
                raise ValueError
            sent = self.server.link.press(code, value)
        except (TypeError, ValueError, KeyError):
            self.reply(HTTPStatus.BAD_REQUEST)
            return
        self.reply(HTTPStatus.NO_CONTENT if sent else HTTPStatus.SERVICE_UNAVAILABLE)


def stop(_signum, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial-port", type=int, default=5556)
    parser.add_argument("--http-port", type=int, default=8765)
    parser.add_argument("--cells", type=int, choices=(40, 80), default=40,
                        help="Cell count of the display Rig B plays")
    args = parser.parse_args()
    use_cells(args.cells)
    if not 1 <= args.serial_port <= 65535 or not 0 <= args.http_port <= 65535:
        parser.error("Invalid local port")
    root = Path(__file__).resolve().parent
    assets = {name: (root / name).read_bytes() for name, _ in ASSETS.values()}
    link = SerialLink(args.serial_port)
    signal.signal(signal.SIGTERM, stop)
    with ThreadingHTTPServer((HOST, args.http_port), PageHandler) as server:
        server.link = link
        server.assets = assets
        server.authority = f"{HOST}:{server.server_port}"
        reader = threading.Thread(target=link.run)
        reader.start()
        try:
            print(f"OPEN http://{server.authority}/", flush=True)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            link.stop.set()
            reader.join()


if __name__ == "__main__":
    main()
