#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -eu
cd "$(dirname "$0")/../.."

machine=${1:?usage: t2_run.sh MACHINE [t2|t6|both]}
cases=${2:-both}
[[ $machine =~ ^[a-z0-9][a-z0-9-]{0,30}$ && $# -le 2 ]] || exit 2
[[ $cases == t2 || $cases == t6 || $cases == both ]] || exit 2
: "${QNX_TARGET:?source ~/qnx800/qnxsdp-env.sh first}"
driver=${BRL_TEST_DRIVER:-build/x86_64/brl-baum}
qemu=${BRAILLE_QEMU:-$HOME/qemu-local/bin/qemu-system-x86_64}
test -x "$driver" && test -x "$qemu"
if systemctl is-active --quiet "qvm-$machine"; then
    echo "Machine is already in use" >&2
    exit 1
fi

work=$(mktemp -d)
boot=0
server=
reader=
client=
cleanup() {
    if ((boot)); then qvm down "$machine"; fi
    for pid in "$client" "$reader" "$server"; do
        if [[ -n $pid ]]; then
            kill "$pid" 2>/dev/null || :
            wait "$pid" 2>/dev/null || :
        fi
    done
    rm -r -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude \
    tests/target/t2_device.c -o "$work/brl-t2"
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude \
    tests/target/t6_focus.c -o "$work/brl-t6"

port=35752
api=31
exec 8>"/tmp/brl-t0-$(id -u).lock"
flock 8
brltty -n -q -e -f /dev/null -P "$work/pid" -W "$work" -b vr \
    -d "server:127.0.0.1:$port" -x no -s no -A "host=:$api,auth=none" \
    >"$work/server" 2>&1 &
server=$!
python3 -u tests/target/t2_reader.py "$port" >"$work/display" &
reader=$!
for _ in {1..100}; do
    kill -0 "$server" "$reader" || { cat "$work/server"; exit 1; }
    if grep -qx READY "$work/display" && [[ -S /var/lib/BrlAPI/$api ]]; then break; fi
    sleep 0.1
done
grep -qx READY "$work/display" && test -S /var/lib/BrlAPI/$api || {
    echo 'Display setup incomplete' >&2
    cat "$work/server" >&2
    exit 1
}
printf '#!/bin/bash\nexport BRLAPI_HOST=:%s\nexec %q "$@"\n' "$api" "$qemu" >"$work/run"
chmod 700 "$work/run"

boot=1
for attempt in {0..15}; do
    if qvm up "$machine" --braille --qemu "$work/run" >"$work/boot" 2>&1; then break; fi
    if ((attempt == 15)) || ! grep -q 'limit reached' "$work/boot"; then
        tail -1 "$work/boot" >&2
        exit 1
    fi
    echo 'Guest pool is full. Waiting for a free slot.' >&2
    sleep 120
done

mkdir "$work/deploy"
cp "$driver" "$work/deploy/brl-baum"
qvm put "$machine" "$work/deploy/brl-baum" "$work/brl-t2" "$work/brl-t6" /tmp/
qvm ssh "$machine" 'chmod 755 /tmp/brl-baum /tmp/brl-t2 /tmp/brl-t6'
qvm sudo "$machine" '/tmp/brl-baum -d /dev/ser2 >/tmp/brl-driver.log 2>&1 </dev/null &'
qvm ssh "$machine" 'waitfor /dev/brl0 5' >/dev/null || {
    qvm ssh "$machine" cat /tmp/brl-driver.log
    exit 1
}

wait_row() {
    local expected=$1
    for _ in {1..100}; do
        if grep -Fxq "$expected" "$work/display"; then
            printf '%s\n' "$expected"
            return 0
        fi
        sleep 0.1
    done
    echo "Expected: $expected" >&2
    cat "$work/display" >&2
    return 1
}

run_t2() {
    local tail
    qvm ssh "$machine" /tmp/brl-t2 || return 1
    printf -v tail '| %.0s' {1..36}
    wait_row "Braille \"1|12|14|1245$tail\"" || return 1
    echo 'PASS T2: device controls and 40 verified cells'
}

run_t6() {
    local step dots= row ready
    qvm ssh "$machine" /tmp/brl-t6 >"$work/focus" 2>&1 &
    client=$!
    for step in 1 2 3; do
        ready=0
        for _ in {1..100}; do
            if grep -Fxq "ROW $step" "$work/focus"; then ready=1; break; fi
            kill -0 "$client" 2>/dev/null || break
            sleep 0.1
        done
        if ((!ready)); then cat "$work/focus"; return 1; fi
        case $step in 1) dots=1;; 2) dots=12;; 3) dots=14;; esac
        printf -v row "$dots|%.0s" {1..39}
        wait_row "Braille \"$row$dots\"" || return 1
        qvm ssh "$machine" touch "/tmp/brl-t6-row-$step" || return 1
    done
    local result=0
    wait "$client" || result=$?
    client=
    sed '/^ROW [1-3]$/d' "$work/focus"
    ((result == 0)) || return "$result"
    echo 'PASS T6: three complete rows in focus order'
}

result=0
if [[ $cases != t6 ]]; then run_t2 || result=1; fi
if [[ $cases != t2 ]]; then run_t6 || result=1; fi
exit "$result"
