# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
import socket
import unittest

import bridge


class Profiles(unittest.TestCase):
    def test_framed_widths(self):
        row40 = bytes(range(40))
        row80 = bytes(range(80))
        stream = bridge.packet(0x01, row40) + bridge.packet(0xF0, row80)
        stream += bridge.packet(0x01, row40)
        decoder = bridge.Decoder()
        rows = [frame for byte in stream for frame in decoder.feed(bytes([byte]))]
        self.assertEqual(rows, [(0x01, row40), (0xF0, row80), (0x01, row40)])

    def test_routing_follows_last_row(self):
        link = bridge.SerialLink(0)
        peer, serial = socket.socketpair()
        with peer, serial:
            self.check_routing(link, peer, serial)

    def check_routing(self, link, peer, serial):
        link.peer = peer
        with self.assertRaises(ValueError):
            link.press(bridge.ROUTING_KEY, 41)
        serial.sendall(bridge.packet(0xF0, bytes(range(80))))
        serial.shutdown(socket.SHUT_WR)
        link.read(peer)
        self.assertEqual(link.snapshot()["cells"], list(range(80)))
        with self.assertRaises(ValueError):
            link.press(bridge.ROUTING_KEY, 81)
        self.assertTrue(link.press(bridge.ROUTING_KEY, 80))
        serial.settimeout(1)
        self.assertEqual(serial.recv(6, socket.MSG_WAITALL), b"\x1b\x27P\x1b\x27\0")


if __name__ == "__main__":
    unittest.main()
