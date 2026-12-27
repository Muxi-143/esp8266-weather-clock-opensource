"""An editable 128x64 monochrome buffer. The grid and pointer stay on the PC."""

from bisect import bisect_right
from tkinter import filedialog, messagebox

from PIL import Image, ImageDraw, ImageOps

WIDTH, HEIGHT = 128, 64
MINT = '#99F1CD'
MUTED = '#A6B7C0'
TOOLS = ('画笔', '橡皮', '直线', '矩形', '填充')


class Drawing:
    def __init__(self):
        self.image = Image.new('1', (WIDTH, HEIGHT))
        self.history = []
        self.future = []
        self.before = None
        self.saved = self.image.tobytes()

    def begin(self, point, tool, size):
        self.finish()
        self.tool, self.size = tool, size
        self.origin = self.last = point
        self.before = self.image.copy()
        if tool == '填充':
            ImageDraw.floodfill(
                self.image, point, 0 if self.image.getpixel(point) else 255
            )
        else:
            self.extend(point)

    def extend(self, point):
        if self.before is None or self.tool == '填充':
            return
        if self.tool in ('直线', '矩形'):
            self.image = self.before.copy()
            self.last = self.origin
        brush = ImageDraw.Draw(self.image)
        x, y = self.last
        u, v = point
        if self.tool == '矩形':
            brush.rectangle(
                (min(x, u), min(y, v), max(x, u), max(y, v)),
                outline=255,
                width=self.size,
            )
        else:
            # Interpolate pointer samples so fast strokes stay continuous.
            steps = max(1, abs(u - x), abs(v - y))
            ink = 0 if self.tool == '橡皮' else 255
            r = self.size // 2
            for i in range(steps + 1):
                a, b = x + round((u - x) * i / steps), y + round((v - y) * i / steps)
                brush.rectangle((a - r, b - r, a + r, b + r), fill=ink)
        self.last = point

    def finish(self):
        if self.before is not None and self.image.tobytes() != self.before.tobytes():
            self.history.append(self.before)
            self.history = self.history[-100:]
            self.future.clear()
        self.before = None

    def replace(self, image):
        self.finish()
        if image.mode != '1' or image.size != (WIDTH, HEIGHT):
            raise ValueError('需要 128×64 单色图像')
        self.before = self.image
        self.image = image.copy()
        self.finish()

    def undo(self, redo=False):
        self.finish()
        src, dst = (self.future, self.history) if redo else (self.history, self.future)
        if src:
            dst.append(self.image)
            self.image = src.pop()


