# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check the clip bundle, caption boundaries, stills and visible words."""

import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from fractions import Fraction


OUTPUT = Path(__file__).resolve().parents[1] / "evidence/film"
JOINED = "braille-console.mp4"
CLIPS = ("01-console", "02-route", "03-reader", "04-app", "05-reconnect", "06-gate", "07-boot",
         "08-alarm")
CAPTIONS = (
    "A QNX console, read by touch.",
    "List files. Pan along a long line. Jump to a cell.",
    "An independent reader shows the same text.",
    "Any app can write braille with one call.",
    "The link drops. The display comes back.",
    "The owner writes. The other app is refused by the security policy.",
    "Turn it on. The console row appears on the display.",
    "A system alarm takes the display. A key gives it back.",
)
STILLS = {"01-console": 5, "02-route": 18, "03-reader": 6, "04-app": 6, "05-reconnect": 9, "06-gate": 8,
          "07-boot": 12, "08-alarm": 5}
PROMPT = "qnxuser@qnx> "
POLICY_LOADED = "Display policy loaded."
OWNER_ROW = "service ready"
OWNER_WRITE = f"Owner wrote: {OWNER_ROW}"
REFUSAL = "Other app write: EPERM"
BOOT_START = "Power on requested. Watching the local console."
BOOT_PROMPT = "console ready> "
ALARM_WAIT = "Watching the system log."
ALARM_LOGGED = "Critical log entry written."
ALARM_MESSAGE = "check water pressure"
ALARM_SHELL = "console ready"
ALARM_KEY = "Routing key 3 sent."
BANNED = re.compile(
    r"qnx\s+braille|baum|vario|brltty|qemu|simulated|test\s+rig|fake|virtual|sample|dummy|mock", re.I
)
CONTROL = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]")


def cast_data(path):
    with path.open(encoding="utf-8") as cast:
        header = json.loads(cast.readline())
        if header.get("version") != 2 or any(
            type(header.get(key)) is not int or header[key] <= 0 for key in ("width", "height")
        ):
            raise ValueError("invalid asciicast header")
        events = []
        previous = -1
        for line in cast:
            second, kind, data = json.loads(line)
            if (not isinstance(second, (int, float)) or not math.isfinite(second) or
                    second < max(0, previous) or kind != "o" or not isinstance(data, str)):
                raise ValueError("invalid asciicast event")
            previous = second
            events.append((second, data))
        return header, events


def raw_path(output, name):
    raw = (output / "raw").resolve()
    path = (output / name).resolve()
    if not path.is_relative_to(raw) or path == raw:
        raise ValueError("live source must be inside raw")
    return path


def terminal_second(events, start, marker):
    text = ""
    for second, data in events:
        text += data
        if marker in CONTROL.sub("", text):
            return second - start
    return None


def check_policy_scene(events, frames, start, duration):
    loaded, owner, refused = (terminal_second(events, start, marker + "\r\n")
                              for marker in (POLICY_LOADED, OWNER_WRITE, REFUSAL))
    if any(second is None for second in (loaded, owner, refused)) or not 0 <= loaded < owner < refused:
        raise ValueError("expected a policy load, owner write and refusal in order")
    if min(duration, frames[-1][0]) - refused < 3:
        raise ValueError("refusal must stay on screen for three seconds")
    before = [name for second, name in frames if second <= refused]
    if len(before) < 2 or before[0] == before[-1]:
        raise ValueError("browser did not show the owner row before the refusal")
    if any(name != before[-1] for second, name in frames if second > refused):
        raise ValueError("browser changed after the refusal")
    print(f"PASS Refusal at {math.ceil(refused * 30) / 30:.2f} s in clip 06. "
          "Visible for at least 3 s with the same browser row.")


