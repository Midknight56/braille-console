# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
import socket
import unittest

import bridge


class Profiles(unittest.TestCase):
    def tearDown(self):
        bridge.use_cells(40)

    def test_80_cell_display_uses_the_baum_row_command(self):
        bridge.use_cells(80)
        row80 = bytes(range(80))
        stream = bridge.packet(0x01, row80) * 2
        decoder = bridge.Decoder()
        rows = [frame for byte in stream for frame in decoder.feed(bytes([byte]))]
        self.assertEqual(rows, [(0x01, row80), (0x01, row80)])
        self.assertEqual(bridge.REPLIES[0x84][:12], b"Baum Vario80")

    def test_routing_follows_last_row(self):
        link = bridge.SerialLink(0)
        peer, serial = socket.socketpair()
        with peer, serial:
            self.check_routing(link, peer, serial)

    def check_routing(self, link, peer, serial):
        link.peer = peer
        with self.assertRaises(ValueError):
            link.press(bridge.ROUTING_KEY, 41)
        bridge.use_cells(80)
        serial.sendall(bridge.packet(0x01, bytes(range(80))))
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
