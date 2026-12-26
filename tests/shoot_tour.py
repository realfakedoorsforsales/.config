#!/usr/bin/python3
"""Redraws docs/tour.gif, the README's short film: the logo at login, three
windows tiling themselves, the workspaces (Super), the help window (Alt+/).

    python3 tests/shoot_tour.py

In a hidden X server like shoot_desktop.py, whose bar, network and wallpaper it
uses: nothing of yours is in it, nothing appears on your screen. The frost
isn't either: it needs a real graphics card. Not a test: tests/run never runs it.
"""
import subprocess
import threading
import time

from PIL import Image, ImageGrab

import shoot_desktop as desktop
from xmtest import REPO, Xmonad

OUT = REPO / "docs" / "tour.gif"
SIZE, SHOWN, FPS = (1440, 810), (960, 540), 10


class Camera(threading.Thread):
    def __init__(self, display):
        super().__init__(daemon=True)
        self.display, self.frames, self.rolling = display, [], True

    def run(self):
        start = time.monotonic()
        while self.rolling:
            im = ImageGrab.grab(xdisplay=self.display).convert("RGB").resize(SHOWN, Image.LANCZOS)
            self.frames.append((time.monotonic() - start, im))
            time.sleep(max(0, len(self.frames) / FPS - (time.monotonic() - start)))

    def save(self, out):
        """One palette for the whole film (no flicker), equal frames as one."""
        self.rolling = False
        self.join(5)
        shots = []
        for at, im in self.frames:
            if shots and shots[-1][1].tobytes() == im.tobytes():
                continue
            shots.append((at, im))
        ends = [at for at, _ in shots[1:]] + [self.frames[-1][0] + 1.5]
        sheet = Image.new("RGB", (SHOWN[0], SHOWN[1] * 6))
        for i in range(6):
            sheet.paste(shots[i * (len(shots) - 1) // 5][1], (0, SHOWN[1] * i))
        palette = sheet.quantize(160)
        images = [im.quantize(palette=palette, dither=Image.Dither.NONE) for _, im in shots]
        images[0].save(out, save_all=True, append_images=images[1:], loop=0, optimize=True,
                       duration=[max(40, round((end - at) * 1000)) for (at, _), end in zip(shots, ends)])


def main():
    with desktop.stage(SIZE, real=("xm-splash", "xm-logo", "xm-overview", "xm-keys-hold", "xm-bar")) as (sb, x):
        sb.env["XM_SPLASH_MAX"] = "2.6"
        camera = Camera(x.display)
        splash = sb.popen("xm-splash", "welcome", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.4)
        camera.start()
        wm = Xmonad(x)
        try:
            splash.wait(15)
            time.sleep(1.2)
            for i, cmd in enumerate(desktop.SHOWN, 1):
                desktop.terminal(sb, x, i, cmd)
                time.sleep(0.9)
            time.sleep(0.6)
            for key, wait in (("super", 1.8), ("Right", 1.0), ("Left", 0.8), ("Escape", 0.8),
                              ("ctrl+alt+Right", 0.8), ("alt+slash", 3.0), ("alt+slash", 0.8), ("ctrl+alt+Left", 1.0)):
                x.key(key)
                time.sleep(wait)
            camera.save(OUT)
        finally:
            wm.stop()
    print(f"{OUT}: {OUT.stat().st_size // 1024} KiB, {len(camera.frames)} frames")


if __name__ == "__main__":
    main()
