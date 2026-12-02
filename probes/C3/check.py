import socket
import subprocess
import sys


IDENTITY = b"\x1b\x84Baum Vario40\x00\x00\x00\x00"
CELLS = bytes(range(38)) + b"\x80\xff"


def expect(label, actual, expected):
    print(f"{label} ({len(actual)} bytes): {actual.hex(' ').upper()}")
    if actual != expected:
        raise ValueError(f"{label} did not match the test bytes")


def check(machine, port, guest):
    with socket.create_connection(("127.0.0.1", int(port)), timeout=15) as link:
        with link.makefile("rb") as wire, subprocess.Popen(
            ["qvm", "ssh", machine, guest], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True,
        ) as peer:
            try:
                expect("Host read identity request", wire.read(2), b"\x1b\x84")
                link.sendall(IDENTITY)
                print(f"Host sent identity ({len(IDENTITY)} bytes): {IDENTITY.hex(' ').upper()}")
                expected_wire = b"\x1b\x01" + CELLS.replace(b"\x1b", b"\x1b\x1b")
                frame = wire.read(len(expected_wire))
                expect("Host read display packet", frame, expected_wire)
                expect("Host read display dots", frame[2:].replace(b"\x1b\x1b", b"\x1b"), CELLS)
            finally:
                try:
                    output, _ = peer.communicate(timeout=15)
                except subprocess.TimeoutExpired:
                    peer.kill()
                    raise
                print(output, end="")
            identity_line = f"Guest read identity ({len(IDENTITY)} bytes): {IDENTITY.hex(' ').upper()}"
            if peer.returncode or identity_line not in output.splitlines():
                raise ValueError("Guest identity check did not pass")
    print("C3 PASS")


if __name__ == "__main__":
    try:
        check(*sys.argv[1:])
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        sys.exit(f"C3 FAIL: {error}")
