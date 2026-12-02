#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -eu
cd "$(dirname "$0")/../.."

python3 - <<'PY'
from pathlib import Path
import re
import subprocess
import sys

errors = []
readme = Path("README.md").read_text()
criteria = (
    "Technological Implementation", "Design", "Potential Impact",
    "Innovation & AI Creativity",
)
heading = "## Judging criteria at a glance"
if heading not in readme or re.findall(r"^## .+$", readme, re.M)[:1] != [heading]:
    errors.append("README must open with Judging criteria at a glance")
else:
    block = readme.split(heading, 1)[1].split("\n## ", 1)[0].strip()
    paragraphs = block.split("\n\n")
    if len(paragraphs) != len(criteria):
        errors.append("README needs one paragraph per criterion")
    for paragraph, name in zip(paragraphs, criteria):
        if not paragraph.startswith((f"**{name}**", f"**{name}.**")) or not re.search(r"\]\([^)]+\)", paragraph):
            errors.append(f"README criterion needs its exact name and a proof link: {name}")

slug = "give-a-qnx-device-a-braille-display"
lab = Path("codelab", slug, slug + ".md")
if not lab.is_file():
    errors.append(f"Missing codelab: {lab}")
    paths = [Path("README.md"), Path("BUILD.md"), Path("DESIGN.md")]
else:
    paths = [Path("README.md"), Path("BUILD.md"), Path("DESIGN.md"), lab]
    title, *steps = re.split(r"\n## ", lab.read_text())
    if not re.search(r"(?m)^# Give a QNX device a braille display$", title) or not steps:
        errors.append("Codelab needs a title and steps")
    for step in steps:
        if not re.match(r"[^\n]+\n\nDuration: \d{2}:\d{2}\n", step):
            errors.append("Codelab step needs Duration: " + step.splitlines()[0])

for path in paths:
    for target in re.findall(r"\]\(([^ )]+)\)", path.read_text()):
        entry = target.split("#", 1)[0]
        if entry and "://" not in entry:
            if subprocess.run(["test", "-e", str(path.parent / entry)]).returncode:
                errors.append(f"{path}: missing link target {target}")

if errors:
    sys.exit("\n".join(f"FAIL {error}" for error in errors))
print(f"PASS README criteria and local links. Codelab has {len(steps)} timed steps.")
PY
