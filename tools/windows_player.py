"""Windows entry point for the portable PyInstaller distribution."""

import ctypes
import sys
import tempfile
import threading
import tkinter as tk
import traceback
from pathlib import Path

from desktop import BUILT, Media, Player, pixels
from movie_export import Options, export_mp4


def check(root, report):
    """Exercise the bundled Tcl, samples, drawing tools, H.264 and decoder offline."""

    class OfflinePlayer(Player):
        def connect(self):
            self.redraw()

    root.withdraw()
    try:
        app = OfflinePlayer(root)
        app.board.switch()
        app.board.switch()
        root.update_idletasks()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / '自检.mp4'
            export_mp4(
                Options(BUILT[1], 10, 0, 128, False, False, scale=1),
                target,
                Media,
                pixels,
                threading.Event(),
                lambda *_: None,
            )
            video = Media(target)
            try:
                if video.length <= 0 or video.frame(0).size != (128, 64):
                    raise RuntimeError('Unexpected MP4 output')
            finally:
                video.close()
        app.close()
    except Exception:
        report.write_text(traceback.format_exc(), encoding='utf-8')
        return 1
    report.write_text(
        'PASS: Tk, samples, drawing board, MP4 encode and decode', encoding='utf-8'
    )
    return 0


if __name__ == '__main__':
    ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    if '--self-test' in sys.argv:
        raise SystemExit(
            check(root, Path(tempfile.gettempdir()) / 'oled-player-test.txt')
        )
    app = Player(root)
    if '--draw' in sys.argv:
        app.board.switch()
    root.mainloop()
