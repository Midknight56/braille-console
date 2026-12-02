#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -euo pipefail
build=${1:?Pass the isolated build folder}
machine=${2:?Pass the gate machine name}
cd "$build"
source ~/qnx800/qnxsdp-env.sh
export PYTHONDONTWRITEBYTECODE=1

if systemctl is-active --quiet "qvm-$machine" ||
    systemctl is-active --quiet "qvm-$machine-1" ||
    systemctl is-active --quiet "qvm-$machine-2"; then
    echo "The gate machine name is busy." >&2
    exit 1
fi

cleanup() {
    for name in "$machine" "$machine-1" "$machine-2"; do
        if systemctl is-active --quiet "qvm-$name"; then qvm down "$name" >/dev/null; fi
    done
}
trap cleanup EXIT
trap 'exit 130' INT TERM

deadline=$((SECONDS + 1800))
for attempt in {0..15}; do
    result=0
    bash scripts/gate.sh "$machine" > "$build/film-gate.table" 2> "$build/film-gate.log" ||
        result=$?
    if ((result == 0)); then exit 0; fi
    if ! grep -Eiq 'limit reached|pool is full|free test machine slot|pool remained full|in use' \
        "$build/film-gate.log"; then
        awk -F'|' '$4 ~ /RED/ {print "Gate row awaiting PASS:" $2}' "$build/film-gate.table" >&2
        exit "$result"
    fi
    if ((attempt == 15 || SECONDS + 120 > deadline)); then
        echo "No free gate slot after the allowed retries." >&2
        exit "$result"
    fi
    cleanup
    echo "Waiting two minutes for a gate slot." >&2
    sleep 120
done
