"""Monochrome drawing and coalesced transmission. No Tk window or device needed."""

import unittest
from unittest.mock import Mock

from doodle import Board, Drawing
from PIL import Image, ImageOps


class DrawingTests(unittest.TestCase):
    def setUp(self):
        self.d = Drawing()

    def stroke(self, tool, start, end, size=1):
        self.d.begin(start, tool, size)
        self.d.extend(end)
        self.d.finish()

    def test_frame_layout_and_clipping(self):
        self.stroke('画笔', (0, 0), (0, 0))
        self.stroke('画笔', (127, 63), (127, 63))
        self.assertEqual(
            self.d.image.tobytes(), bytes([128]) + bytes(1022) + bytes([1])
        )
        self.stroke('橡皮', (0, 0), (0, 0), 5)
        self.assertEqual(self.d.image.getbbox(), (127, 63, 128, 64))

    def test_fast_stroke_undo_redo(self):
        self.stroke('画笔', (0, 17), (127, 17))
        line = self.d.image.tobytes()
        self.assertEqual(line[17 * 16 : 18 * 16], bytes([255]) * 16)
        self.d.undo()
        self.assertIsNone(self.d.image.getbbox())
        self.d.undo(redo=True)
        self.assertEqual(line, self.d.image.tobytes())
        self.d.undo()
        self.stroke('画笔', (2, 2), (2, 2), 3)
        self.assertFalse(self.d.future)
        self.assertEqual(self.d.image.getbbox(), (1, 1, 4, 4))

    def test_moving_line_preview_leaves_no_trace(self):
        self.d.begin((3, 3), '直线', 1)
        self.d.extend((127, 63))
        self.d.extend((3, 10))
        self.d.finish()
        self.assertEqual(self.d.image.getbbox(), (3, 3, 4, 11))
        self.assertEqual(len(self.d.history), 1)

    def test_rectangle_and_contained_fill(self):
        self.stroke('矩形', (31, 27), (7, 5))
        self.stroke('填充', (12, 12), (0, 0))
        self.assertFalse(self.d.image.getpixel((3, 3)))
        self.assertEqual(
            int.from_bytes(self.d.image.tobytes(), 'big').bit_count(), 25 * 23
        )
        self.d.undo()
        self.assertFalse(self.d.image.getpixel((12, 12)))
        self.assertTrue(self.d.image.getpixel((7, 5)))

    def test_import_clear_and_invert_are_undoable(self):
        self.d.replace(Image.new('1', (128, 64), 255))
        self.d.replace(ImageOps.invert(self.d.image))
        self.assertFalse(self.d.image.getbbox())
        self.d.undo()
        self.assertEqual(self.d.image.tobytes(), bytes([255]) * 1024)
        self.d.replace(Image.new('1', (128, 64)))
        self.d.undo()
        self.assertTrue(self.d.image.getbbox())
        with self.assertRaises(ValueError):
            self.d.replace(Image.new('L', (128, 64)))

    def test_only_latest_changes_and_heartbeat(self):
        app = Mock()
        b = Board(app)
        app.link.sending = False
        b.send_if_due(1)
        app.link.sending = True
        b.drawing.begin((0, 0), '画笔', 1)
        b.send_if_due(1.2)
        b.drawing.extend((7, 0))
        app.link.sending = False
        b.send_if_due(1.3)
        b.send_if_due(1.5)
        self.assertEqual(app.link.send.call_count, 2)
        app.link.send.assert_called_with(bytes([255]) + bytes(1023))
        b.send_if_due(2)
        self.assertEqual(app.link.send.call_count, 3)


if __name__ == '__main__':
    unittest.main()
