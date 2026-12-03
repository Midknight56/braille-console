#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail
cd -- "$(dirname -- "$0")/../.."
export PATH="$PWD/tools:$PATH"
work=$(mktemp -d)
trap 'rm -f -- "$work"/{host-test,brl-baum,brlterm,brlalert,libbrl.o,libbrl.a,t14-writer,brl.policy.bin}; rmdir -- "$work"' EXIT
if [[ ${1:-} == --host && $# == 1 ]]; then
    cc -std=c11 -Wall -Wextra -Werror tests/host/test_alarm.c -o "$work/host-test"
    "$work/host-test"
    exit
fi
if [[ $# != 1 || ! $1 =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]]; then
    echo 'Usage t14_alarm.sh MACHINE or t14_alarm.sh --host' >&2
    exit 2
fi
source ~/qnx800/qnxsdp-env.sh >/dev/null
flags=(-Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/core -Isrc/libbrl)
qcc "${flags[@]}" -c src/libbrl/libbrl.c -o "$work/libbrl.o"
ntox86_64-ar rcs "$work/libbrl.a" "$work/libbrl.o"
qcc "${flags[@]}" tests/target/t14_writer.c "$work/libbrl.a" -lslog2 -o "$work/t14-writer"
qcc "${flags[@]}" tools/brlalert.c "$work/libbrl.a" -lslog2parse -o "$work/brlalert"
qcc "${flags[@]}" src/qnx/*.c src/core/baum.c src/core/tables.c -lsecpol -o "$work/brl-baum"
qcc "${flags[@]}" src/brlterm/brlterm.c src/core/screen_model.c -o "$work/brlterm"
secpolcompile -m -p 1806 -o "$work/brl.policy.bin" policy/brl.policy
# The first complete run reached a 490.005 ms ceiling with 12 active guests at start.
# Add 50 ms and round up to the next 50 ms.
bound_ms=550
PYTHONPATH=host/brl-view:host/tests python3 -Bu tests/target/t14_alarm.py "$1" "$work" "$bound_ms"
