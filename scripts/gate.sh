#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
# Each invocation runs T0 on a fresh guest. Pending cases keep the gate red.
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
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
device_red=0
gate_device() {
    local result=RED
    if bash tests/target/t2_run.sh "$machine" "$3" >&2; then result=PASS; fi
    printf '| %s | %s | %s |\n' "$1" "$2" "$result"
    [[ $result == PASS ]] || device_red=1
}
if make -s -C tests/host t1 >&2; then t1=PASS; else t1=RED; fi
printf '| T1 | Baum packets and key decoding | %s |\n' "$t1"
gate_device T2 'Raw writes and device identity' t2
t3=RED
if bash tests/host/test_tables.sh >&2 &&
    BRL_T3_DRIVER=build/x86_64/brl-baum bash tests/target/t3_text.sh "$machine" >&2; then
    t3=PASS
fi
printf '| T3 | 200 text cases through the independent reader | %s |\n' "$t3"
t4=RED
if bash tests/target/t4_run.sh "$machine" >&2; then t4=PASS; fi
printf '| T4 | Key events and read notification | %s |\n' "$t4"
t5=RED
if bash tests/host/test_screen.sh >&2 &&
    bash tests/target/t5_run.sh "$machine" --driver build/x86_64/brl-baum >&2; then t5=PASS; fi
printf '| T5 | Shell, long line and editor on the display | %s |\n' "$t5"
gate_device T6 'Two clients take turns owning the display' t6
rig=RED
if BRAILLE_BROWSER="${BRAILLE_BROWSER:-$HOME/.cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell}" bash host/tests/run.sh "$machine" >&2; then rig=PASS; fi
printf '| RIG | Rig A and rig B show 40 cells and send keys | %s |\n' "$rig"
t7=RED
if bash tests/target/t7_faults.sh "$machine" >&2; then t7=PASS; fi
printf '| T7 | Lost connection, bad bytes and silent display | %s |\n' "$t7"
t8=RED
if bash tests/host/test_policy.sh >&2 &&
    bash tests/target/t8_policy.sh "${BRL_T8_MACHINE:-braille-console-g1-8}" >&2; then t8=PASS
fi
printf '| T8 | Display owner policy on rig B | %s |\n' "$t8"
t12=RED
if bash tests/target/t12_boot.sh "${BRL_T12_MACHINE:-braille-console-g2-12}" >&2; then
    t12=PASS
fi
printf '| T12 | Cold boot console row on rig B | %s |\n' "$t12"
t11=RED
if bash tests/target/t11_latency.sh --host >&2 &&
    bash tests/target/t11_latency.sh "$machine" >&2; then
    t11=PASS
fi
printf '| T11 | Routing key to cells under load | %s |\n' "$t11"
t13=RED
if ( source ~/qnx800/qnxsdp-env.sh &&
    PYTHONPATH=host/tests python3 -Bu tests/target/t13_profiles.py "$machine" ) >&2; then
    t13=PASS
fi
printf '| T13 | Rig B shows 80 cells and routes and pans at that width | %s |\n' "$t13"
t14=RED
if bash tests/target/t14_alarm.sh --host >&2 &&
    bash tests/target/t14_alarm.sh "${BRL_T14_MACHINE:-braille-console-g5-14}" >&2; then
    t14=PASS
fi
printf '| T14 | Critical system alarm reaches all 40 cells and restores the shell | %s |\n' "$t14"
[[ $result == PASS && $device_red == 0 && $t1 == PASS && $t3 == PASS &&
   $t4 == PASS && $t5 == PASS && $rig == PASS && $t7 == PASS && $t8 == PASS &&
   $t12 == PASS && $t11 == PASS && $t13 == PASS && $t14 == PASS ]]