def check_boot_scene(events, frames, start, duration):
    power = terminal_second(events, start, BOOT_START)
    prompt = terminal_second(events, start, BOOT_PROMPT)
    if power is None or prompt is None or not 0 <= power < prompt:
        raise ValueError("expected power on followed by the local console prompt")
    previous = [name for second, name in frames if second <= power]
    last = frames[-1][1]
    if not previous or last == previous[-1]:
        raise ValueError("display did not change after power on")
    settled = max(second for second, name in frames if name != last)
    if min(duration, frames[-1][0]) - max(settled, prompt) < 3:
        raise ValueError("boot prompt must stay on screen for three seconds")


def check_alarm_scene(events, frames, start, duration):
    waiting = terminal_second(events, start, ALARM_WAIT + "\r\n")
    logged = terminal_second(events, start, ALARM_LOGGED + "\r\n")
    if waiting is None or logged is None or not waiting < logged or not 1 < logged < 5:
        raise ValueError("expected a critical log entry after the shell opens")
    opening, alarm, restored = (next(name for time, name in reversed(frames) if time <= second)
                                for second in (0, 5, 10))
    if duration != 12 or len({opening, alarm, restored}) != 3:
        raise ValueError("expected browser frames for the shell, alarm and shell restoration")


def check_sources(output):
    duration_ends = {}
    for stem in CLIPS:
        sidecar = output / f"{stem}.source.json"
        if not sidecar.is_file():
            raise ValueError(f"{stem}: missing live source sidecar")
        try:
            source = json.loads(sidecar.read_text(encoding="utf-8"))
            if "asciicast" not in source or "browser_frames" not in source:
                raise ValueError("missing live source paths")
            cast = raw_path(output, source["asciicast"])
            if not cast.is_file():
                raise ValueError("missing asciicast")
            _, events = cast_data(cast)
            if not events:
                raise ValueError("asciicast has no terminal output")
            text = "".join(data for _, data in events)
            if BANNED.search(text) or BANNED.search(CONTROL.sub("", text)):
                raise ValueError("blocked word in asciicast")
            folder = raw_path(output, source["browser_frames"])
            timeline = folder / "frames.json"
            if not timeline.is_file():
                raise ValueError("missing browser frames")
            frames = json.loads(timeline.read_text(encoding="utf-8"))
            start = source["start"]
            if not isinstance(start, (float, int)) or not math.isfinite(start):
                raise ValueError("invalid asciicast start time")
            if len(frames) < 2 or frames[0][0] != 0:
                raise ValueError("missing timed browser frames")
            previous = -1
            for second, filename in frames:
                if (not isinstance(second, (float, int)) or not math.isfinite(second) or
                        second <= previous or not re.fullmatch(r"\d+\.png", filename) or
                        not (folder / filename).is_file()):
                    raise ValueError("invalid timed browser frame")
                previous = second
            if not any(start <= second <= start + previous for second, _ in events):
                raise ValueError("no terminal output during browser capture")
            if stem == CLIPS[0]:
                opening = terminal_second(events, start, PROMPT)
                if opening is None or opening >= 1:
                    raise ValueError("live console prompt must appear in the first second")
            if stem == "06-gate":
                check_policy_scene(events, frames, start, source["duration"])
            if stem == "07-boot":
                check_boot_scene(events, frames, start, source["duration"])
            if stem == "08-alarm":
                check_alarm_scene(events, frames, start, source["duration"])
            duration_ends[stem] = previous
        except (KeyError, TypeError, AttributeError, OSError, ValueError) as error:
            raise ValueError(f"{stem}: {error}") from error
        print(f"PASS {stem}. Timed terminal and browser sources.")
    return duration_ends


def media(tool, *args):
    return subprocess.check_output([tool, *map(str, args)], text=False)


def probe(path):
    if not path.is_file():
        raise ValueError(f"missing {path.name}")
    return json.loads(media("ffprobe", "-v", "error", "-show_format", "-show_streams",
                            "-of", "json", path))


def join(output):
    output = output.resolve()
    with tempfile.TemporaryDirectory(prefix="braille-film-join-", dir=output) as temporary:
        work = Path(temporary)
        manifest = work / "clips.txt"
        for stem in CLIPS:
            if not (output / f"{stem}.mp4").is_file():
                raise ValueError(f"missing {stem}.mp4")
        manifest.write_text("".join(f"file ../{stem}.mp4\n" for stem in CLIPS), encoding="utf-8")
        film = work / JOINED
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "concat", "-safe", "0",
                        "-i", str(manifest), "-map", "0:v:0", "-c", "copy",
                        "-movflags", "+faststart", str(film)], check=True, timeout=60)
        film.replace(output / JOINED)


