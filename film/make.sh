#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -eo pipefail
cd -- "$(dirname -- "$0")/.."
mode=${1:-capture}
prefix=${2:-l3-sol-a}
if [[ $mode != capture && $mode != check ]] || [[ ! $prefix =~ ^[a-z0-9][a-z0-9-]{0,26}$ ]]; then
    echo "Usage: bash film/make.sh [capture|check] [guest prefix]" >&2
    exit 2
fi
work=$(mktemp -d -t braille-film-run.XXXXXX)
trap 'rm -rf -- "$work"' EXIT
trap 'exit 130' TERM INT
export PYTHONDONTWRITEBYTECODE=1
if [[ $mode == capture ]]; then source ~/qnx800/qnxsdp-env.sh; fi

if [[ -n ${BRAILLE_FILM_TOOLS:-} ]]; then
    tools=$BRAILLE_FILM_TOOLS
elif ! command -v ffmpeg >/dev/null || ! command -v ffprobe >/dev/null ||
    ! command -v tesseract >/dev/null || ! python3 -c 'import PIL, pyte' 2>/dev/null; then
    tools=$work/packages/usr
    mkdir -p "$work/download" "$work/packages"
    (
        cd "$work/download"
        packages=(ffmpeg tesseract-ocr tesseract-ocr-eng python3-pil python3-pyte)
        apt-get -s --no-install-recommends install "${packages[@]}" |
            sed -n 's/^Inst \([^ ]*\).*/\1/p' > packages.txt
        if [[ -s packages.txt ]]; then xargs -r apt-get download < packages.txt; fi
        for package in ./*.deb; do
            if [[ -f $package ]]; then dpkg-deb -x "$package" "$work/packages"; fi
        done
    )
fi
if [[ -n ${tools:-} ]]; then
    libs=$tools/lib/x86_64-linux-gnu
    export PATH="$tools/bin:$PATH"
    export LD_LIBRARY_PATH="$libs:$libs/blas:$libs/lapack${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    export PYTHONPATH="$tools/lib/python3/dist-packages${PYTHONPATH:+:$PYTHONPATH}"
    if [[ -d $tools/share/tesseract-ocr/5/tessdata ]]; then
        export TESSDATA_PREFIX="$tools/share/tesseract-ocr/5/tessdata"
    fi
fi

if [[ $mode == check ]]; then
    python3 -B film/check.py
    exit
fi

export BRAILLE_BROWSER="${BRAILLE_BROWSER:-$HOME/.cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell}"
mkdir "$work/source"
tar --exclude=__pycache__ -cf - include src scripts tests tools host | tar -xf - -C "$work/source"
(cd "$work/source" && bash scripts/build.sh) > "$work/build.txt" 2>&1 || {
    cat "$work/build.txt" >&2
    exit 1
}
echo "Running the fresh guest gate."
bash film/gate.sh "$work/source" "$prefix-3"
mkdir -p evidence/film
python3 -Bu film/capture.py "$work/source" --prefix "$prefix" 2>&1 | tee evidence/film/check-after.txt
