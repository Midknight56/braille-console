#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

prepare() {
    export PATH="$PWD/tools:$PATH"
    set +u
    source ~/qnx800/qnxsdp-env.sh >/dev/null
    set -u
    work=$(mktemp -d)
    guest_owned=0
    trap cleanup EXIT
    trap 'exit 130' INT TERM
}

cleanup() {
    local listing stopped=0
    if ((guest_owned)); then
        if qvm down "$machine" && listing=$(qvm list); then
            stopped=$(awk -v name="$machine" '$1 == name && $2 == "active" { print 1 }' <<<"$listing")
        else
            stopped=1
        fi
    fi
    rm -f -- "$work"/{boot,owner.c,brl-t9,brl-baum,brlterm}
    rmdir -- "$work"
    if [[ $stopped == 1 ]]; then
        echo 'Could not verify that the test guest stopped.' >&2
        return 1
    fi
}

start_guest() {
    local attempt
    for attempt in {0..15}; do
        guest_owned=1
        if qvm up "$machine" --cpus 2 --serial-link --qemu /usr/bin/qemu-system-x86_64 >"$work/boot" 2>&1; then
            break
        fi
        if grep -q 'already up' "$work/boot"; then
            guest_owned=0
            echo 'Guest name is already in use.' >&2
            return 1
        fi
        if ! grep -q 'limit reached' "$work/boot"; then
            echo 'Guest setup did not complete. See the guest log in the host machine state folder.' >&2
            return 1
        fi
        guest_owned=0
        if ((attempt == 15)); then
            echo 'Guest pool stayed full.' >&2
            return 1
        fi
        echo 'Guest pool is full. Waiting for a free slot.' >&2
        sleep 120
    done
    port=$(qvm info "$machine" | sed -n 's/^serial_link_tcp=\([0-9][0-9]*\) .*/\1/p')
    [[ -n $port ]]
}

