#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
# Run on the Linux host. MACHINE must be a name reserved for this run.
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -eu
cd "$(dirname "$0")/../.."
machine=${1:?usage: t0_skeleton.sh MACHINE}
qemu=${BRAILLE_QEMU:-$HOME/qemu-local/bin/qemu-system-x86_64}
test -x "$qemu"
[[ $machine =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
if systemctl is-active --quiet "qvm-$machine"; then
    echo "Machine is already in use" >&2
    exit 1
fi
work=$(mktemp -d)
boot=0
server=
reader=
cleanup() {
    if ((boot)); then qvm down "$machine"; fi
    for pid in "$reader" "$server"; do
        if [[ -n $pid ]]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
    done
    rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
# Use a separate local BrlAPI display number for this test.
exec 8>"/tmp/brl-t0-$(id -u).lock"
flock -n 8 || { echo "Rig A is in use"; exit 1; }
brltty -n -q -e -f /dev/null -P "$work/pid" -W "$work" -b vr \
    -d server:127.0.0.1:31752 -x no -s no -A host=:31,auth=none >"$work/server" 2>&1 &
server=$!
python3 -u tests/target/t0_reader.py >"$work/display" &
reader=$!
for i in {1..100}; do
    kill -0 "$server" "$reader" || { cat "$work/server"; exit 1; }
    if grep -qx READY "$work/display" && [[ -S /var/lib/BrlAPI/31 ]]; then break; fi
    sleep 0.1
done
grep -qx READY "$work/display" && test -S /var/lib/BrlAPI/31 || { echo "Display setup incomplete"; cat "$work/server"; exit 1; }
printf '#!/bin/bash\nexport BRLAPI_HOST=:31\nexec %q "$@"\n' "$qemu" >"$work/run"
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
echo "Fresh guest. Rig A has 40 cells."
if [[ -x scripts/deploy.sh && -f build/x86_64/brl-baum ]]; then
    scripts/deploy.sh "$machine"
    qvm sudo "$machine" '/tmp/brl-baum -d /dev/ser2 >/tmp/brl-driver.log 2>&1 </dev/null &'
    qvm ssh "$machine" 'waitfor /dev/brl0 5' >/dev/null || { qvm ssh "$machine" cat /tmp/brl-driver.log; exit 1; }
fi
qvm ssh "$machine" 'test -c /dev/brl0' || { echo "FAIL T0: /dev/brl0 is missing"; exit 1; }
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude tests/target/t0_write.c -o "$work/brl-t0"
qvm put "$machine" "$work/brl-t0" /tmp/
qvm ssh "$machine" '/tmp/brl-t0 </dev/null >/tmp/brl-t0.log 2>&1 &'
for i in {1..100}; do
    if grep -Eq '^Visual "abc {37}"$' "$work/display" &&
       grep -Eq '^Braille "1\|12\|14(\| ){37}"$' "$work/display"; then
        grep -E '^(Visual "abc|Braille "1\|12\|14)' "$work/display"
        echo 'PASS T0: three raw cells read back as abc'
        exit 0
    fi
    sleep 0.1
done
cat "$work/display"
echo "FAIL T0: expected cells missing"
exit 1
