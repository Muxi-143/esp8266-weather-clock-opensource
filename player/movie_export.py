"""Local MP4 output. Preview and export share the same source and pixel conversion."""

import math
import os
import queue
import tempfile
import threading
import tkinter as tk
from contextlib import ExitStack
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from tkinter import filedialog, messagebox

from PIL import ImageOps


@dataclass(frozen=True)
class Options:
    source: Path
    fps: int
    fit: int
    level: int
    invert: bool
    dither: bool
    scale: int = 10
    audio: bool = False
    mint: bool = False


class Cancelled(Exception):
    pass


def _audio_packets(av, source, target, start, end, cancel):
    """Keep timing relative to the first video timestamp, including delayed audio."""
    if source.codec_context.name == 'aac':
        stream = target.add_stream_from_template(source)

        def packets():
            for packet in source.container.demux(source):
                if cancel.is_set():
                    raise Cancelled
                if packet.pts is None or packet.dts is None:
                    continue
                tb = Fraction(packet.time_base)
                offset = round(start / tb)
                packet.pts -= offset
                packet.dts -= offset
                if packet.pts * tb >= end:
                    break
                if (packet.pts + (packet.duration or 0)) * tb < 0:
                    continue
                packet.stream = stream
                yield packet
    else:
        stream = target.add_stream('aac', rate=48000)
        stream.codec_context.layout = 'stereo'
        stream.codec_context.bit_rate = 160000
        converter = av.AudioResampler(format='fltp', layout='stereo', rate=48000)

        def packets():
            offset = round(start * 48000)
            for frame in source.container.decode(source):
                if cancel.is_set():
                    raise Cancelled
                if frame.time is not None and frame.time >= float(start + end):
                    break
                for converted in converter.resample(frame):
                    if converted.pts is not None:
                        converted.pts -= offset
                        if converted.pts + converted.samples <= 0:
                            continue
                    yield from stream.encode(converted)
            for converted in converter.resample(None):
                if converted.pts is not None:
                    converted.pts -= offset
                yield from stream.encode(converted)
            yield from stream.encode(None)

    return packets()


def _video_frame(bitmap, scale, mint, convert):
    """Color and scale only once, from the 128x64 source into encoder planes."""
    import av
    from av.video.reformatter import Interpolation

    if mint:
        # Keep the palette at native size. Avoid creating a full-size RGB image.
        frame = av.VideoFrame.from_image(
            ImageOps.colorize(bitmap, '#080E13', '#D0FFEC')
        )
    else:
        frame = av.VideoFrame(128, 64, 'gray')
        frame.planes[0].update(bitmap.tobytes())
    return convert.reformat(
        frame,
        width=128 * scale,
        height=64 * scale,
        format='yuv420p',
        interpolation=Interpolation.POINT,
    )


