# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Read the complete alarm rows from Rig B under load."""
from collections import deque
from contextlib import contextmanager
from math import ceil
import os
from pathlib import Path
import re
import select
import signal
import socket
from statistics import median
import subprocess
import sys
import time

from bridge import Decoder, DISPLAY, ROUTING_KEY, packet
from test_rigs import command, machine


GUEST_DIR = "/tmp/brl-t14"
SETUP = (
    f"cd {GUEST_DIR} && "
    "test ! -e /dev/brl0 && test \"$(secpol -Q)\" = \"policy id:0\" && "
    "secpolpush brl.policy.bin && "
    "on -d -S brl.policy.bin -T brl_driver ./brl-baum -P brl.policy.bin -p 24 "
    "</dev/null >driver.log 2>&1 && waitfor /dev/brl0 5 && "
    "on -d -S brl.policy.bin -T brl_alarm ./brlalert -b t14match -p 23 -n 2 "
    "</dev/null >alert.log 2>&1 && "
    "on -S brl.policy.bin -T default -u 65534:65534 ./t14-writer denied && "
    "on -S brl.policy.bin -T brl_owner -u 65534:65534 ./t14-writer denied"
)
DOTS = dict(zip("ALRM: 0123456789abcdefghijklmnopqrstuvwxyz",
                bytes.fromhex(
                    "41 47 57 4d 31 00 34 02 06 12 32 22 16 36 26 14 "
                    "01 03 09 19 11 0b 1b 13 0a 1a 05 07 0d "
                    "1d 15 0f 1f 17 0e 1e 25 27 3a 2d 3d 35")))
EVENTS = 200


def alarm_row(index):
    text = f"ALARM: pump {index:03d} check the water pressure now"
    return bytes(DOTS[char] for char in text[:40])


def shell_row(text):
    return bytes(DOTS[char] for char in text) + b"\xc0" + bytes(39 - len(text))


class Rig:
    def __init__(self, peer):
        self.peer = peer
        self.decoder = Decoder()
        self.rows = deque()

    def row(self, timeout):
        end = time.monotonic() + timeout
        while not self.rows:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("No complete display row arrived")
            self.peer.settimeout(remaining)
            data = self.peer.recv(4096)
            received = time.monotonic_ns()
            if not data:
                raise RuntimeError("Rig B connection closed")
            self.rows.extend((row, received) for code, row in self.decoder.feed(data)
                             if code == DISPLAY)
        return self.rows.popleft()

    def expect(self, expected, label, timeout=4):
        try:
            row, received = self.row(timeout)
        except TimeoutError as error:
            raise RuntimeError(f"{label} did not reach all 40 cells") from error
        if row != expected:
            raise RuntimeError(f"{label} expected {expected.hex()}, saw {row.hex()}")
        return received

    def seek(self, expected, label, timeout=5):
        end = time.monotonic() + timeout
        last = b""
        try:
            while time.monotonic() < end:
                last = self.row(end - time.monotonic())[0]
                if last == expected:
                    return
        except TimeoutError:
            pass
        raise RuntimeError(f"{label} expected {expected.hex()}, last row {last.hex() or 'none'}")

    def quiet(self, seconds, label):
        try:
            row, _ = self.row(seconds)
        except TimeoutError:
            return
        raise RuntimeError(f"{label} unexpectedly changed the cells to {row.hex()}")

    def dismiss(self):
        self.peer.sendall(packet(ROUTING_KEY, b"\x01") + packet(ROUTING_KEY, b"\0"))


@contextmanager
def stream(port, remote):
    # The qvm ssh command closes stdin. The test needs a live input stream.
    args = ["sshpass", "-p", "qnxuser", "ssh", "-T", "-q", "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null", "-p", str(port), "qnxuser@127.0.0.1", remote]
    process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    try:
        yield process
    finally:
        process.stdin.close()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        process.stdout.close()


def send(process, line):
    process.stdin.write(line.encode() + b"\n")


def receive(process, pattern, timeout=4):
    end = time.monotonic() + timeout
    line = bytearray()
    while time.monotonic() < end:
        if not select.select([process.stdout], [], [], max(0, end - time.monotonic()))[0]:
            break
        byte = os.read(process.stdout.fileno(), 1)
        if not byte:
            break
        if byte == b"\n":
            match = re.fullmatch(pattern, line.decode())
            if match:
                return tuple(map(int, match.groups()))
            raise RuntimeError(f"Expected {pattern}, got {line.decode(errors='replace')}")
        line.extend(byte)
    raise RuntimeError(f"Writer did not report {pattern}")


