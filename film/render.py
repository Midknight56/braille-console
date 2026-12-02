# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Place the live browser capture beside the guest terminal."""

from base64 import b64decode
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

from check import BANNED, STILLS, caption_blocks, extract_frame


SIZE = (1920, 1080)
VIEWPORT = (880, 689)
BACKGROUND = "#0a1115"
PANEL = "#131719"
EDGE = "#354649"
TEXT = "#f5f2e9"
MUTED = "#b8c5c9"
MINT = "#a6ddbd"
AMBER = "#ffc36a"
FONTS = Path("/usr/share/fonts/truetype/dejavu")


def font(name, size):
    return ImageFont.truetype(str(FONTS / f"DejaVu{name}.ttf"), size)


class Film:
    def __init__(self, work, output):
        self.work = work
        self.output = output
        self.scenes = {}

    def frame(self, stem, seconds, title, label, lines, page=None, cursor=None, size=25):
        if BANNED.search(" ".join([title, label, *lines])):
            raise ValueError(f"{stem}: blocked text in the terminal")
        canvas = Image.new("RGB", SIZE, BACKGROUND)
        draw = ImageDraw.Draw(canvas)
        draw.text((70, 56), "QNX BRAILLE", fill=MINT, font=font("Sans-Bold", 23))
        draw.text((68, 91), title, fill=TEXT, font=font("Sans-Bold", 49))
        right_edge = 943 if page else 1850
        draw.rounded_rectangle((70, 188, right_edge, 895), radius=15, fill=PANEL,
                               outline=EDGE, width=2)
        draw.text((103, 216), label, fill=MINT, font=font("Sans-Bold", 24))
        draw.line((103, 265, right_edge - 33, 265), fill=EDGE, width=2)
        mono = font("SansMono", size)
        bold_mono = font("SansMono-Bold", size)
        step = size + 13
        for row, line in enumerate(lines):
            x, y = 103, 299 + row * step
            if mono.getlength(line) > right_edge - 137 or y + step > 870:
                raise ValueError(f"{stem}: terminal line or row exceeds the picture")
            if line.endswith("PASS"):
                head = line[:-4]
                draw.text((x, y), head, fill=TEXT, font=mono)
                draw.text((x + mono.getlength(head), y), "PASS", fill=MINT, font=bold_mono)
            else:
                draw.text((x, y), line, fill=TEXT, font=mono)
            if cursor is not None and cursor[0] == row:
                column = cursor[1]
                left = x + mono.getlength(" " * column)
                width = mono.getlength("M")
                draw.rectangle((left, y + 2, left + width, y + size + 6), fill=AMBER)
                draw.text((left, y), line[column:column + 1], fill=PANEL, font=mono)
        if page:
            shot = page.request("Page.captureScreenshot", {"format": "png"}, page.session)
            with Image.open(BytesIO(b64decode(shot["data"]))) as image:
                if image.size != VIEWPORT:
                    raise ValueError(f"{stem}: browser capture has the wrong size")
                canvas.paste(image, (967, 198))
            draw.rounded_rectangle((966, 188, 1850, 895), radius=15, outline=EDGE, width=2)
        scenes = self.scenes.setdefault(stem, [])
        frame = self.work / f"{stem}-{len(scenes):02d}.png"
        canvas.save(frame)
        scenes.append((frame, seconds))

    def render(self):
        durations = []
        for stem, scenes in self.scenes.items():
            entries = [f"file {frame.name}\nduration {seconds}\n" for frame, seconds in scenes]
            entries.append(f"file {scenes[-1][0].name}\n")
            manifest = self.work / f"{stem}.concat"
            manifest.write_text("".join(entries), encoding="utf-8")
            clip = self.output / f"{stem}.mp4"
            duration = sum(seconds for _, seconds in scenes)
            durations.append(Decimal(duration))
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "1",
                 "-i", str(manifest), "-t", str(duration), "-vf", "fps=30",
                 "-an", "-c:v", "libx264", "-threads", "3", "-preset", "fast",
                 "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(clip)],
                check=True, timeout=120,
            )
            if stem in STILLS:
                extract_frame(clip, STILLS[stem], self.output / f"{stem}.png")
        captions = "\n\n".join(caption_blocks(durations)) + "\n"
        (self.output / "captions.srt").write_text(captions, encoding="utf-8")