def srt_time(ms):
    seconds, fraction = divmod(ms, 1000)
    minutes, second = divmod(seconds, 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours:02d}:{minute:02d}:{second:02d},{fraction:03d}"


def caption_blocks(durations):
    start = 0
    for index, (duration, caption) in enumerate(zip(durations, CAPTIONS), 1):
        end = start + int(duration * 1000)
        yield f"{index}\n{srt_time(start)} --> {srt_time(end)}\n{caption}"
        start = end


def check_captions(output, durations):
    try:
        actual = (output / "captions.srt").read_text(encoding="utf-8").strip().split("\n\n")
    except FileNotFoundError as error:
        raise ValueError("missing captions.srt") from error
    if actual != list(caption_blocks(durations)):
        raise ValueError("caption blocks differ from the exact text or clip boundaries")
    print(f"PASS {len(CLIPS)} exact caption blocks match the clip boundaries.")


def extract_frame(clip, second, destination):
    media("ffmpeg", "-v", "error", "-y", "-ss", second, "-threads", "2",
          "-i", clip, "-frames:v", "1", "-threads", "1", destination)


def frame_hash(path):
    return media("ffmpeg", "-v", "error", "-threads", "1", "-i", path,
                 "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "md5", "-")


def check_stills(output, clips, work):
    for stem, second in STILLS.items():
        file = output / f"{stem}.png"
        data = probe(file)
        streams = data["streams"]
        if len(streams) != 1:
            raise ValueError(f"{file.name}: expected one image")
        stream = streams[0]
        if (stream["codec_name"], stream["width"], stream["height"]) != ("png", 1920, 1080):
            raise ValueError(f"{file.name}: expected a 1920 by 1080 PNG")
        reference = work / "reference.png"
        extract_frame(clips[stem], second, reference)
        if frame_hash(file) != frame_hash(reference):
            raise ValueError(f"{file.name}: pixels differ from the clip at {second} s")
        print(f"PASS {file.name} at {second} s. 1920 x 1080. {file.stat().st_size} bytes.")


def check_words(output, clips, durations, work):
    if not shutil.which("tesseract"):
        report = "FAIL Tesseract was unavailable. The word check did not run.\n"
        (output / "word-check.txt").write_text(report, encoding="utf-8")
        raise ValueError(report.strip())
    lines = []
    matches = []
    for (stem, clip), duration in zip(clips.items(), durations):
        frames = work / stem
        frames.mkdir()
        media("ffmpeg", "-v", "error", "-threads", "2", "-i", clip,
              "-vf", r"select=not(mod(n\,60))", "-fps_mode", "vfr", "-threads", "1",
              frames / "%03d.png")
        images = sorted(frames.glob("*.png"))
        if len(images) != len(range(0, int(duration), 2)):
            raise ValueError(f"{clip.name}: missing frames for the word check")
        for second, image in zip(range(0, int(duration), 2), images):
            result = subprocess.run(
                ["tesseract", str(image), "stdout", "-l", "eng", "--psm", "11"],
                check=True, capture_output=True, text=True, timeout=30,
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            )
            visible = " ".join(result.stdout.split())
            if BANNED.search(visible):
                matches.append(f"{clip.name} at {second} s")
            if stem == "08-alarm":
                expected = {0: f"Reads: {ALARM_SHELL}", 4: f"Reads: ALARM: {ALARM_MESSAGE}",
                            10: f"Reads: {ALARM_SHELL}"}.get(second)
                if ((expected and expected not in visible) or
                        (second == 10 and ALARM_KEY not in visible)):
                    raise ValueError(f"{clip.name} at {second} s: expected live display text or key status")
            lines.append(f"{clip.name} at {second:02d} s | {visible}")
    result = f"PASS {len(lines)} frames at 2 s intervals. No blocked words found."
    if matches:
        result = "FAIL Blocked words at " + ", ".join(matches)
    (output / "word-check.txt").write_text("\n".join([result, "", *lines]) + "\n",
                                           encoding="utf-8")
    if matches:
        raise ValueError(result)
    print(result)
    print("PASS Clip 08 shows the shell, alarm, routing key and restored shell.")


def check_joined(output, durations):
    film = output / JOINED
    data = probe(film)
    if len(data["streams"]) != 1 or data["streams"][0]["codec_type"] != "video":
        raise ValueError(f"{JOINED}: expected video only")
    stream = data["streams"][0]
    total = sum(durations)
    duration = Decimal(data["format"]["duration"])
    if abs(duration - total) > Decimal("0.5"):
        raise ValueError(f"{JOINED}: length differs from the last caption end")

    frame_count = int(total * 30)
    packets = json.loads(media("ffprobe", "-v", "error", "-show_packets",
                               "-show_entries", "packet=pts", "-of", "json", film))
    ticks = sorted(packet["pts"] for packet in packets["packets"])
    time_base = Fraction(stream["time_base"])
    if len(ticks) != frame_count or any(
        tick * time_base * 30 != index for index, tick in enumerate(ticks)
    ):
        raise ValueError(f"{JOINED}: expected one frame every thirtieth of a second")

    with tempfile.TemporaryDirectory(prefix="braille-film-boundary-") as temporary:
        reference = Path(temporary) / "clip.png"
        actual = Path(temporary) / "joined.png"
        start = 0
        for stem, clip_duration in zip(CLIPS, durations):
            extract_frame(output / f"{stem}.mp4", 0, reference)
            extract_frame(film, start, actual)
            if frame_hash(reference) != frame_hash(actual):
                raise ValueError(f"{JOINED}: opening frame differs for {stem}")
            start += clip_duration
    print(f"PASS {JOINED}. {duration:.2f} s. Silent. Clip openings and caption times match.")


def check(output):
    sources = check_sources(output)
    clips = {stem: output / f"{stem}.mp4" for stem in CLIPS}
    durations = []
    for stem, file in clips.items():
        data = probe(file)
        if len(data["streams"]) != 1:
            raise ValueError(f"{file.name}: expected video only")
        stream = data["streams"][0]
        fields = ("codec_type", "codec_name", "width", "height", "r_frame_rate", "avg_frame_rate")
        if tuple(stream[field] for field in fields) != ("video", "h264", 1920, 1080, "30/1", "30/1"):
            raise ValueError(f"{file.name}: expected 1920 by 1080 H.264 at 30 frames per second")
        duration = Decimal(stream["duration"])
        if duration <= 0 or duration != int(duration):
            raise ValueError(f"{file.name}: expected a positive whole number of seconds")
        if int(stream["nb_frames"]) != int(duration) * 30:
            raise ValueError(f"{file.name}: frame count does not match duration")
        if stem in sources and abs(float(duration) - sources[stem]) > 0.35:
            raise ValueError(f"{file.name}: browser source does not cover the clip")
        durations.append(duration)
        print(f"PASS {file.name}. {duration:.2f} s. 1920 x 1080. {file.stat().st_size} bytes.")
    if durations[0] != 10 or sum(durations) >= 180:
        raise ValueError("clip 1 must be 10 seconds and the bundle must be under 180 seconds")
    check_captions(output, durations)
    check_joined(output, durations)
    with tempfile.TemporaryDirectory(prefix="braille-film-check-") as temp:
        work = Path(temp)
        check_stills(output, clips, work)
        clips_to_scan = {**clips, "braille-console": output / JOINED}
        check_words(output, clips_to_scan, [*durations, sum(durations)], work)
    print(f"PASS {len(clips)} silent clips and {len(STILLS)} stills. Total {sum(durations):.2f} s.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--join", action="store_true")
    args = parser.parse_args()
    try:
        if args.join:
            join(args.output)
        else:
            check(args.output)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL film: {error}")
