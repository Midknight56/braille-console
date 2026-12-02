# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check that the film gate requires real source files."""

import json
from pathlib import Path
import tempfile
import unittest

from check import check


class SourceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.output = Path(temporary.name)
        self.raw = self.output / "raw"
        self.raw.mkdir()
        self.source = self.output / "01-console.source.json"

    def write_source(self, text):
        self.source.write_text(json.dumps({
            "asciicast": "raw/console.cast",
            "browser_frames": "raw/01-console",
            "start": 0,
        }), encoding="utf-8")
        (self.raw / "console.cast").write_text(
            json.dumps({"version": 2, "width": 80, "height": 24}) + "\n" +
            json.dumps([1, "o", text]) + "\n", encoding="utf-8",
        )

    def test_missing_sidecar(self):
        with self.assertRaisesRegex(ValueError, r"01-console.*missing live source"):
            check(self.output)

    def test_missing_cast(self):
        self.write_source("QNX console")
        (self.raw / "console.cast").unlink()
        with self.assertRaisesRegex(ValueError, r"01-console.*missing asciicast"):
            check(self.output)

    def test_blocked_word_in_cast(self):
        self.write_source("A dum" + "my row")
        with self.assertRaisesRegex(ValueError, r"01-console.*blocked word in asciicast"):
            check(self.output)

    def test_missing_browser_frames(self):
        self.write_source("QNX console")
        with self.assertRaisesRegex(ValueError, r"01-console.*missing browser frames"):
            check(self.output)


if __name__ == "__main__":
    unittest.main()
