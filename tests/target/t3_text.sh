#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -euo pipefail
cd "$(dirname "$0")/../.."
machine=${1:?usage: t3_text.sh MACHINE}
qemu=${BRAILLE_QEMU:-$HOME/qemu-local/bin/qemu-system-x86_64}
test -x "$qemu"
[[ $machine =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]]
if systemctl is-active --quiet "qvm-$machine"; then
    echo "Test machine is already in use" >&2
    exit 1
fi

work=$(mktemp -d)
boot=0
server=
reader=
stop_run() {
    if ((boot)); then qvm down "$machine"; boot=0; fi
    for pid in "$reader" "$server"; do
        if [[ -z $pid ]]; then continue; fi
        kill "$pid" 2>/dev/null || :
        for _ in {1..20}; do
            if ! kill -0 "$pid" 2>/dev/null; then break; fi
            sleep 0.1
        done
        kill -KILL "$pid" 2>/dev/null || :
        wait "$pid" 2>/dev/null || :
    done
    reader=
    server=
}
cleanup() {
    stop_run
    rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

cc=(qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/core -Isrc/libbrl)
"${cc[@]}" -c src/libbrl/libbrl.c -o "$work/libbrl.o"
ntox86_64-ar rcs "$work/libbrl.a" "$work/libbrl.o"
"${cc[@]}" tests/target/t3_client.c "$work/libbrl.a" -o "$work/t3_client"
"${cc[@]}" tools/brlsay.c "$work/libbrl.a" -o "$work/brlsay"
driver=$work/brl-baum
if [[ -n ${BRL_T3_DRIVER:-} ]]; then
    install -m 700 "$BRL_T3_DRIVER" "$driver"
else
    "${cc[@]}" src/qnx/brl_resmgr.c src/qnx/serial.c src/core/baum.c \
        src/core/tables.c -lsecpol -o "$driver"
fi
test -f "$driver"

# This test owns its own virtual display port and local BrlAPI number.
exec 8>"/tmp/brl-t3-$(id -u).lock"
flock -n 8 || { echo "T3 display is in use"; exit 1; }
printf '#!/bin/bash\nexport BRLAPI_HOST=:36\nexec %q "$@"\n' "$qemu" >"$work/run"
chmod 700 "$work/run"

for table in computer english; do
    column=1
    flags=
    if [[ $table == english ]]; then
        column=2
        flags='-t english'
    fi
    rm -f -- "$work/ready" "$work/guest"
    brltty -n -q -e -f /dev/null -P "$work/pid" -W "$work" -b vr \
        -d server:127.0.0.1:31756 -x no -s no -A host=:36,auth=none \
        >"$work/server" 2>&1 &
    server=$!
    python3 -u tests/target/t3_reader.py "$machine" 31756 "$column" \
        "$work/guest" "$work/ready" &
    reader=$!
    for _ in {1..100}; do
        kill -0 "$server" "$reader" || { cat "$work/server"; exit 1; }
        if [[ -f $work/ready && -S /var/lib/BrlAPI/36 ]]; then break; fi
        sleep 0.1
    done
    if [[ ! -f $work/ready || ! -S /var/lib/BrlAPI/36 ]]; then
        echo "T3 display setup incomplete" >&2
        cat "$work/server"
        exit 1
    fi

    for attempt in {0..15}; do
        boot=1
        if qvm up "$machine" --braille --qemu "$work/run" >"$work/boot" 2>&1; then
            break
        fi
        if ! grep -iq 'limit\|at most' "$work/boot"; then
            echo "T3 guest setup did not complete" >&2
            exit 1
        fi
        boot=0
        if ((attempt == 15)); then
            echo "T3 guest pool is full" >&2
            exit 1
        fi
        sleep 120
    done
    qvm put "$machine" "$driver" "$work/brlsay" "$work/t3_client" /tmp/
    qvm sudo "$machine" "/tmp/brl-baum -d /dev/ser2 $flags >/tmp/t3-driver.log 2>&1 </dev/null &"
    qvm ssh "$machine" 'waitfor /dev/brl0 5' >/dev/null || {
        echo "T3 setup did not open the $table text profile" >&2
        exit 1
    }
    guest_port=$(qvm info "$machine" | sed -n 's/^ssh_port=\([0-9][0-9]*\) .*/\1/p')
    [[ $guest_port =~ ^[0-9]+$ ]]
    printf '%s\n' "$guest_port" >"$work/guest.tmp"
    mv "$work/guest.tmp" "$work/guest"
    wait "$reader"
    reader=
    stop_run
done