build_driver() {
    qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/core \
        src/qnx/*.c src/core/baum.c src/core/tables.c -lsecpol -o "$work/brl-baum"
}

build_owner() {
    cat >"$work/owner.c" <<'C'
/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "brl.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>
#include <unistd.h>

static atomic_uint running_loops;
static const char done[] = "/tmp/brl-t9-done";
static int owner_priority;

static void check(int success, const char *step)
{
    if (!success) {
        fprintf(stderr, "T9 owner: %s\n", step);
        exit(EXIT_FAILURE);
    }
}

static void *busy(void *arg)
{
    const unsigned cpu = *(const unsigned *)arg;
    int policy;
    struct sched_param sched;
    check(pthread_getschedparam(pthread_self(), &policy, &sched) == 0 &&
          policy == SCHED_RR && sched.sched_priority == owner_priority,
          "match load thread scheduling to the owner");
    check(ThreadCtl(_NTO_TCTL_RUNMASK, (void *)(uintptr_t)(1u << cpu)) == 0,
          "set load thread CPU");
    atomic_fetch_add(&running_loops, 1);
    for (;;) {
        atomic_signal_fence(memory_order_seq_cst);
    }
    return NULL;
}

int main(int argc, char **argv)
{
    (void)argv;
    alarm(300);
    int fd = open(BRL_DEVICE, O_RDWR | O_NONBLOCK);
    check(fd >= 0 && devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL) == 0, "take display focus");

    int policy;
    struct sched_param sched;
    check(pthread_getschedparam(pthread_self(), &policy, &sched) == 0, "read owner priority");
    check(pthread_setschedparam(pthread_self(), SCHED_RR, &sched) == 0, "set owner policy");
    owner_priority = sched.sched_priority;
    unsigned cpus = argc > 1 ? _syspage_ptr->num_cpu : 0;
    unsigned ids[sizeof(unsigned) * CHAR_BIT];
    check(cpus <= sizeof ids / sizeof ids[0], "CPU count exceeds available CPU mask");
    for (unsigned cpu = 0; cpu < cpus; ++cpu) {
        ids[cpu] = cpu;
        pthread_t thread;
        check(pthread_create(&thread, NULL, busy, &ids[cpu]) == 0, "start load thread");
    }
    while (atomic_load(&running_loops) != cpus)
        usleep(1000);

    printf("READY %u %d\n", cpus, owner_priority);
    fflush(stdout);
    struct pollfd input = {.fd = fd, .events = POLLIN};
    for (;;) {
        int ready = poll(&input, 1, 250);
        if (ready < 0 && errno == EINTR)
            continue;
        check(ready >= 0, "wait for keys");
        if (ready == 0) {
            if (access(done, F_OK) == 0)
                break;
            continue;
        }
        check(!(input.revents & (POLLERR | POLLHUP | POLLNVAL)), "display input unavailable");
        if (!(input.revents & POLLIN))
            continue;
        struct brl_key_event events[32];
        ssize_t bytes = read(fd, events, sizeof events);
        if (bytes < 0 && (errno == EINTR || errno == EAGAIN))
            continue;
        check(bytes > 0 && (size_t)bytes % sizeof events[0] == 0, "read whole key events");
        for (size_t i = 0; i < (size_t)bytes / sizeof events[0]; ++i) {
            check(events[i].type == BRL_EVENT_KEY && events[i].pressed <= 1, "read valid key events");
            if (events[i].pressed)
                printf("%u\n", (unsigned)events[i].code);
        }
    }
    check(fflush(stdout) == 0, "save delivered presses");
    return EXIT_SUCCESS;
}
C
    qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude \
        "$work/owner.c" -o "$work/brl-t9"
}

run_t9() {
    PYTHONPATH="$PWD/tests/target" python3 -Bu - "$@" <<'PY'
from collections import Counter
import os
import random
import socket
import subprocess
import sys
import tempfile
import time

from t5_console import DISPLAY_KEYS, ROUTING_KEY, Display, command

COUNT = 10_000
RATE = 50


def score(sent, received):
    common = sum((Counter(sent) & Counter(received)).values())
    if sent == received:
        return len(received), 0, 0, 0
    # Each bit marks a position where the longest in-order match grows.
    positions = {}
    for i, code in enumerate(sent):
        positions[code] = positions.get(code, 0) | (1 << i)
    matched = 0
    for code in received:
        candidates = matched | positions.get(code, 0)
        matched = candidates & ~(candidates - ((matched << 1) | 1))
    return len(received), len(sent) - common, common - matched.bit_count(), len(received) - common


def count_active(text):
    return sum(fields[1:2] == ["active"] for fields in map(str.split, text.splitlines()))


def sequence():
    keys = [(ROUTING_KEY, cell + 1, 0x100 + cell) for cell in range(40)]
    codes = (0x200, 1, 0x202, 3, 2, 4, 0x206, 0x207)
    keys.extend((DISPLAY_KEYS, 1 << bit, code) for bit, code in enumerate(codes))
    rng = random.Random(9)
    stream = []
    while len(stream) < COUNT:
        rng.shuffle(keys)
        stream.extend(keys)
    return stream[:COUNT]


def send_keys(display, keys, rate=RATE):
    next_press = time.monotonic()
    for index, (report, value, _) in enumerate(keys):
        time.sleep(max(0, next_press - time.monotonic()))
        sent_at = time.monotonic()
        if index == 0:
            first = sent_at
        display.key(report, value)
        next_press = sent_at + 1 / rate
    return (len(keys) - 1) / (sent_at - first)


def measure(machine, display, keys, loaded):
    command("qvm", "ssh", machine, "rm -f /tmp/brl-t9-done")
    owner = "/tmp/brl-t9 load" if loaded else "/tmp/brl-t9"
    with tempfile.TemporaryFile() as log, subprocess.Popen(
        ("qvm", "ssh", machine, owner), stdout=log, stderr=log,
    ) as client:
        try:
            for _ in range(100):
                ready, newline, _ = os.pread(log.fileno(), 128, 0).partition(b"\n")
                if newline or client.poll() is not None:
                    break
                time.sleep(0.1)
            fields = ready.split()
            if len(fields) != 3 or fields[0] != b"READY":
                raise RuntimeError(f"Display owner did not get ready: {ready!r}")
            loops, priority = map(int, fields[1:])
            if loops != (2 if loaded else 0):
                raise RuntimeError(f"Unexpected number of load loops: {loops}")
            guests = count_active(command("qvm", "list", capture_output=True, text=True).stdout)
            actual_rate = send_keys(display, keys)
            time.sleep(1)
            command("qvm", "ssh", machine, "touch /tmp/brl-t9-done", timeout=10)
            if client.wait(timeout=10):
                log.seek(0)
                tail = log.read().decode(errors="replace").splitlines()[-5:]
                raise RuntimeError(f"Display owner did not finish: {tail}")
        finally:
            if client.poll() is None:
                client.kill()
        log.seek(0)
        received = [int(line) for line in log.read().splitlines()[1:]]
    sent = [code for _, _, code in keys]
    delivered, missed, out_of_order, extra = score(sent, received)
    load = f"{loops} busy loops at owner priority {priority}" if loaded else "none"
    print(f"sent={len(sent)} delivered={delivered} missed={missed} out_of_order={out_of_order} "
          f"duplicate_or_unexpected={extra} target_rate={RATE} actual_rate={actual_rate:.2f} "
          f"presses/sec load={load} active_guests={guests}")
    return not (missed or out_of_order or extra)


def live(machine, port):
    keys = sequence()
    with socket.create_connection(("127.0.0.1", int(port)), timeout=5) as link:
        link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        command("qvm", "sudo", machine,
                "/tmp/brl-baum -d /dev/ser2 >/tmp/brl-driver.log 2>&1 </dev/null &")
        command("qvm", "ssh", machine, "waitfor /dev/brl0 5", stdout=subprocess.DEVNULL)
        display = Display(link)
        loaded = measure(machine, display, keys, loaded=True)
        baseline = measure(machine, display, keys, loaded=False)
    print("PASS T9: all presses arrived in order" if loaded and baseline
          else "T9: press delivery differed from the sent sequence")
    return 0 if loaded and baseline else 1


if sys.argv[1:] == ["--self-test"]:
    assert score([1, 2, 3, 4], [1, 2, 3, 4]) == (4, 0, 0, 0)
    assert score([1, 2, 3, 4], [1, 3, 4]) == (3, 1, 0, 0)
    assert score([1, 2, 3, 4], [1, 3, 2, 4]) == (4, 0, 1, 0)
    assert score([1, 2, 3, 4], [1, 3, 3, 2]) == (4, 1, 1, 1)
    assert score([1, 2, 1, 3], [1, 1, 3]) == (3, 1, 0, 0)
    assert count_active("NAME STATE SSH\na active 22200\nb inactive 22210\nc active 22220\n") == 2
    keys = sequence()
    assert len(keys) == COUNT and len({code for _, _, code in keys[:48]}) == 48
    sender, receiver = socket.socketpair()
    with sender, receiver:
        send_keys(Display(sender), [(ROUTING_KEY, 27, 282), (DISPLAY_KEYS, 32, 4)], rate=1000)
        sender.shutdown(socket.SHUT_WR)
        with receiver.makefile("rb") as wire:
            assert wire.read() == b"\x1b\x27\x1b\x1b\x1b\x27\0\x1b\x24\x20\x1b\x24\0"
    print("PASS T9 host dry run: press packets, delivery counts and active guests")
else:
    sys.exit(live(*sys.argv[1:]))
PY
}

main_t9() {
    cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
    if [[ ${1:-} == --self-test && $# == 1 ]]; then
        run_t9 "$1"
        return
    fi
    if [[ ${1:-} == --check-build && $# == 1 ]]; then
        prepare
        build_owner
        return
    fi
    machine=${1:-}
    if [[ ! $machine =~ ^braille-console-g2-[0-9]+$ || $# != 1 ]]; then
        echo 'Usage: t9_keys_load.sh braille-console-g2-N' >&2
        return 2
    fi
    (
        prepare
        build_driver
        build_owner
        start_guest
        qvm put "$machine" "$work/brl-baum" "$work/brl-t9" /tmp/
        qvm ssh "$machine" chmod 755 /tmp/brl-baum /tmp/brl-t9
        run_t9 "$machine" "$port"
    ) 2>&1 | tee evidence/6-R/t9-keys-load.txt
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    main_t9 "$@"
fi
