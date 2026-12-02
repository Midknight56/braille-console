#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
# Each invocation runs T0 on a fresh guest. Pending cases keep the gate red.
set -u
cd "$(dirname "$0")/.." || exit 1
machine=${1:-brl-gate}
printf '| Test | Checks | Result |\n| --- | --- | --- |\n'
if details=$(tests/target/t0_skeleton.sh "$machine" 2>&1); then
    result=PASS
else
    result=RED
fi
printf '%s\n' "$details" >&2
printf '| T0 | Three raw cells read back on rig A | %s |\n' "$result"
gate_todo() { printf '| %s | %s | RED |\n' "$1" "$2"; }
if make -s -C tests/host t1 >&2; then t1=PASS; else t1=RED; fi
printf '| T1 | Baum packets and key decoding | %s |\n' "$t1"
gate_todo T2 'Raw writes and device identity'
gate_todo T3 '200 text cases through the independent reader'
gate_todo T4 'Key events and read notification'
gate_todo T5 'Shell, long line and editor on the display'
gate_todo T6 'Two clients take turns owning the display'
gate_todo T7 'Lost connection, bad bytes and silent display'
exit 1
