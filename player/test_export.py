"""End-to-end MP4 tests with a generated moving bar and silent audio."""

import tempfile
import threading
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import Mock

import av
from desktop import BUILT, Media, pixels
from movie_export import Cancelled, Options, _video_frame, export_mp4
from PIL import Image, ImageDraw


def fixture(path, codec):
    with av.open(str(path), 'w') as f:
        video = f.add_stream('libx264', rate=20)
        video.codec_context.width, video.codec_context.height = 160, 120
        video.codec_context.pix_fmt = 'yuv420p'
        audio = f.add_stream(codec, rate=48000)
        audio.codec_context.layout = 'stereo'
        for i in range(40):
            im = Image.new('RGB', (160, 120), 'black')
            ImageDraw.Draw(im).rectangle((3 * i, 15, 3 * i + 18, 100), fill='white')
            vf = av.VideoFrame.from_image(im)
            vf.pts = i
            vf.time_base = Fraction(1, 20)
            for pkt in video.encode(vf):
                f.mux(pkt)
            af = av.AudioFrame(format='s16', layout='stereo', samples=2400)
            af.sample_rate = 48000
            af.pts = i * 2400
            af.time_base = Fraction(1, 48000)
            for plane in af.planes:
                plane.update(bytes(plane.buffer_size))
            for pkt in audio.encode(af):
                f.mux(pkt)
        for stream in (video, audio):
            for pkt in stream.encode(None):
                f.mux(pkt)


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder / '导出.mp4'
        self.cancel = threading.Event()
        self.progress = Mock()

    def run_export(self, source, **kwargs):
        settings = Options(source, 10, 1, 111, True, False, **kwargs)
        export_mp4(settings, self.path, Media, pixels, self.cancel, self.progress)

    def test_aac_and_default_mute(self):
        source = self.folder / '素材.mp4'
        fixture(source, 'aac')
        for sound in [False, True]:
            self.run_export(source, scale=1, audio=sound)
            with av.open(str(self.path)) as movie:
                self.assertEqual(len(movie.streams.audio), int(sound))
                stream = movie.streams.video[0]
                self.assertEqual(stream.frames, 20)
                self.assertEqual(stream.average_rate, 10)
                self.assertEqual(
                    (stream.codec_context.width, stream.codec_context.height), (128, 64)
                )
                expected = Media(source)
                try:
                    for i, fr in enumerate(movie.decode(stream)):
                        ref = pixels(expected.frame(i / 10), 1, 111, True, False)
                        actual = (
                            fr.to_image()
                            .convert('L')
                            .point([0] * 128 + [255] * 128, '1')
                        )
                        self.assertEqual(actual.tobytes(), ref.tobytes())
                finally:
                    expected.close()
            if sound:
                with av.open(str(self.path)) as movie:
                    self.assertAlmostEqual(
                        sum(a.samples / a.sample_rate for a in movie.decode(audio=0)),
                        2,
                        delta=0.06,
                    )

    def test_non_aac_to_aac(self):
        source = self.folder / 'input.mkv'
        fixture(source, 'pcm_s16le')
        self.run_export(source, scale=1, audio=True)
        with av.open(str(self.path)) as movie:
            self.assertEqual(movie.streams.audio[0].codec_context.name, 'aac')
            self.assertAlmostEqual(
                sum(a.samples / a.sample_rate for a in movie.decode(audio=0)),
                2,
                delta=0.06,
            )

    def test_animation_and_integer_scaling(self):
        self.run_export(BUILT[1], mint=True)
        with av.open(str(self.path)) as movie:
            self.assertFalse(movie.streams.audio)
            stream = movie.streams.video[0]
            self.assertEqual(stream.frames, 15)
            self.assertEqual(next(movie.decode(stream)).to_image().size, (1280, 640))
        self.progress.assert_called_with(15, 15)

    def test_pixel_boundaries_and_palette(self):
        bitmap = Image.new('L', (128, 64))
        bitmap.putdata([255 * ((x + y) % 2) for y in range(64) for x in range(128)])
        for scale in (1, 10, 15):
            for mint in (False, True):
                with self.subTest(scale=scale, mint=mint):
                    convert = av.video.reformatter.VideoReformatter()
                    frame = _video_frame(bitmap, scale, mint, convert)
                    self.assertEqual(frame.format.name, 'yuv420p')
                    rgb = frame.to_image()
                    expected = bitmap.resize(
                        (128 * scale, 64 * scale), Image.Resampling.NEAREST
                    )
                    actual = rgb.convert('L').point([0] * 128 + [255] * 128)
                    self.assertEqual(actual.tobytes(), expected.tobytes())
                    if scale > 1:
                        white = rgb.getpixel((scale + scale // 2, scale // 2))
                        target = (208, 255, 236) if mint else (255, 255, 255)
                        for value, channel in zip(white, target):
                            self.assertAlmostEqual(value, channel, delta=4)

    def test_abort_preserves_old_file(self):
        self.path.write_bytes(b'original')
        self.progress.side_effect = lambda i, n: self.cancel.set()
        with self.assertRaises(Cancelled):
            self.run_export(BUILT[1], scale=1)
        self.assertEqual(self.path.read_bytes(), b'original')
        self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_reject_source_overwrite(self):
        self.path.write_bytes(b'original')
        with self.assertRaises(ValueError):
            self.run_export(self.path)
        self.assertEqual(self.path.read_bytes(), b'original')


if __name__ == '__main__':
    unittest.main()
