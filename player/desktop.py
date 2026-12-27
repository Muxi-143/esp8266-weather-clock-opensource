# -*- coding: utf-8 -*-
import bisect
import ctypes
import os
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

from PIL import Image, ImageOps, ImageSequence, ImageTk

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
from transport import Clock
from doodle import Board
from movie_export import ExportDialog

ASSETS = ROOT / 'samples'
BUILT = [ASSETS / 'moon.png', ASSETS / 'horse.gif', ASSETS / 'earth.gif']
TITLES = ['山间月色', '奔马', '旋转地球']
BG = '#10151B'
PANEL = '#192129'
LITE = '#26333D'
MINT = '#99F1CD'
FG = '#F2F7F5'
MUTED = '#A6B7C0'
INK = '#0C2522'
DARK = '#080E13'


def fmt(t):
    return '%02d:%02d' % (int(t) // 60, int(t) % 60)


class Media:
    def __init__(self, path):
        self.path = Path(path)
        self.video = self.raw = None
        self.index = -1
        self.length = 0
        ext = self.path.suffix.lower()
        if ext in ['.gif', '.png', '.webp', '.bmp', '.jpg', '.jpeg', '.tif', '.tiff']:
            self.im = Image.open(path)
            if self.im.width * self.im.height > 50000000:
                raise ValueError('图片过大')
            self.times = []
            if getattr(self.im, 'is_animated', False):
                for fr in ImageSequence.Iterator(self.im):
                    self.length += max(20, fr.info.get('duration', 100) or 100) / 1000
                    self.times.append(self.length)
                self.im.seek(0)
        else:
            import av

            self.video = av.open(str(self.path), options={'protocol_whitelist': 'file'})
            self.stream = self.video.streams.video[0]
            self.origin = float((self.stream.start_time or 0) * self.stream.time_base)
            self.stream.codec_context.thread_type = 'AUTO'
            self.length = (
                float(self.stream.duration * self.stream.time_base)
                if self.stream.duration
                else (self.video.duration or 0) / 1e6
            )
            if not self.length:
                raise ValueError('无法识别视频长度')
            self.decoder = self.video.decode(self.stream)
            self.playhead = -1

    def frame(self, t):
        t = max(0, min(t, max(0, self.length - 0.001)))
        if self.video:
            n = int(t * 1000)
            if t < self.playhead - 0.12 or t > self.playhead + 1.3:
                self.video.seek(int((t + self.origin) * 1000000), backward=True)
                self.decoder = self.video.decode(self.stream)
                self.playhead = -1
            if self.playhead < t:
                chosen = None
                for a in self.decoder:
                    chosen = a
                    self.playhead = float(a.time or 0) - self.origin
                    if self.playhead >= t - 0.008:
                        break
                if chosen is not None:
                    w, h = chosen.width, chosen.height
                    scale = min(1, 512 / max(w, h))
                    self.raw = (
                        chosen.reformat(
                            width=max(1, int(scale * w)),
                            height=max(1, int(scale * h)),
                            format='rgb24',
                        )
                        .to_image()
                        .convert('L')
                    )
        else:
            n = bisect.bisect_right(self.times, t)
            if n != self.index:
                self.im.seek(n)
                self.raw = ImageOps.exif_transpose(self.im.convert('RGBA'))
                bg = Image.new('RGB', self.raw.size, 'black')
                bg.paste(self.raw, mask=self.raw.getchannel('A'))
                bg.thumbnail((640, 480))
                self.raw = bg.convert('L')
        self.index = n
        return self.raw

    def close(self):
        for x in (self.video, getattr(self, 'im', None)):
            if x is not None:
                x.close()


def pixels(frame, fit=0, level=128, invert=False, dither=False):
    if fit == 0:
        im = ImageOps.pad(frame, (128, 64), color=0)
    elif fit == 1:
        im = ImageOps.fit(frame, (128, 64))
    else:
        im = frame.resize((128, 64))
    if invert:
        im = ImageOps.invert(im)
    return (
        im.point(
            [
                round(128 * k / level)
                if k < level
                else round(128 + 127 * (k - level) / (255 - level))
                for k in range(256)
            ]
        ).convert('1')
        if dither
        else im.point([255 if i >= level else 0 for i in range(256)], '1')
    )


class Link:
    def __init__(self):
        self.q = queue.Queue()
        self.events = queue.Queue()
        self.generation = 0
        self.sending = False
        self.device = Clock()
        self.last_ok = 0
        threading.Thread(target=self.run, daemon=True).start()

    def send(self, data):
        if not self.sending:
            self.sending = True
            self.q.put(('frame', self.generation, data))

    def stop(self):
        self.generation += 1
        self.q.put(('stop', 0, None))

    def run(self):
        previous = None
        while True:
            try:
                action, g, data = self.q.get(timeout=0.75)
            except queue.Empty:
                if (
                    previous
                    and previous[0] == self.generation
                    and time.monotonic() - previous[2] < 6
                ):
                    try:
                        self.device.send(previous[1])
                        self.last_ok = time.monotonic()
                    except OSError:
                        pass
                continue
            try:
                if action == 'connect':
                    info = self.device.connect(data)
                    self.events.put(('connected', info))
                elif action == 'stop':
                    self.device.stop()
                elif action == 'frame' and g == self.generation:
                    previous = (g, data, time.monotonic())
                    if self.device.session and time.monotonic() - self.last_ok > 2.75:
                        self.device.session = 0
                    ack = self.device.send(data)
                    self.last_ok = time.monotonic()
                    if g == self.generation:
                        self.events.put(('ack', ack))
            except Exception:
                if action == 'connect':
                    self.events.put(('offline', None))
                if action == 'frame' and g == self.generation:
                    self.events.put(('miss', None))
            finally:
                if action == 'frame':
                    self.sending = False
                self.q.task_done()


class Player:
    W = 1024
    H = 706

    def __init__(self, root):
        self.root = root
        w, h = root.winfo_screenwidth(), root.winfo_screenheight()
        self.s = min(
            root.winfo_fpixels('1i') / 96, (w - 40) / self.W, (h - 106) / self.H
        )
        self.scale = lambda x: round(x * self.s)
        root.geometry(
            '%dx%d+%d+%d'
            % (
                self.scale(self.W),
                self.scale(self.H),
                (w - self.scale(self.W)) // 2,
                max(10, (h - self.scale(self.H) - 50) // 2),
            )
        )
        root.title('点阵放映室  ·  OLED Player')
        if os.name == 'nt':
            root.iconbitmap(str(ROOT / 'player.ico'))
        root.resizable(False, False)
        self.canvas = tk.Canvas(root, bg=BG, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Button-1>', self.click)
        self.canvas.bind('<B1-Motion>', self.drag)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        self.canvas.bind('<Motion>', self.hover)
        root.bind('<Escape>', lambda e: self.stop())
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.buttons = []
        self.thumbs = []
        self.media = None
        self.pos = 0
        self.playing = self.casting = self.paused = False
        self.online = self.oled = False
        self.camera = False
        self.supports_camera = False
        self.address = 'tj56654-clock.local'
        self.state = '正在连接'
        self.metrics = ''
        self.note = ''
        self.link = Link()
        self.errors = 0
        self.dragging = ''
        self.fps = 15
        self.fit = 0
        self.preview = None
        self.row = -1
        self.nexttime = 0
        self.retry = 0
        for i, p in enumerate(BUILT):
            m = Media(p)
            img = pixels(
                m.frame([6.5, 0.3, 1.1][i]), 0, [128, 120, 90][i], False, i == 2
            )
            self.thumbs.append(self.photo(img, 86, 43))
            m.close()
        self.export = ExportDialog(self, Media, pixels)
        self.board = Board(self)
        root.bind(
            '<space>',
            lambda e: (
                self.board.toggle()
                if self.board.active
                else (self.pause() if self.playing else self.start(False))
            ),
        )
        self.load(0)
        self.connect()
        root.after(20, self.tick)

    def photo(self, img, w, h):
        out = ImageOps.colorize(img.convert('L'), DARK, '#D0FFEC')
        return ImageTk.PhotoImage(
            out.resize((self.scale(w), self.scale(h)), Image.Resampling.NEAREST)
        )

    def box(self, x, y, w, h, fill, r=12):
        f = self.scale
        if not r:
            return self.canvas.create_rectangle(
                f(x), f(y), f(x + w), f(y + h), fill=fill, outline=''
            )
        p = [
            x + r,
            y,
            x + w - r,
            y,
            x + w,
            y,
            x + w,
            y + r,
            x + w,
            y + h - r,
            x + w,
            y + h,
            x + w - r,
            y + h,
            x + r,
            y + h,
            x,
            y + h,
            x,
            y + h - r,
            x,
            y + r,
            x,
            y,
        ]
        self.canvas.create_polygon(
            [f(v) for v in p], smooth=True, fill=fill, outline='', splinesteps=16
        )

    def text(self, x, y, string, size=14, col=FG, bold=False, anchor='w', mono=False):
        return self.canvas.create_text(
            self.scale(x),
            self.scale(y),
            text=string,
            anchor=anchor,
            fill=col,
            font=(
                'Consolas' if mono else 'Microsoft YaHei UI',
                -self.scale(size),
                'bold' if bold else 'normal',
            ),
        )

    def hot(self, x, y, w, h, fn):
        self.buttons.append((x, y, x + w, y + h, fn))

    def button(self, x, y, w, h, string, fn, style=0, size=14):
        bg, col = [(LITE, FG), (MINT, INK), ('#214139', MINT), ('#222C36', '#768790')][
            style
        ]
        self.box(x, y, w, h, bg, 9)
        self.text(x + w / 2, y + h / 2, string, size, col, style == 1, 'center')
        if fn:
            self.hot(x, y, w, h, fn)

    def redraw(self):
        c = self.canvas
        c.delete('all')
        self.buttons = []
        self.box(24, 20, 43, 43, MINT, 12)
        self.box(31, 30, 29, 21, INK, 5)
        self.text(46, 40, '▶', 13, MINT, True, 'center')
        self.text(80, 33, '点阵放映室', 22, FG, True)
        self.text(81, 57, 'TJ-56   /   OLED PLAYER', 12, MUTED, False, 'w', True)
        self.text(
            713, 32, '●  ' + self.state, 14, MINT if self.oled else '#F4C584', True
        )
        self.text(713, 55, self.address[:20], 12, MUTED, False, 'w', True)
        self.button(866, 23, 63, 37, '连接', self.setup)
        self.button(
            938,
            23,
            62,
            37,
            '设置',
            (lambda: webbrowser.open('http://' + self.address + '/config'))
            if self.online
            else self.setup,
        )
        self.button(
            332,
            22,
            126,
            41,
            '素材播放',
            self.board.switch if self.board.active else None,
            0 if self.board.active else 2,
            15,
        )
        self.button(
            468,
            22,
            136,
            41,
            '像素涂鸦',
            None if self.board.active else self.board.switch,
            2 if self.board.active else 0,
            15,
        )
        if self.board.active:
            self.board.draw()
            return
        self.box(24, 85, 262, 596, PANEL, 16)
        self.text(43, 114, '本地素材', 17, FG, True)
        self.text(263, 114, '03', 14, MUTED, False, 'e', True)
        for i, title in enumerate(TITLES):
            y = 143 + i * 82
            self.box(37, y, 236, 72, '#214139' if self.row == i else '#202B34', 10)
            c.create_image(
                self.scale(48), self.scale(y + 14), image=self.thumbs[i], anchor='nw'
            )
            self.text(146, y + 24, title, 15, MINT if self.row == i else FG, True)
            self.text(
                146,
                y + 48,
                ['128×64 · PNG', '01.5 s  ·  GIF', '04.0 s  ·  GIF'][i],
                12,
                MUTED,
                False,
                'w',
                True,
            )
            self.hot(37, y, 236, 72, lambda i=i: self.load(i))
        self.button(38, 396, 234, 43, '＋  打开图片或视频', self.choose, 0, 15)
        self.button(
            38,
            449,
            234,
            34,
            ('✓  ' if self.camera else '') + '拍摄模式  ·  实验性',
            self.toggle_camera,
            2 if self.camera else 0,
            13,
        )
        self.box(43, 492, 224, 1, '#33404A', 0)
        self.text(44, 521, '投送帧率', 14, FG, True)
        for j, n in enumerate([5, 8, 10, 15]):
            self.button(
                42 + 58 * j,
                544,
                52,
                34,
                str(n),
                lambda n=n: self.setopt('fps', n),
                2 if n == self.fps else 0,
            )
        self.button(38, 596, 234, 44, '导出视频  ·  MP4', self.export.show, 2, 15)
        self.text(155, 660, '空格 预览 / 暂停    Esc 停止', 12, MUTED, False, 'center')
        self.box(303, 85, 697, 596, PANEL, 16)
        self.text(325, 114, self.title[:28], 17, FG, True)
        self.text(978, 114, '128 × 64    /    1 BIT', 13, MUTED, False, 'e', True)
        self.box(325, 141, 653, 306, DARK, 11)
        self.screen = c.create_image(
            self.scale(651.5), self.scale(294), anchor='center'
        )
        self.clockText = self.text(326, 470, '00:00', 14, MUTED, False, 'w', True)
        self.text(978, 470, fmt(self.media.length), 14, MUTED, False, 'e', True)
        self.box(379, 468, 545, 4, '#45525D', 0)
        self.hot(372, 456, 562, 28, 'seek')
        self.button(
            325,
            495,
            131,
            46,
            ('继续' if self.paused else '暂停') if self.playing else '本机预览',
            self.pause if self.playing else lambda: self.start(False),
        )
        self.button(
            466,
            495,
            242,
            46,
            '正在投送' if self.casting else '▶   投到时钟',
            None if self.casting else lambda: self.start(True),
            2 if self.casting else 1,
            16,
        )
        self.button(
            718,
            495,
            141,
            46,
            '■   恢复时钟',
            self.stop if self.playing else None,
            0 if self.playing else 3,
        )
        self.button(
            869,
            495,
            109,
            46,
            ('✓  ' if self.loop else '') + '循环',
            lambda: self.setopt('loop', not self.loop),
            2 if self.loop else 0,
        )
        self.box(325, 559, 653, 1, '#33404A', 0)
        self.text(325, 588, '黑白阈值', 14)
        self.box(403, 586, 149, 4, '#45525D', 0)
        self.hot(396, 572, 164, 34, 'threshold')
        self.button(
            616,
            571,
            127,
            36,
            ['完整显示  ›', '裁切铺满  ›', '拉伸铺满  ›'][self.fit],
            lambda: self.setopt('fit', (self.fit + 1) % 3),
        )
        self.button(
            752,
            571,
            93,
            36,
            ('✓ ' if self.invert else '') + '反色',
            lambda: self.setopt('invert', not self.invert),
            2 if self.invert else 0,
        )
        self.button(
            854,
            571,
            124,
            36,
            ('✓ ' if self.dither else '') + '灰阶抖动',
            lambda: self.setopt('dither', not self.dither),
            2 if self.dither else 0,
        )
        self.info = self.text(325, 646, self.note, 13, MUTED)
        self.rate = self.text(976, 646, self.metrics, 14, MINT, False, 'e', True)
        self.render()

    def render(self):
        c = self.canvas
        f = self.scale
        t = self.pos
        src = self.media.frame(t)
        self.image = pixels(src, self.fit, self.level, self.invert, self.dither)
        self.preview = self.photo(self.image, 576, 288)
        c.itemconfig(self.screen, image=self.preview)
        c.itemconfig(self.clockText, text=fmt(self.pos))
        c.itemconfig(self.info, text=self.note)
        c.itemconfig(self.rate, text=self.metrics)
        c.delete('track')
        for x, y, length, part in [
            (379, 470, 545, self.pos / (self.media.length or 1)),
            (403, 588, 149, (self.level - 1) / 253),
        ]:
            end = x + length * min(1, max(0, part))
            c.create_line(f(x), f(y), f(end), f(y), fill=MINT, width=f(4), tags='track')
            c.create_oval(
                f(end - 6),
                f(y - 6),
                f(end + 6),
                f(y + 6),
                outline='',
                fill=MINT,
                tags='track',
            )
        self.text(566, 588, str(self.level), 14, MINT, False, 'w', True)
        c.addtag_withtag('track', c.find_all()[-1])

    def hit(self, e):
        for x, y, r, b, fn in self.buttons:
            if x <= e.x / self.s <= r and y <= e.y / self.s <= b:
                return fn

    def hover(self, e):
        if self.board.active and self.board.hover(e):
            return
        self.canvas.configure(cursor='hand2' if self.hit(e) else '')

    def click(self, e):
        if self.board.active and self.board.press(e):
            return
        op = self.hit(e)
        if callable(op):
            op()
        elif op:
            self.dragging = op
            self.drag(e)

    def drag(self, e):
        if self.board.active:
            return self.board.motion(e)
        x = e.x / self.s
        if self.dragging == 'threshold':
            self.level = round(max(1, min(254, 1 + (x - 403) / 149 * 253)))
        elif self.dragging == 'seek':
            self.pos = max(0, min(1, (x - 379) / 545)) * self.media.length
            self.epoch = time.monotonic() - self.pos
        else:
            return
        self.render()

    def release(self, e):
        if self.board.active:
            return self.board.release(e)
        self.dragging = ''

    def toggle_camera(self):
        if not self.supports_camera or not self.online:
            self.note = '请先连接支持拍摄模式的 player.2 固件。'
            self.redraw()
            return
        self.camera = not self.camera
        self.link.device.camera = self.camera
        self.note = (
            '投送时提高面板扫描频率，停止后恢复。'
            if self.camera
            else '使用屏幕默认扫描频率。'
        )
        self.redraw()

    def setopt(self, k, v):
        setattr(self, k, v)
        self.redraw()

    def load(self, i, path=None):
        if self.playing:
            self.stop()
        try:
            new = Media(path or BUILT[i])
            if new.frame(0) is None:
                raise ValueError('没有画面')
        except Exception as ex:
            messagebox.showerror(
                '无法打开素材', '请确认文件已下载完成，或换一段 MP4。\n' + str(ex)[:120]
            )
            return
        if self.media:
            self.media.close()
        self.media = new
        self.pos = 0
        self.row = i
        self.fit = 0
        self.loop = i in (1, 2)
        self.level = {1: 120, 2: 90}.get(i, 128)
        self.dither = i == 2
        self.invert = False
        self.title = Path(path).name if path else TITLES[i]
        self.note = '静音播放  ·  可先在电脑预览，再投到时钟'
        self.redraw()

    def choose(self):
        p = filedialog.askopenfilename(
            initialdir=Path.home() / 'Downloads',
            title='选择本地素材',
            filetypes=[
                (
                    '图片和视频',
                    '*.jpg *.jpeg *.png *.bmp *.mp4 *.mkv *.webm *.avi *.mov *.gif *.webp *.m4v',
                ),
                ('全部文件', '*.*'),
            ],
        )
        if p:
            self.load(-1, p)

    def connect(self):
        self.state = '正在连接'
        self.online = False
        self.oled = False
        self.retry = time.monotonic() + 15
        self.redraw()
        self.link.q.put(('connect', 0, self.address))

    def setup(self):
        from tkinter.simpledialog import askstring

        text = askstring(
            '连接时钟',
            '时钟的局域网 IP 或 tj56654-clock.local',
            initialvalue=self.address,
            parent=self.root,
        )
        if text:
            self.stop()
            self.address = text.strip()
            self.connect()

    def start(self, cast=True):
        if cast and not self.online:
            self.note = '正在重新连接，连好后再点投送。'
            self.connect()
            return
        if cast and not self.oled:
            self.note = '未识别到屏幕，请确认模块已装回时钟。'
            self.redraw()
            return
        if self.pos >= self.media.length:
            self.pos = 0
        self.casting = cast
        self.playing = True
        self.paused = False
        self.started = self.stamp = time.monotonic()
        self.epoch = self.started - self.pos
        self.errors = self.count = self.speed = 0
        self.nexttime = 0
        self.note = '正在投送到时钟' if cast else '仅在本机预览  ·  时钟保持原有显示'
        self.redraw()
        self.epoch = time.monotonic() - self.pos

    def pause(self):
        self.paused = not self.paused
        if not self.paused:
            self.epoch = time.monotonic() - self.pos
        self.note = (
            '已暂停，保留当前画面'
            if self.paused
            else ('正在投送到时钟' if self.casting else '仅在本机预览')
        )
        self.nexttime = 0
        self.redraw()

    def stop(self):
        was = self.casting
        if was:
            self.link.stop()
        self.playing = self.casting = self.paused = False
        self.pos = 0
        self.metrics = ''
        self.note = '已停止投送，恢复时钟轮播' if was else '已停止预览'
        if self.board.active and was:
            self.board.status = '已停止投送，画作仍保留在这里。'
        self.redraw()

    def tick(self):
        try:
            if (
                not self.online
                and not self.playing
                and time.monotonic() > self.retry
                and self.state != '正在连接'
            ):
                self.connect()
            while not self.link.events.empty():
                event, d = self.link.events.get()
                if event == 'connected':
                    self.address = d['ip']
                    self.online = True
                    self.oled = d['screen']
                    self.supports_camera = d['protocol'] >= 2
                    if not self.supports_camera:
                        self.camera = False
                    self.link.device.camera = self.camera
                    self.state = '时钟已连接' if self.oled else '未接屏幕'
                    self.redraw()
                elif event == 'offline':
                    self.state = '时钟未连接'
                    self.online = False
                    self.note = '可以本机预览，点右上角「连接」检查地址。'
                    self.redraw()
                elif event == 'ack' and self.casting:
                    self.errors = 0
                    self.count += 1
                    now = time.monotonic()
                    if now - self.stamp >= 1:
                        self.speed = self.count / (now - self.stamp)
                        self.count = 0
                        self.stamp = now
                    self.metrics = (
                        (
                            ('%.1f fps   ' % self.speed)
                            if self.speed
                            and not self.board.active
                            and not self.paused
                            and self.media.length
                            else ''
                        )
                        + str(d['ms'])
                        + ' ms'
                    )
                    self.canvas.itemconfig(self.rate, text=self.metrics)
                elif event == 'miss' and self.casting:
                    self.errors += 1
                    if self.errors == 2:
                        self.canvas.itemconfig(self.rate, text='信号不稳，正在重试')
                    if self.errors >= 6:
                        self.stop()
                        self.online = self.oled = False
                        self.state = '连接中断'
                        self.note = '未收到确认，请检查时钟供电、夜间模式和 Wi-Fi。'
                        self.redraw()
            now = time.monotonic()
            if self.board.active:
                if self.casting:
                    self.board.send_if_due(now)
                return
            if self.playing and now >= self.nexttime:
                moving = not self.paused and self.media.length > 0
                if moving and self.dragging != 'seek':
                    self.pos = now - self.epoch
                    if self.pos >= self.media.length:
                        if self.loop:
                            self.pos %= self.media.length
                            self.epoch = now - self.pos
                        else:
                            self.stop()
                            return
                self.render()
                if self.casting:
                    self.link.send(self.image.tobytes())
                self.nexttime = max(now - 0.025, self.nexttime) + (
                    1 / self.fps if moving else 0.55
                )
        except Exception:
            if self.casting:
                self.link.stop()
            self.playing = self.casting = False
            self.note = '无法读取这一帧，请重新选择素材。'
            self.canvas.itemconfig(self.info, text=self.note)
            if '--test' in sys.argv:
                traceback.print_exc()
        finally:
            self.root.after(8, self.tick)

    def close(self):
        if not self.export.can_close():
            return
        if not self.board.confirm_close():
            return
        if self.casting:
            self.link.stop()
            end = time.monotonic() + 0.35
            while self.link.q.unfinished_tasks and time.monotonic() < end:
                time.sleep(0.01)
        self.media.close()
        self.root.destroy()


if __name__ == '__main__':
    if os.name == 'nt':
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    app = Player(root)
    if '--draw' in sys.argv:
        app.board.switch()
    root.mainloop()