def export_mp4(options, destination, media_type, pixels, cancel, progress):
    """Write to a sibling temporary file. Replace the destination only on success."""
    import av

    o = options
    dest = Path(destination)
    if dest.suffix.lower() != '.mp4':
        raise ValueError('请使用 .mp4 文件名')
    if dest.resolve() == o.source.resolve() or (
        dest.exists() and dest.samefile(o.source)
    ):
        raise ValueError('请选择其他文件名，不能覆盖原素材。')
    if cancel.is_set():
        raise Cancelled
    fd, name = tempfile.mkstemp(prefix='.oled-', suffix='.mp4', dir=dest.parent)
    os.close(fd)
    temp = Path(name)
    try:
        with ExitStack() as stack:
            media = media_type(o.source)
            stack.callback(media.close)
            duration = media.length or 5
            if not math.isfinite(duration) or duration < 0:
                raise ValueError('无法读取视频时长。')
            total = max(1, round(duration * o.fps))
            audio = None
            if o.audio:
                if media.video is None or not media.video.streams.audio:
                    raise ValueError('当前素材没有音轨，请取消勾选保留原声。')
                audio = stack.enter_context(
                    av.open(str(o.source), options={'protocol_whitelist': 'file'})
                )
            output = stack.enter_context(
                av.open(
                    str(temp), 'w', format='mp4', options={'movflags': '+faststart'}
                )
            )
            video = output.add_stream('libx264', rate=o.fps)
            video.codec_context.width = 128 * o.scale
            video.codec_context.height = 64 * o.scale
            video.codec_context.pix_fmt = 'yuv420p'
            video.codec_context.options = {
                'preset': 'superfast',
                'crf': '10',
                'tune': 'animation',
            }
            video.codec_context.thread_count = 3
            convert = av.video.reformatter.VideoReformatter()
            track = iter(())
            if audio is not None:
                start = (media.stream.start_time or 0) * Fraction(
                    media.stream.time_base
                )
                track = _audio_packets(
                    av,
                    audio.streams.audio[0],
                    output,
                    start,
                    Fraction(total, o.fps),
                    cancel,
                )
            packet = next(track, None)
            if o.audio and packet is None:
                raise ValueError('未读到音频数据，请尝试静音导出。')
            for i in range(total):
                if cancel.is_set():
                    raise Cancelled
                src = media.frame(i / o.fps)
                if src is None:
                    raise ValueError('无法读取视频画面。')
                bitmap = pixels(src, o.fit, o.level, o.invert, o.dither).convert('L')
                frame = _video_frame(bitmap, o.scale, o.mint, convert)
                frame.pts = i
                frame.time_base = Fraction(1, o.fps)
                for encoded in video.encode(frame):
                    output.mux(encoded)
                while packet is not None and (
                    packet.dts is None
                    or packet.dts * packet.time_base < (i + 1) / o.fps
                ):
                    output.mux(packet)
                    packet = next(track, None)
                if i % max(1, o.fps // 3) == 0:
                    progress(i + 1, total)
            for encoded in video.encode(None):
                output.mux(encoded)
            while packet is not None:
                if cancel.is_set():
                    raise Cancelled
                output.mux(packet)
                packet = next(track, None)
        if cancel.is_set():
            raise Cancelled
        with av.open(str(temp)) as check:
            if (
                check.streams.video[0].frames != total
                or bool(check.streams.audio) != o.audio
            ):
                raise ValueError('文件验证未通过，请重试。')
        os.replace(temp, dest)
        progress(total, total)
    finally:
        temp.unlink(missing_ok=True)


class ExportDialog:
    """Snapshot the current source and settings. The worker never touches Tk."""

    BG = '#192129'
    FG = '#F2F7F5'
    MUTED = '#A6B7C0'
    DARK = '#10151B'
    MINT = '#99F1CD'

    def __init__(self, app, media_type, pixels):
        self.app = app
        self.media_type = media_type
        self.pixels = pixels
        self.window = None
        self.running = False

    def show(self):
        if self.window is not None:
            self.window.deiconify()
            self.window.lift()
            return
        a = self.app
        f = a.scale
        w = self.window = tk.Toplevel(a.root)
        w.title('导出视频  ·  MP4')
        w.transient(a.root)
        w.resizable(False, False)
        w.configure(bg=self.BG)
        w.protocol('WM_DELETE_WINDOW', self.dismiss)
        w.bind('<Escape>', lambda e: self.dismiss())
        w.geometry(
            '%dx%d+%d+%d'
            % (
                f(492),
                f(403),
                max(0, a.root.winfo_rootx() + f(266)),
                max(0, a.root.winfo_rooty() + f(135)),
            )
        )
        w.grab_set()
        self.settings = (a.media.path, a.fps, a.fit, a.level, a.invert, a.dither)
        self.has_audio = a.media.video is not None and bool(a.media.video.streams.audio)
        self.size = tk.IntVar(w, 10)
        self.audio = tk.BooleanVar(w, False)
        self.mint = tk.BooleanVar(w, False)
        self.controls = []
        self.dest = None

        def label(x, y, text, size=14, color=None, bold=False):
            widget = tk.Label(
                w,
                text=text,
                bg=self.BG,
                fg=color or self.FG,
                font=('Microsoft YaHei UI', -f(size), 'bold' if bold else 'normal'),
                bd=0,
                anchor='w',
            )
            widget.place(x=f(x), y=f(y))
            return widget

        def button(x, y, width, text, command, main=False):
            bg = self.MINT if main else '#293742'
            fg = '#10251E' if main else self.FG
            widget = tk.Button(
                w,
                text=text,
                command=command,
                relief='flat',
                borderwidth=0,
                bg=bg,
                fg=fg,
                activebackground='#76D4B0',
                activeforeground='#10251E',
                font=('Microsoft YaHei UI', -f(15), 'bold' if main else 'normal'),
                cursor='hand2',
            )
            widget.place(x=f(x), y=f(y), width=f(width), height=f(43))
            return widget

        name = a.title if len(a.title) <= 24 else a.title[:21] + '…'
        label(24, 19, name, 18, bold=True)
        duration = round(a.media.length or 5)
        length = (
            f'{duration // 60:02d}:{duration % 60:02d}'
            if a.media.length
            else '静态图 5 秒'
        )
        fit = ('完整显示', '居中裁切', '拉伸铺满')[a.fit]
        label(
            24,
            55,
            f'{length}   ·   {a.fps} fps   ·   {fit}   ·   阈值 {a.level}'
            + ('   ·   反色' if a.invert else '')
            + ('   ·   抖动' if a.dither else ''),
            13,
            self.MUTED,
        )
        label(24, 100, '导出尺寸', 14, bold=True)
        for j, n in enumerate((1, 10, 15)):
            btn = tk.Radiobutton(
                w,
                variable=self.size,
                value=n,
                indicatoron=False,
                text=f'{128 * n} × {64 * n}',
                relief='flat',
                offrelief='flat',
                bd=0,
                selectcolor='#225745',
                fg=self.FG,
                bg='#293742',
                activebackground='#34715F',
                activeforeground=self.FG,
                font=('Consolas', -f(15), 'bold'),
                cursor='hand2',
            )
            btn.place(x=f(24 + j * 151), y=f(131), width=f(141), height=f(42))
            self.controls.append(btn)
        for x, var, name in [
            (23, self.mint, '使用预览的薄荷色'),
            (245, self.audio, '保留原声' if self.has_audio else '素材无音轨'),
        ]:
            btn = tk.Checkbutton(
                w,
                variable=var,
                text=name,
                fg=self.FG,
                bg=self.BG,
                disabledforeground=self.MUTED,
                activebackground=self.BG,
                activeforeground=self.FG,
                selectcolor=self.DARK,
                bd=0,
                font=('Microsoft YaHei UI', -f(14)),
                cursor='hand2',
            )
            btn.place(x=f(x), y=f(194))
            self.controls.append(btn)
        if not self.has_audio:
            self.controls[-1].config(state='disabled')
        self.status = label(24, 254, '导出完整素材一次，默认黑白静音。', 13, self.MUTED)
        self.status.place_configure(width=f(445))
        self.bar = tk.Canvas(w, bg=self.DARK, highlightthickness=0)
        self.bar.place(x=f(24), y=f(285), width=f(444), height=f(6))
        self.fill = self.bar.create_rectangle(0, 0, 0, f(6), fill=self.MINT, outline='')
        self.back = button(24, 332, 128, '返回', self.dismiss)
        self.go = button(164, 332, 304, '选择位置并导出', self.start, True)

    def start(self):
        o = Options(*self.settings, self.size.get(), self.audio.get(), self.mint.get())
        target = filedialog.asksaveasfilename(
            parent=self.window,
            title='保存处理后的视频',
            defaultextension='.mp4',
            filetypes=[('MP4 视频', '*.mp4')],
            initialfile=f'{o.source.stem}-OLED-{128 * o.scale}x{64 * o.scale}.mp4',
        )
        if not target:
            return
        self.dest = Path(target)
        self.running = True
        self.cancel = threading.Event()
        self.events = queue.Queue()
        for widget in self.controls:
            widget.config(state='disabled')
        self.back.config(text='取消导出')
        self.go.config(text='正在导出…', state='disabled')
        self.status.config(text='正在准备画面…')
        self.bar.coords(self.fill, 0, 0, 0, self.app.scale(6))
        self.window.grab_release()
        threading.Thread(target=self.work, args=(o,), daemon=False).start()
        self.window.after(80, self.poll)

    def work(self, options):
        try:
            export_mp4(
                options,
                self.dest,
                self.media_type,
                self.pixels,
                self.cancel,
                lambda n, total: self.events.put(('progress', n / total)),
            )
        except Cancelled:
            self.events.put(('cancelled', None))
        except Exception as e:
            self.events.put(('error', str(e)))
        else:
            self.events.put(('done', None))

    def poll(self):
        while not self.events.empty():
            event, value = self.events.get()
            if event == 'progress':
                self.bar.coords(
                    self.fill, 0, 0, self.app.scale(444 * value), self.app.scale(6)
                )
                if not self.cancel.is_set():
                    self.status.config(
                        text=f'正在导出  ·  {value:.0%}     可继续使用播放器'
                    )
                continue
            self.running = False
            self.back.config(text='关闭', state='normal')
            if event == 'done':
                name = self.dest.name
                self.status.config(
                    text='已保存  ·  '
                    + (name if len(name) < 29 else name[:23] + '….mp4'),
                    fg=self.MINT,
                )
                self.go.config(
                    text='打开所在文件夹', state='normal', command=self.reveal
                )
            else:
                self.status.config(
                    text='已取消，原文件保持不变。'
                    if event == 'cancelled'
                    else '导出失败，请检查素材和保存位置。'
                )
                self.go.config(text='重新选择位置并导出', state='normal')
                for widget in self.controls:
                    widget.config(state='normal')
                if not self.has_audio:
                    self.controls[-1].config(state='disabled')
                if event == 'error':
                    messagebox.showerror(
                        '视频导出失败', value[:450], parent=self.window
                    )
            return
        self.window.after(80, self.poll)

    def reveal(self):
        if os.name == 'nt':
            os.startfile(self.dest.parent)
        else:
            import webbrowser

            webbrowser.open(self.dest.parent.as_uri())

    def dismiss(self):
        if self.running:
            self.cancel.set()
            self.back.config(state='disabled')
            self.status.config(text='正在取消导出…')
            return
        self.window.destroy()
        self.window = None

    def can_close(self):
        if not self.running:
            return True
        self.show()
        messagebox.showinfo(
            '正在导出',
            '请等导出完成，或点「取消导出」后再关闭播放器。',
            parent=self.window,
        )
        return False