def clock_sample(writer):
    sent = time.monotonic_ns()
    send(writer, "clock")
    guest, = receive(writer, r"CLOCK (\d+)")
    return guest, sent, time.monotonic_ns()


def write_event(writer, mode, index):
    send(writer, f"{mode} {index}")
    start, = receive(writer, rf"WROTE {index} (\d+)")
    return start


def active_guests():
    return sum(fields[1:2] == ["active"]
               for fields in map(str.split, command("qvm", "list").splitlines()))


def check_without_policy(name, rig):
    command("qvm", "sudo", name, f"cd {GUEST_DIR} && "
            "test ! -e /dev/brl0 && test \"$(secpol -Q)\" = \"policy id:0\" && "
            "(./brl-baum -p 24 >fallback.log 2>&1 </dev/null & echo $! >fallback.pid) && "
            "waitfor /dev/brl0 5")
    if (command("qvm", "ssh", name, f"{GUEST_DIR}/t14-writer denied").strip() != "DENIED" or
            command("qvm", "sudo", name, f"{GUEST_DIR}/t14-writer allowed").strip() != "ALLOWED"):
        raise RuntimeError("Unexpected alarm access with no policy loaded")
    rig.expect(bytes(40), "Row restored after the root alarm release")
    command("qvm", "sudo", name, f"cd {GUEST_DIR} && kill $(cat fallback.pid) && "
            "for i in 1 2 3 4 5; do test ! -e /dev/brl0 && exit 0; sleep 1; done; exit 1")
    print("PASS only root can take and release the alarm with no policy loaded.")


def measure(writer, rig, before):
    samples, bracket_widths, causal_ceilings = [], [], []
    for index in range(1, EVENTS + 1):
        send(writer, f"e {index}")
        host_stop = rig.expect(alarm_row(index), f"Critical event {index}")
        guest_start, = receive(writer, rf"WROTE {index} (\d+)")
        after = clock_sample(writer)
        # The guest offset at each exchange lies between the send and receive times.
        # Interpolate the middle of those two brackets at the observed row arrival.
        def offset(mark):
            guest, sent, received = mark
            return guest - (sent + received) / 2

        span = after[1] - before[2]
        fraction = (host_stop - before[2]) / span
        estimate = host_stop + offset(before) + fraction * (offset(after) - offset(before))
        causal_ceiling = after[0] - guest_start
        samples.append(max(0, min(causal_ceiling, estimate - guest_start)))
        bracket_widths.append(max(before[2] - before[1], after[2] - after[1]))
        causal_ceilings.append(causal_ceiling)
        if index != EVENTS:
            rig.dismiss()
        restored = rig.expect(shell_row("shell ready"), f"Shell restored after event {index}")
        if index == EVENTS and restored - host_stop < 1_500_000_000:
            raise RuntimeError("The last alarm did not wait for its time limit")
        before = clock_sample(writer)
    return samples, bracket_widths, causal_ceilings


def report_times(samples, brackets, ceilings, guests_start, guests_end):
    print("Scope: our driver's path on QEMU. Time from our writer just before the log call "
          "to the 40th cell at Rig B. "
          "It covers our watcher, libbrl and driver path.")
    print("Clock. Guest log payload and writer reply carry the same start time. "
          "Rig B records arrival on the host clock. Guest clock replies on either side align the clocks.")
    print(f"Load. Driver 24, watcher 23, writer 22, shell 18, both pinned busy loops 10. "
          f"Active guests at start {guests_start}, at end {guests_end}.")
    p99 = sorted(samples)[ceil(len(samples) * 0.99) - 1]
    print(f"Estimated median {median(samples)/1e6:.3f} ms, 99th percentile {p99/1e6:.3f} ms, "
          f"worst {max(samples)/1e6:.3f} ms.")
    print(f"Largest clock reply bracket {max(brackets)/1e6:.3f} ms. "
          f"Worst causal ceiling {max(ceilings)/1e6:.3f} ms, including the guest clock sample after the row.")
    return p99


