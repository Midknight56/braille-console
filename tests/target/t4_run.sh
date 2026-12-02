#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -euo pipefail
cd "$(dirname "$0")/../.."

machine=${1:?usage: t4_run.sh MACHINE}
[[ $machine =~ ^[a-z0-9][a-z0-9-]{0,30}$ && $# == 1 ]] || exit 2
: "${QNX_TARGET:?source ~/qnx800/qnxsdp-env.sh first}"
driver=${BRL_TEST_DRIVER:-build/x86_64/brl-baum}
test -x "$driver"
if systemctl is-active --quiet "qvm-$machine"; then
    echo 'Test machine is already in use' >&2
    exit 1
fi

work=$(mktemp -d)
boot=0
cleanup() {
    if ((boot)); then qvm down "$machine"; fi
    rm -f -- "$work/boot" "$work/brl-baum" "$work/brl-t4"
    rmdir -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude \
    tests/target/t4_keys.c -o "$work/brl-t4"
install -m 700 "$driver" "$work/brl-baum"
for attempt in {0..15}; do
    if qvm up "$machine" --serial-link >"$work/boot" 2>&1; then
        boot=1
        break
    fi
    if ! grep -q 'limit reached' "$work/boot"; then
        tail -3 "$work/boot" >&2
        if ((attempt < 2)); then
            # The previous test may still be stopping a machine of the same name.
            qvm down "$machine" >/dev/null 2>&1 || :
            sleep 10
            continue
        fi
        if ! grep -q 'already up' "$work/boot"; then boot=1; fi
        echo 'T4 guest setup did not complete' >&2
        exit 1
    fi
    if ((attempt == 15)); then
        echo 'T4 guest pool is full' >&2
        exit 1
    fi
    echo 'Guest pool is full. Waiting for a free slot.' >&2
    sleep 120
done

port=$(qvm info "$machine" | sed -n 's/^serial_link_tcp=\([0-9][0-9]*\) .*/\1/p')
[[ -n $port ]]
qvm put "$machine" "$work/brl-baum" "$work/brl-t4" /tmp/
qvm ssh "$machine" chmod 755 /tmp/brl-baum /tmp/brl-t4
qvm sudo "$machine" '/tmp/brl-baum -d /dev/ser2 >/tmp/brl-driver.log 2>&1 </dev/null &'
qvm ssh "$machine" 'waitfor /dev/brl0 5' >/dev/null || {
    echo 'T4 setup did not open the braille device' >&2
    exit 1
}
python3 -u tests/target/t4_inject.py "$machine" "$port"
