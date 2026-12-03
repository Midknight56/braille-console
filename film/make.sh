#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -eo pipefail
cd -- "$(dirname -- "$0")/.."
mode=${1:-capture}
prefix=${2:-braille-console-g3}
if [[ $mode == boot ]]; then prefix=${2:-braille-console-g2}; fi
if [[ $mode != capture && $mode != check && $mode != boot && $mode != alarm && $mode != join ]] || [[ ! $prefix =~ ^[a-z0-9][a-z0-9-]{0,26}$ ]]; then
    echo "Usage: bash film/make.sh [capture|check|boot|alarm|join] [guest prefix]" >&2
    exit 2
fi
export PYTHONDONTWRITEBYTECODE=1

if [[ $mode == join ]]; then
    python3 -B film/check.py --join
    exit
fi

for program in ffmpeg ffprobe tesseract; do command -v "$program" >/dev/null; done

if [[ $mode == check ]]; then
    python3 -B -m unittest discover -s film -p test_check.py
    python3 -B film/check.py
    exit
fi

work=$(mktemp -d -t braille-film-run.XXXXXX)
trap 'rm -rf -- "$work"' EXIT
trap 'exit 130' TERM INT
source ~/qnx800/qnxsdp-env.sh
command -v asciinema >/dev/null
command -v script >/dev/null

if ! python3 -c 'import PIL, pyte' 2>/dev/null; then
    mkdir "$work/packages"
    (
        cd "$work/packages"
        apt-get -s --no-install-recommends install python3-pil python3-pyte |
            sed -n 's/^Inst \([^ ]*\).*/\1/p' > packages.txt
        xargs -r apt-get download < packages.txt
        for package in ./*.deb; do dpkg-deb -x "$package" .; done
    )
    export PYTHONPATH="$work/packages/usr/lib/python3/dist-packages${PYTHONPATH:+:$PYTHONPATH}"
fi

export BRAILLE_BROWSER="${BRAILLE_BROWSER:-$HOME/.cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell}"
mkdir "$work/source"
tar --exclude=__pycache__ -cf - include src scripts tests tools host | tar -xf - -C "$work/source"
(cd "$work/source" && bash scripts/build.sh) > "$work/build.txt" 2>&1 || {
    cat "$work/build.txt" >&2
    exit 1
}
args=()
if [[ $mode == boot ]]; then args+=(--boot-only); fi
if [[ $mode == alarm ]]; then args+=(--alarm-only); fi
python3 -Bu film/capture.py "$work/source" --prefix "$prefix" "${args[@]}"
