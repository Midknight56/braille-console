#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail
cd -- "$(dirname -- "$0")/../.."
export PATH="$PWD/tools:$PATH"

work=$(mktemp -d)
trap 'rm -f -- "$work"/{state,brl-baum,brl-baum-stall,brl-t11-owner,owner.log}; rmdir -- "$work"' EXIT
if [[ ${1:-} == --host && $# == 1 ]]; then
    cc -std=c11 -Wall -Wextra -Werror tests/host/test_serial_deadlines.c -o "$work/state"
    "$work/state"
    exit
fi
if [[ $# != 1 || ( $1 != --requirement && ! $1 =~ ^[a-z0-9][a-z0-9-]{0,30}$ ) ]]; then
    echo 'Usage: t11_latency.sh MACHINE, --host or --requirement' >&2
    exit 2
fi

requirement='raised priority 99th percentile under 100 ms, every press answered'
raised_bound_ms=100
revision=$(git log -1 --format=%H -S "$requirement" -- tests/target/t11_latency.sh)
if [[ -z $revision ]]; then
    echo 'FAIL T11: Commit the requirement before running the test.' >&2
    exit 1
fi
printf 'Requirement: %s. Commit: %s\n' "$requirement" "$revision"
if [[ $1 == --requirement ]]; then
    exit
fi

source ~/qnx800/qnxsdp-env.sh >/dev/null
target_flags=(-Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/core)
driver_sources=(src/qnx/*.c src/core/baum.c src/core/tables.c)
qcc "${target_flags[@]}" "${driver_sources[@]}" -lsecpol -o "$work/brl-baum"
qcc "${target_flags[@]}" "${driver_sources[@]}" -lsecpol -DBRL_T11_STALL_WRITE \
    -Wl,--wrap=write tests/target/t11_owner.c -o "$work/brl-baum-stall"
qcc "${target_flags[@]}" tests/target/t11_owner.c -o "$work/brl-t11-owner"

PYTHONPATH=host/brl-view:host/tests python3 -Bu - "$1" "$work" "$raised_bound_ms" <<'PY'
from contextlib import contextmanager
from math import ceil
from pathlib import Path
import re
import signal
import socket
import statistics
import subprocess
import sys
import time

from bridge import Decoder, DISPLAY, ROUTING_KEY, packet
from test_rigs import command, logged, machine, wait_for

PRESSES = 1000
CPUS = 2
OWNER = 12
LOAD = 10
RAISED = 14
SILENT = "Braille serial peer silent"
RESUMED = "Braille serial input resumed"
PRIORITIES = re.compile(r"^Braille dispatch priority (\d+), timer pulse priority (\d+)$", re.M)


def driver_log(name):
    return command("qvm", "ssh", name, "cat /tmp/brl-t11-driver.log", timeout=10)


@contextmanager
def boot(name, work, priority, stalled=False):
    driver = "brl-baum-stall" if stalled else "brl-baum"
    with machine(name, "--cpus", str(CPUS), "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
        port = re.search(r"^serial_link_tcp=(\d+)\b", command("qvm", "info", name), re.M)
        if not port:
            raise RuntimeError("Rig B serial port is missing")
        command("qvm", "put", name, str(work / driver), str(work / "brl-t11-owner"), "/tmp/")
        with socket.create_connection(("127.0.0.1", int(port[1])), timeout=3) as link:
            link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            args = f" -p {priority}" if priority is not None else ""
            command("qvm", "sudo", name, f"/tmp/{driver}{args} </dev/null >/tmp/brl-t11-driver.log 2>&1 &")
            try:
                command("qvm", "ssh", name, "waitfor /dev/brl0 5", timeout=10)
            except subprocess.CalledProcessError as error:
                raise RuntimeError(f"Display driver did not start. {driver_log(name).strip()}") from error
            yield link


def press(link, decoder, index, seconds=3):
    cell = index % 40
    key = packet(ROUTING_KEY, bytes((cell + 1,))) + packet(ROUTING_KEY, b"\0")
    expected = bytes((index & 0xff, index >> 8, cell, 0x1b)) + bytes(36)
    start = time.monotonic_ns()
    deadline = start + seconds * 1_000_000_000
    link.sendall(key)
    while (remaining := deadline - time.monotonic_ns()) > 0:
        link.settimeout(remaining / 1_000_000_000)
        data = link.recv(4096)
        received = time.monotonic_ns()
        if not data:
            raise RuntimeError("Rig B serial link closed")
        rows = [payload for code, payload in decoder.feed(data) if code == DISPLAY]
        if rows:
            if rows != [expected]:
                raise RuntimeError(f"Press {index + 1} did not return the expected 40 cells exactly once")
            return (received - start) / 1_000_000
    raise TimeoutError("Timed out waiting for a row")


@contextmanager
def owner(name, work, count, load):
    log = work / "owner.log"
    args = f"/tmp/brl-t11-owner {count} {OWNER} {load}"
    with logged(log, "qvm", "ssh", name, args) as client:
        ready = f"READY {CPUS if load else 0} {OWNER} {load}"

        def started():
            lines = log.read_text().splitlines()
            if ready in lines:
                return True
            if client.poll() is not None:
                raise RuntimeError(f"Display owner did not start. {' '.join(lines)}")
            return False

        wait_for(started, "Display owner did not report all load loops ready", timeout=8)
        yield
        if client.wait(timeout=8):
            raise RuntimeError(f"Display owner did not finish. {log.read_text().strip()}")


def preflight(name, work):
    with boot(name, work, RAISED, stalled=True) as link:
        log = wait_for(lambda: (lines if SILENT in (lines := driver_log(name)) else ""),
                       "Driver did not mark the serial peer silent", timeout=4)
        if log.splitlines().count(SILENT) != 1:
            raise RuntimeError("Driver repeated the silence mark")
        with owner(name, work, 1, 0):
            press(link, Decoder(), 0)
        if RESUMED not in driver_log(name).splitlines():
            raise RuntimeError("Driver did not mark the serial peer active again")
    print("PASS T11 pulse checks: silence and resumed input, stalled partial row reached all 40 cells")


def active_guests():
    return sum(fields[1:2] == ["active"]
               for fields in map(str.split, command("qvm", "list").splitlines()))


def measure(name, work, setting, priority):
    with boot(name, work, priority) as link:
        match = wait_for(lambda: PRIORITIES.search(driver_log(name)),
                         "Driver priorities were not reported", timeout=4)
        dispatch, pulse = map(int, match.groups())
        if dispatch != pulse or (priority is not None and dispatch != priority):
            raise RuntimeError(f"Unexpected priorities for {setting} driver")
        decoder = Decoder()
        samples = []
        guests_start = active_guests()
        with owner(name, work, PRESSES, LOAD):
            for index in range(PRESSES):
                try:
                    samples.append(press(link, decoder, index))
                except TimeoutError as error:
                    raise RuntimeError(f"{setting} driver answered {len(samples)}/{PRESSES} presses") from error
            link.settimeout(0.1)
            try:
                while extra := link.recv(4096):
                    if any(code == DISPLAY for code, _ in decoder.feed(extra)):
                        raise RuntimeError(f"{setting} driver sent an extra row")
            except TimeoutError:
                pass
        guests_end = active_guests()
        median = statistics.median(samples)
        p99 = sorted(samples)[ceil(len(samples) * 0.99) - 1]
        worst = max(samples)
        print(f"{setting}: dispatch={dispatch} timer_pulse={pulse} owner={OWNER} load={LOAD} "
              f"busy_loops={CPUS} active_guests_at_start={guests_start} "
              f"active_guests_at_end={guests_end} answered={len(samples)}/{PRESSES} "
              f"median_ms={median:.3f} p99_ms={p99:.3f} worst_ms={worst:.3f}")
        return p99


def main(name, directory, limit):
    work = Path(directory)
    bound = float(limit)
    print("Scope: our driver's path on QEMU. Rig B sends a routing press and release. "
          "The display owner reads the key and "
          "writes a new raw row. Rig B stops its clock when all 40 cells arrive.")
    preflight(name, work)
    print("Load: one continuous busy loop per guest CPU. The owner is above the load so it "
          "can answer. With the owner below both loops it cannot run while they are busy.")
    measure(name, work, "default", None)
    p99 = measure(name, work, "raised", RAISED)
    if p99 >= bound:
        raise RuntimeError(f"Raised priority 99th percentile must be under {bound:g} ms")
    print(f"PASS T11: both settings answered every press and raised priority 99th percentile was under {bound:g} ms")


signal.signal(signal.SIGTERM, signal.default_int_handler)
try:
    main(*sys.argv[1:])
except (OSError, RuntimeError, subprocess.SubprocessError) as error:
    sys.exit(f"FAIL T11: {error}")
PY