def verify(name, ssh_port, rig, bound):
    with stream(ssh_port, f"{GUEST_DIR}/t14-writer") as writer:
        receive(writer, r"READY")
        if command("qvm", "sudo", name, SETUP).splitlines().count("DENIED") != 2:
            raise RuntimeError("Expected alarm denial for the default and shell types")
        command("qvm", "sudo", name,
                f"cd {GUEST_DIR} && "
                "(ENV= on -p 18 -S brl.policy.bin -T brl_owner -u 65534:65534 "
                "./brlterm >shell.log 2>&1 <input &) && "
                "( (read trigger && on -p 22 slay -f brlalert) >close.log 2>&1 <close &)")
        with (stream(ssh_port, f"cat > {GUEST_DIR}/input") as shell,
              stream(ssh_port, f"cat > {GUEST_DIR}/close") as closer):
            send(shell, r"""stty -echo; while IFS= read -r line; do printf '\033[2J\033[H%s' "$line"; done""")
            send(shell, "shell ready")
            rig.seek(shell_row("shell ready"), "Initial shell row", timeout=12)
            rig.quiet(0.15, "Settled shell")
            write_event(writer, "e", 900)
            rig.expect(alarm_row(900), "Watcher startup alarm")
            rig.dismiss()
            rig.expect(shell_row("shell ready"), "Shell after watcher startup")
            write_event(writer, "i", 901)
            rig.quiet(0.3, "Low severity event")
            write_event(writer, "o", 902)
            rig.quiet(0.3, "Critical event from a different buffer set")
            guests_start = active_guests()
            send(writer, "load")
            receive(writer, r"LOAD 2 10 22")
            samples, brackets, ceilings = measure(writer, rig, clock_sample(writer))
            guests_end = active_guests()
            print(f"Rows {len(samples)}/{EVENTS} critical events showed on all 40 cells.")
            print("PASS severity, buffer set, permission, key dismissal and timed shell restore.")
            p99 = report_times(samples, brackets, ceilings, guests_start, guests_end)

            # Leave the alarm active while brlterm draws a different normal row.
            write_event(writer, "e", 903)
            rig.expect(alarm_row(903), "Shadow check alarm")
            send(shell, "shell updated")
            rig.quiet(0.3, "Shell write during an alarm")
            rig.dismiss()
            rig.expect(shell_row("shell updated"), "Latest shell row after alarm")
            rig.quiet(0.1, "Alarm key release")
            write_event(writer, "e", 904)
            shown = rig.expect(alarm_row(904), "Close check alarm")
            send(closer, "close")
            restored = rig.expect(shell_row("shell updated"), "Latest shell row after watcher close")
            if restored - shown >= 1_500_000_000:
                raise RuntimeError("Watcher close did not restore the shell before the time limit")
            send(writer, "stop")
            if writer.wait(timeout=5):
                raise RuntimeError("Writer did not exit cleanly")
    print("PASS shell writes stayed hidden during the alarm. Key dismissal and close restored the latest row.")
    if p99 >= bound * 1e6:
        raise RuntimeError(f"Alarm to all 40 cells at the 99th percentile must be under {bound:g} ms")
    print(f"PASS T14. All alarms displayed, no rejected rows, 99th percentile under {bound:g} ms.")


def main(name, directory, limit):
    work = Path(directory)
    with machine(name, "--cpus", "2", "--serial-link", "--qemu", "/usr/bin/qemu-system-x86_64"):
        info = command("qvm", "info", name)
        port = int(re.search(r"^serial_link_tcp=(\d+)\b", info, re.M)[1])
        ssh = int(re.search(r"^ssh_port=(\d+)\b", info, re.M)[1])
        command("qvm", "ssh", name,
                f"mkdir -m 0755 {GUEST_DIR} && mkfifo -m 600 {GUEST_DIR}/input {GUEST_DIR}/close")
        command("qvm", "put", name, *sorted(work.iterdir()), GUEST_DIR)
        command("qvm", "sudo", name, f"cd {GUEST_DIR} && "
                "chown 0 . brl-baum brlterm brlalert t14-writer brl.policy.bin && "
                "chmod go-w . brl-baum brlterm brlalert t14-writer brl.policy.bin")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=3) as peer:
                peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                rig = Rig(peer)
                check_without_policy(name, rig)
                verify(name, ssh, rig, float(limit))
        except (OSError, RuntimeError, subprocess.SubprocessError):
            print(command("qvm", "ssh", name, f"cd {GUEST_DIR} && ls -l input && cat *.log"),
                  file=sys.stderr, end="")
            raise


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        main(*sys.argv[1:])
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        detail = getattr(error, "stderr", None)
        sys.exit(f"FAIL T14. {detail.strip() if detail else error}")