class Board:
    def __init__(self, app):
        self.app = app
        self.c = app.canvas
        self.drawing = Drawing()
        self.active = False
        self.grid = True
        self.tool = '画笔'
        self.size = 1
        self.sent = None
        self.last_send = 0
        self.rows = []
        self.status = '左键画图，右键擦除。投送后可边画边看。'
        for event, action in [
            ('<Control-z>', self.drawing.undo),
            ('<Control-y>', lambda: self.drawing.undo(True)),
            ('<Control-s>', self.save),
            ('<Control-Shift-Z>', lambda: self.drawing.undo(True)),
        ]:
            app.root.bind(
                event, lambda e, fn=action: self.action(fn) if self.active else None
            )
        self.c.bind(
            '<Button-3>', lambda e: self.press(e, True) if self.active else None
        )
        self.c.bind('<B3-Motion>', lambda e: self.motion(e) if self.active else None)
        self.c.bind(
            '<ButtonRelease-3>', lambda e: self.release(e) if self.active else None
        )
        self.c.bind('<Leave>', lambda e: self.c.delete('cursor'))

    def switch(self):
        self.drawing.finish()
        if self.app.playing:
            self.app.stop()
        self.active = not self.active
        self.app.dragging = ''
        self.app.redraw()

    def action(self, fn):
        self.drawing.finish()
        fn()
        self.app.redraw()

    def select(self, name, value):
        setattr(self, name, value)
        self.app.redraw()

    def clear(self):
        self.drawing.replace(Image.new('1', (WIDTH, HEIGHT)))
        self.status = '已清空，按 Ctrl+Z 可以撤销。'
        self.app.redraw()

    def save(self):
        path = filedialog.asksaveasfilename(
            parent=self.app.root,
            title='保存 128×64 画作',
            defaultextension='.png',
            filetypes=[('PNG 图片', '*.png')],
        )
        if not path:
            return False
        try:
            self.drawing.image.save(path, format='PNG')
        except OSError as e:
            messagebox.showerror('保存失败', str(e), parent=self.app.root)
            return False
        self.drawing.saved = self.drawing.image.tobytes()
        self.status = '已保存 128×64 单色 PNG'
        if self.active:
            self.c.itemconfig(self.app.info, text=self.status)
        return True

    def open_image(self):
        path = filedialog.askopenfilename(
            parent=self.app.root,
            title='载入图片继续涂鸦',
            filetypes=[('图片', '*.png *.jpg *.jpeg *.bmp *.gif *.webp')],
        )
        if not path:
            return
        try:
            with Image.open(path) as im:
                if im.width * im.height > 50000000:
                    raise ValueError('图片过大')
                rgba = ImageOps.exif_transpose(im.convert('RGBA'))
                bg = Image.new('RGB', rgba.size, 'black')
                bg.paste(rgba, mask=rgba.getchannel('A'))
                gray = ImageOps.pad(bg.convert('L'), (WIDTH, HEIGHT), color=0)
                self.drawing.replace(gray.point([0] * 128 + [255] * 128, '1'))
        except (OSError, ValueError, Image.DecompressionBombError) as e:
            messagebox.showerror('打开失败', str(e), parent=self.app.root)
            return
        self.status = '已载入图片，可继续画或按 Ctrl+Z 撤销'
        self.app.redraw()

    def confirm_close(self):
        self.drawing.finish()
        if (
            self.drawing.image.tobytes() == self.drawing.saved
            or not self.drawing.image.getbbox()
        ):
            return True
        answer = messagebox.askyesnocancel(
            '保留涂鸦', '关闭前将画作保存为 PNG 吗？', parent=self.app.root
        )
        if answer is None:
            return False
        return self.save() if answer else True

    def toggle(self):
        a = self.app
        if a.casting:
            a.stop()
            return
        if not a.online:
            self.status = '正在重连，连好后请再点投送。'
            a.connect()
            return
        if not a.oled:
            self.status = '正在重新检测 OLED，连好后再点投送。'
            a.connect()
            return
        self.sent = None
        self.last_send = 0
        a.start(True)

    def send_if_due(self, now):
        # Send the newest bitmap when the receiver is free. Refresh idle images.
        if self.app.link.sending or now - self.last_send < 1 / 15:
            return
        data = self.drawing.image.tobytes()
        if data != self.sent or now - self.last_send >= 0.6:
            self.app.link.send(data)
            self.sent = data
            self.last_send = now

    def draw(self):
        a = self.app
        c = self.c
        a.box(24, 85, 976, 596, '#192129', 16)
        for i, tool in enumerate(TOOLS):
            a.button(
                40 + 66 * i,
                99,
                60,
                34,
                tool,
                lambda t=tool: self.select('tool', t),
                2 if self.tool == tool else 0,
            )
        a.text(390, 116, '笔宽', 13, MUTED)
        for i, size in enumerate((1, 3, 5)):
            a.button(
                431 + i * 43,
                99,
                37,
                34,
                str(size),
                lambda v=size: self.select('size', v),
                2 if size == self.size else 0,
            )
        a.button(
            587,
            99,
            64,
            34,
            '撤销',
            lambda: self.action(self.drawing.undo),
            0 if self.drawing.history else 3,
        )
        a.button(
            659,
            99,
            64,
            34,
            '重做',
            lambda: self.action(lambda: self.drawing.undo(True)),
            0 if self.drawing.future else 3,
        )
        a.button(
            735,
            99,
            76,
            34,
            '反色',
            lambda: self.action(
                lambda: self.drawing.replace(ImageOps.invert(self.drawing.image))
            ),
        )
        a.button(819, 99, 76, 34, '清空', self.clear)
        a.button(
            903,
            99,
            80,
            34,
            ('✓ ' if self.grid else '') + '网格',
            lambda: self.select('grid', not self.grid),
            2 if self.grid else 0,
        )
        self.xs = [a.scale(64 + i * 7) for i in range(129)]
        self.ys = [a.scale(149 + i * 7) for i in range(65)]
        c.create_rectangle(
            self.xs[0], self.ys[0], self.xs[-1], self.ys[-1], fill='#070E13', outline=''
        )
        if self.grid:
            for axis, steps in enumerate((self.xs, self.ys)):
                for i, s in enumerate(steps):
                    coords = (
                        (s, self.ys[0], s, self.ys[-1])
                        if axis == 0
                        else (self.xs[0], s, self.xs[-1], s)
                    )
                    c.create_line(
                        *coords,
                        fill='#40555D' if i % 8 == 0 else '#1D2C35',
                        tags='grid',
                    )
        self.rows = [None] * HEIGHT
        self.coord = a.text(43, 624, '128 × 64', 14, MINT, True, 'w', True)
        self.count = a.text(163, 624, '', 13, MUTED)
        a.info = a.text(
            43,
            651,
            self.status if not a.casting else '实时投送中  ·  右键擦除，Esc 恢复时钟',
            13,
            MUTED,
        )
        a.rate = a.text(
            521, 651, a.metrics if a.casting else '', 13, MINT, False, 'e', True
        )
        a.button(544, 617, 98, 43, '载入图片', self.open_image)
        a.button(651, 617, 104, 43, '保存 PNG', self.save)
        a.button(
            765,
            617,
            215,
            43,
            '■   恢复时钟' if a.casting else '▶   实时投到时钟',
            self.toggle,
            2 if a.casting else 1,
            15,
        )
        self.refresh()

    def refresh(self):
        # Redraw horizontal runs only in rows changed by this pointer sample.
        c = self.c
        im = self.drawing.image
        data = im.tobytes()
        for y in range(HEIGHT):
            row = data[y * 16 : (y + 1) * 16]
            if row == self.rows[y]:
                continue
            self.rows[y] = row
            tag = 'ink' + str(y)
            c.delete(tag)
            bits = int.from_bytes(row, 'big')
            while bits:
                start = WIDTH - bits.bit_length()
                end = start
                while end < WIDTH and bits & (1 << (127 - end)):
                    end += 1
                c.create_rectangle(
                    self.xs[start],
                    self.ys[y],
                    self.xs[end],
                    self.ys[y + 1],
                    outline='',
                    fill='#CBFFEB',
                    tags=tag,
                )
                bits &= (1 << (WIDTH - end)) - 1
        c.tag_raise('grid')
        c.tag_raise('cursor')
        c.itemconfig(
            self.count, text=f'已点亮 {int.from_bytes(data, "big").bit_count()} / 8192'
        )
        if not self.app.casting:
            c.itemconfig(self.app.info, text=self.status)

    def cell(self, event):
        x = bisect_right(self.xs, event.x) - 1
        y = bisect_right(self.ys, event.y) - 1
        if 0 <= x < WIDTH and 0 <= y < HEIGHT:
            return x, y
        return None

    def hover(self, e):
        p = self.cell(e)
        self.c.delete('cursor')
        if p is None:
            self.c.itemconfig(self.coord, text='128 × 64')
            return False
        x, y = p
        self.c.configure(cursor='crosshair')
        self.c.itemconfig(self.coord, text=f'X {x:03}  Y {y:02}')
        r = 0 if self.tool == '填充' else self.size // 2
        self.c.create_rectangle(
            self.xs[max(0, x - r)],
            self.ys[max(0, y - r)],
            self.xs[min(WIDTH, x + r + 1)],
            self.ys[min(HEIGHT, y + r + 1)],
            outline='#FFB751',
            width=2,
            tags='cursor',
        )
        return True

    def press(self, e, erase=False):
        p = self.cell(e)
        if p is None:
            return False
        self.status = '左键画图，右键擦除。投送后可边画边看。'
        self.drawing.begin(p, '橡皮' if erase else self.tool, self.size)
        self.refresh()
        return True

    def motion(self, e):
        self.hover(e)
        p = self.cell(e)
        if p is not None and self.drawing.before is not None:
            self.drawing.extend(p)
            self.refresh()

    def release(self, e):
        if self.drawing.before is not None:
            self.motion(e)
            self.drawing.finish()
            self.app.redraw()
