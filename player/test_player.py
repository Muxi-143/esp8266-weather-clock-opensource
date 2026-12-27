"""Offline regression tests. No physical clock or network is required."""

import struct
import unittest
from unittest.mock import Mock

from desktop import BUILT, Media, pixels
from PIL import Image
from transport import Clock, resolve


class EncodingTests(unittest.TestCase):
    def test_msb_first(self):
        im = Image.new('L', (128, 64))
        im.putpixel((0, 0), 255)
        im.putpixel((9, 0), 128)
        im.putpixel((127, 63), 255)
        self.assertEqual(pixels(im).tobytes(), b'\x80\x40' + bytes(1021) + b'\x01')

    def test_fit_invert_and_dither(self):
        im = Image.new('L', (64, 64), 255)
        self.assertEqual(pixels(im).getbbox(), (32, 0, 96, 64))
        self.assertIsNone(pixels(im, 1, invert=True).getbbox())
        for level in [1, 128, 254]:
            self.assertEqual(len(pixels(im, 2, level, dither=True).tobytes()), 1024)

    def test_samples(self):
        for path in BUILT:
            asset = Media(path)
            try:
                for t in (0, 0.4, asset.length, 0):
                    self.assertEqual(pixels(asset.frame(t)).size, (128, 64))
            finally:
                asset.close()


class ProtocolTests(unittest.TestCase):
    def device(self, version=2):
        c = Clock()
        c.protocol = version
        c.request = Mock(return_value=b'1234')
        c.sock = Mock()
        c.sock.recv.side_effect = lambda size: c.sock.send.call_args.args[0][:8]
        return c

    def test_reject_non_lan(self):
        self.assertEqual(resolve('192.168.1.2'), '192.168.1.2')
        for text in [
            'example.org',
            '127.0.0.1',
            '::1',
            '0.0.0.0',
            'https://example.org',
            '203.0.113.1',
        ]:
            with self.assertRaises(ValueError):
                resolve(text)

    def test_bad_size(self):
        c = self.device()
        with self.assertRaises(ValueError):
            c.send(bytes(999))
        c.sock.send.assert_not_called()

    def test_flags_sequence_and_stop(self):
        c = self.device()
        for seq, camera in enumerate([False, True, False], 1):
            c.camera = camera
            c.send(bytes(1024))
            self.assertEqual(
                c.sock.send.call_args.args[0],
                struct.pack('<II', 1234, seq | (camera << 31)) + bytes(1024),
            )
        c.stop()
        self.assertEqual(c.session, 0)
        self.assertEqual(c.sock.send.call_args.args[0], struct.pack('<II', 1234, 4))
        c.request.assert_called_once_with('/api/player', b'mode=mono1')

    def test_legacy_clock_and_stale_ack(self):
        c = self.device(1)
        c.camera = True
        head = struct.pack('<II', 1234, 1)
        c.sock.recv.side_effect = [b'old', head]
        c.send(bytes(1024))
        self.assertEqual(c.sock.send.call_args.args[0][:8], head)
        self.assertEqual(c.sock.recv.call_count, 2)

    def test_stop_without_reply(self):
        c = self.device()
        c.send(bytes(1024))
        c.sock.recv.side_effect = TimeoutError()
        c.stop()
        self.assertEqual(c.session, 0)


if __name__ == '__main__':
    unittest.main()
