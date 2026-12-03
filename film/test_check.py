# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check that the film gate requires real source files."""

import json
from pathlib import Path
import tempfile
import unittest

import check as film_check
from check import CLIPS, check, check_sources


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

    def write_live_bundle(self, opening=0, refusal=4, changed=False):
        for stem in dict.fromkeys((*CLIPS, "08-alarm")):
            folder = self.raw / stem
            folder.mkdir()
            cast = self.raw / f"{stem}.cast"
            frames = [[0, "0000.png"], [8, "0000.png"]]
            events = [[opening, "o", "qnxuser@qnx> "]]
            if stem == "06-gate":
                events = [[1, "o", "Display policy loaded.\r\n"],
                          [2, "o", "Owner wrote: service ready\r\n"],
                          [refusal, "o", "Other app write: EPERM\r\n"]]
                frames = [[0, "0000.png"], [2.5, "0001.png"],
                          [8, "0002.png" if changed else "0001.png"]]
            if stem == "07-boot":
                events = [[1, "o", "Power on requested. Watching the local console."],
                          [2, "o", "console ready> "]]
                frames = [[0, "0000.png"], [2.5, "0001.png"], [8, "0001.png"]]
            if stem == "08-alarm":
                events = [[0.5, "o", "Watching the system log.\r\n"],
                          [3, "o", "Critical log entry written.\r\n"]]
                frames = [[0, "0000.png"], [3.5, "0001.png"],
                          [8, "0002.png"], [12, "0002.png"]]
            cast.write_text("\n".join(map(json.dumps, [
                {"version": 2, "width": 80, "height": 24}, *events,
            ])) + "\n", encoding="utf-8")
            for _, name in frames:
                (folder / name).touch()
            (folder / "frames.json").write_text(json.dumps(frames), encoding="utf-8")
            source = self.output / f"{stem}.source.json"
            source.write_text(json.dumps({
                "asciicast": f"raw/{stem}.cast",
                "browser_frames": f"raw/{stem}",
                "start": 0,
                "duration": 12 if stem == "08-alarm" else 8,
            }), encoding="utf-8")

    def test_all_clips_require_live_sources(self):
        self.write_live_bundle()
        (self.output / "06-gate.source.json").write_text('{"gate_table": "gate.md"}\n')
        with self.assertRaisesRegex(ValueError, r"06-.*missing live source"):
            check_sources(self.output)

    def test_boot_clip_requires_live_sources(self):
        self.write_live_bundle()
        (self.output / "07-boot.source.json").unlink(missing_ok=True)
        with self.assertRaisesRegex(ValueError, r"07-boot.*missing live source"):
            check_sources(self.output)

    def test_alarm_clip_requires_live_sources(self):
        self.write_live_bundle()
        (self.output / "08-alarm.source.json").unlink(missing_ok=True)
        with self.assertRaisesRegex(ValueError, r"08-alarm.*missing live source"):
            check_sources(self.output)

    def test_alarm_clip_requires_display_to_change_twice(self):
        self.write_live_bundle()
        timeline = self.raw / "08-alarm" / "frames.json"
        timeline.write_text(json.dumps([[0, "0000.png"], [3.5, "0001.png"],
                                        [12, "0001.png"]]))
        with self.assertRaisesRegex(ValueError, r"08-alarm.*alarm and shell"):
            check_sources(self.output)

    def test_alarm_caption_is_last(self):
        blocks = list(film_check.caption_blocks([10, 22, 8, 8, 13, 10, 16, 12]))
        self.assertEqual(blocks[-1], "8\n00:01:27,000 --> 00:01:39,000\n"
                         "A system alarm takes the display. A key gives it back.")

    def test_console_opens_on_the_live_prompt(self):
        self.write_live_bundle(opening=1)
        with self.assertRaisesRegex(ValueError, r"01-console.*first second"):
            check_sources(self.output)

    def test_refusal_stays_visible_for_three_seconds(self):
        self.write_live_bundle(refusal=6)
        with self.assertRaisesRegex(ValueError, r"06-.*three seconds"):
            check_sources(self.output)

    def test_browser_row_stays_visible_after_refusal(self):
        self.write_live_bundle(changed=True)
        with self.assertRaisesRegex(ValueError, r"06-.*browser changed"):
            check_sources(self.output)

    def test_joined_film_is_required(self):
        with self.assertRaisesRegex(ValueError, r"missing braille-console\.mp4"):
            film_check.check_joined(self.output, [10, 22, 8, 8, 13, 10, 16, 12])


if __name__ == "__main__":
    unittest.main()
