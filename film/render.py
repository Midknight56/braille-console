# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Render the terminal and browser recordings using their original time."""

from decimal import Decimal
from functools import cache
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont
import pyte

from check import BANNED, CAPTIONS, CLIPS, STILLS, caption_blocks, cast_data, extract_frame


SIZE = (1920, 1080)
VIEWPORT = (880, 762)
BACKGROUND = "#000000"
PANEL = "#111111"
TERMINAL = "#000000"
EDGE = "#ffd60a"
TEXT = "#ffffff"
MINT = "#ffd60a"
AMBER = "#ffd60a"
BLUE = "#4cc9f0"
FONTS = Path("/usr/share/fonts/truetype/dejavu")
TITLES = (
    "Read the console",
    "Read and edit a long line",
    "Read the same row twice",
    "Write from an app",
    "Restore the serial link",
    "Who may write the display",
    "Read the console from power on",
    "Read a system alarm",
)


@cache
def font(name, size):
    return ImageFont.truetype(str(FONTS / f"DejaVu{name}.ttf"), size)


def canvas_for(index):
    canvas = Image.new("RGB", SIZE, BACKGROUND)
    draw = ImageDraw.Draw(canvas)
    draw.text((50, 40), "BRAILLE CONSOLE", fill=MINT, font=font("Sans-Bold", 22))
    draw.text((48, 73), TITLES[index], fill=TEXT, font=font("Sans-Bold", 48))
    draw.line((50, 970, 1870, 970), fill=BLUE, width=3)
    draw.text((960, 1020), CAPTIONS[index], fill=TEXT, font=font("Sans", 33), anchor="mm")
    return canvas


def terminal_frame(base, stem, lines, cursor, screenshot):
    if BANNED.search("\n".join(lines)):
        raise ValueError(f"{stem}: blocked text in terminal frame")
    canvas = base.copy()
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((50, 145, 959, 941), radius=6, fill=TERMINAL, outline=EDGE, width=4)
    draw.rounded_rectangle((982, 145, 1870, 941), radius=6, fill=BACKGROUND, outline=EDGE, width=4)
    with Image.open(screenshot) as image:
        if image.size != VIEWPORT:
            raise ValueError(f"{stem}: browser frame has the wrong size")
        canvas.paste(image, (986, 158))

    reader = stem == "03-reader"
    mono = font("SansMono", 30 if stem in ("06-gate", "08-alarm") else 35 if reader else 18)
    step = 31
    for row, line in enumerate(lines):
        draw.text((70, 169 + row * step), line, fill=TEXT, font=mono)
    if cursor is not None and not reader:
        row, column = cursor
        y = 169 + row * step
        x = 70 + mono.getlength(" " * column)
        draw.rectangle((x, y + 3, x + mono.getlength("M"), y + 21), fill=AMBER)
        draw.text((x, y), lines[row][column:column + 1], fill=TERMINAL, font=mono)
    return canvas


def live_frames(output, stem, index, work):
    source = json.loads((output / f"{stem}.source.json").read_text(encoding="utf-8"))
    header, events = cast_data(output / source["asciicast"])
    folder = output / source["browser_frames"]
    shots = json.loads((folder / "frames.json").read_text(encoding="utf-8"))
    duration = source["duration"]
    screen = pyte.Screen(header["width"], header["height"])
    stream = pyte.Stream(screen)
    event = shot = 0
    previous = None
    scenes = []
    base = canvas_for(index)
    for number in range(duration * 30):
        second = number / 30
        while event < len(events) and events[event][0] <= second + source["start"]:
            stream.feed(events[event][1])
            event += 1
        while shot + 1 < len(shots) and shots[shot + 1][0] <= second:
            shot += 1
        lines = [line.rstrip() for line in screen.display]
        cursor = None if screen.cursor.hidden else (screen.cursor.y, screen.cursor.x)
        filename = shots[shot][1]
        state = (lines, cursor, filename)
        if state != previous:
            picture = terminal_frame(base, stem, lines, cursor, folder / filename)
            path = work / f"{stem}-{number:04d}.png"
            picture.save(path)
            scenes.append((path, number))
            previous = state
    return scenes, duration


def encode(work, stem, scenes, duration, clip):
    ends = [start for _, start in scenes[1:]] + [duration * 30]
    entries = [f"file {path.name}\noption framerate 30\nduration {(end - start) / 30:.9f}\n"
               for (path, start), end in zip(scenes, ends)]
    entries.append(f"file {scenes[-1][0].name}\noption framerate 30\n")
    manifest = work / f"{stem}.concat"
    manifest.write_text("".join(entries), encoding="utf-8")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(manifest),
         "-t", str(duration), "-vf", "fps=30:start_time=0", "-an", "-c:v", "libx264",
         "-threads", "3", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", str(clip)], stdin=subprocess.DEVNULL, check=True, timeout=120,
    )


def render_clip(output, work, stem):
    scenes, duration = live_frames(output, stem, CLIPS.index(stem), work)
    clip = output / f"{stem}.mp4"
    encode(work, stem, scenes, duration, clip)
    if stem in STILLS:
        extract_frame(clip, STILLS[stem], output / f"{stem}.png")
    return Decimal(duration)


def write_captions(output, durations):
    (output / "captions.srt").write_text("\n\n".join(caption_blocks(durations)) + "\n", encoding="utf-8")


def render(output, work):
    write_captions(output, [render_clip(output, work, stem) for stem in CLIPS])
