# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Record one terminal and time the browser frames on the same clock."""

from base64 import b64decode
import codecs
from contextlib import contextmanager
import json
import os
import re
import shlex
import subprocess
import sys
from threading import Event, Lock, Thread
from time import monotonic, sleep

import pyte

from check import cast_data


class Terminal:
    def __init__(self, cast):
        self.cast = cast
        self.screen = pyte.Screen(80, 24)
        self.stream = pyte.Stream(self.screen)
        self.lock = Lock()
        self.first_output = None

    @contextmanager
    def open(self, argv):
        recorder = ["asciinema", "rec", "-q", "--cols", "80", "--rows", "24",
                    "-c", shlex.join(argv), str(self.cast)]
        with subprocess.Popen(
            ["script", "-q", "-e", "-E", "never", "-c", shlex.join(recorder), "/dev/null"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env={**os.environ, "TERM": "xterm", "SHELL": "/bin/sh"},
        ) as self.process:
            reader = Thread(target=self.read)
            reader.start()
            try:
                yield self
            finally:
                if self.process.poll() is None:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait()
                reader.join(timeout=5)
                if reader.is_alive():
                    raise RuntimeError("Terminal reader did not close")

    def read(self):
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        while data := os.read(self.process.stdout.fileno(), 8192):
            now = monotonic()
            with self.lock:
                if self.first_output is None:
                    self.first_output = now
                self.stream.feed(decoder.decode(data))

    def send(self, text):
        self.process.stdin.write(text.encode())
        self.process.stdin.flush()

    def wait(self):
        if self.process.wait(timeout=10):
            raise RuntimeError("Recorded terminal returned a nonzero exit code")

    def lines(self):
        with self.lock:
            return self.screen.display

    def cursor(self):
        with self.lock:
            return self.screen.cursor.y, self.screen.cursor.x

    def origin(self):
        _, events = cast_data(self.cast)
        if self.first_output is None or not events:
            raise RuntimeError("No terminal output was recorded")
        return self.first_output - events[0][0]


class BrowserFrames:
    INTERVAL = 0.12

    def __init__(self, page, folder):
        self.page = page
        self.folder = folder
        self.frames = []
        self.previous = None
        self.stopped = Event()
        self.error = None

    @contextmanager
    def open(self):
        self.folder.mkdir()
        self.capture(first=True)
        worker = Thread(target=self.run)
        worker.start()
        try:
            yield self
        finally:
            self.stopped.set()
            worker.join()
        if self.error is not None:
            raise self.error
        (self.folder / "frames.json").write_text(json.dumps(self.frames) + "\n",
                                                encoding="utf-8")

    def run(self):
        try:
            while not self.stopped.wait(self.INTERVAL):
                self.capture()
        except Exception as error:
            self.error = error

    def capture(self, first=False):
        with self.page.lock:
            before = monotonic()
            reply = self.page.request("Page.captureScreenshot", {"format": "png"}, self.page.session)
            now = (before + monotonic()) / 2
        if first:
            self.start = now
        data = b64decode(reply["data"])
        if data != self.previous:
            self.filename = f"{len(self.frames):04d}.png"
            (self.folder / self.filename).write_bytes(data)
            self.previous = data
        self.frames.append([round(now - self.start, 6), self.filename])

    def at(self, second):
        sleep(max(0, self.start + second - monotonic()))


def readout(log, offset, expected):
    """Forward the matching new text row exactly as the reader reports it."""
    with open(log, encoding="utf-8") as supplied:
        supplied.seek(offset)
        deadline = monotonic() + 20
        while monotonic() < deadline:
            line = supplied.readline()
            match = re.fullmatch(r'Visual "([^\n]*)"\n', line)
            if match and match[1].rstrip() == expected:
                print(match[1], flush=True)
                return
            if not line:
                sleep(0.04)
    sys.exit(1)


if __name__ == "__main__":
    readout(sys.argv[1], int(sys.argv[2]), sys.argv[3])
