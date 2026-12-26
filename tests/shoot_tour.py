#!/usr/bin/python3
"""Films docs/tour.gif, the README's short film, on your real screen (only a
real graphics card draws the frost and the blur): windows opening through
frosted glass, the layouts, the workspaces (Super), the help window (Alt+/),
the theme panel (Alt+Ctrl+T), a pop-up, a window closing in a puff.

    python3 tests/shoot_tour.py              asks first
    python3 tests/shoot_tour.py --yes        doesn't (for a shell without a terminal)
    python3 tests/shoot_tour.py --out FILE   films into FILE

It takes ~40 s, on empty workspaces with only empty ones beside them, and puts
back your workspace, focus and volume. Don't touch the keyboard or mouse
meanwhile. Nothing personal goes in: the terminals show files of this repo, the
address and the Wi-Fi's name on the bar are painted over with made-up ones, the
tray is painted out. Still look at the film before you share it: a pop-up of
yours may have come in between. Not a test: tests/run never runs it.
"""
import argparse
import subprocess
import sys
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageGrab

import shoot_desktop as desktop
from live_screen import Live, near, release_test_keys, xtest
from xmtest import BIN, REPO, wait_for

OUT = REPO / "docs" / "tour.gif"
PICTURE = "config/wallpapers/wolfgang-hasselmann-aWZmOQt438M-unsplash.jpg"
FPS, SHRINK, NOTICE, TAKES = 15, 2, 12, 60   # TAKES: seconds, the notice included
IP_ICON = (0xa5, 0xd6, 0xff)   # xm-ip's colour: no other field has it
# The bar's fields keep their width, so from the end of that icon on it is
# always as far to the address, the Wi-Fi's icon, its name and the next icon.
ADDRESS_AT, WIFI_ICON_AT, NETWORK_AT, NEXT_AT = 2, 139, 158, 271
ADDRESS, NETWORK = "192.0.2.17", "lambda-net"                 # as in docs/desktop.jpg


def notify(*args):
    subprocess.run([str(BIN / "xm-notify"), *args], check=True)


class Disguise:
    """The bar's address, Wi-Fi name and tray, painted over. Finds them from
    the address's icon; no film if it can't."""

    def __init__(self, screen, bar, tray):
        self.x, self.top, self.height = bar["x"], bar["y"], bar["height"]
        strip = screen.crop((bar["x"], self.top, tray["x"], self.top + self.height)).convert("RGB")
        px = strip.load()

        def column(x, test):
            return any(test(px[x, y]) for y in range(strip.height))
        icon = [x for x in range(strip.width) if column(x, lambda p: near(p, IP_ICON, 3))]
        if not icon or icon[-1] - icon[0] > 20:
            sys.exit("shoot_tour: can't find the address on the bar (offline, or a screen below 1850 px?)")
        end = icon[-1] + 1
        for gap in (WIFI_ICON_AT, NEXT_AT):   # nothing in the gap before each icon, the icon after it
            if any(column(end + gap - i, lambda p: max(p) > 110) for i in (2, 3, 4)) or \
               not any(column(end + gap + i, lambda p: max(p) > 80) for i in range(12)):
                sys.exit("shoot_tour: the bar's fields aren't where they should be; not filming your address")
        self.patches = []
        font = ImageFont.truetype(subprocess.run(
            ["fc-match", "-f", "%{file}", "JetBrainsMono Nerd Font:style=Regular"],
            capture_output=True, text=True, check=True).stdout, 13)
        for left, right, says in ((ADDRESS_AT, WIFI_ICON_AT - 1, ADDRESS), (NETWORK_AT, NEXT_AT - 1, NETWORK)):
            self.cover(strip, self.x + end + left, self.x + end + right, says, font)
        self.cover(screen.crop((tray["x"], self.top, tray["x"] + tray["width"], self.top + self.height)).convert("RGB"),
                   tray["x"], tray["x"] + tray["width"], "", font, tray["x"])

    def cover(self, strip, left, right, says, font, origin=None):
        """The strip's top row (only background), stretched down, and says on it."""
        origin = self.x if origin is None else origin
        row = strip.crop((left - origin, 0, right - origin, 1))
        patch = row.resize((right - left, self.height))
        ImageDraw.Draw(patch).text((2, self.height / 2), says, font=font, fill="white", anchor="lm")
        self.patches.append((patch, (left, self.top)))

    def paint(self, im):
        for patch, at in self.patches:
            im.paste(patch, at)


class Camera(threading.Thread):
    def __init__(self, display, disguise):
        super().__init__(daemon=True)
        self.display, self.disguise, self.frames, self.rolling = display, disguise, [], True

    def run(self):
        start = time.monotonic()
        while self.rolling:
            at = time.monotonic() - start
            im = ImageGrab.grab(xdisplay=self.display).convert("RGB")
            self.disguise.paint(im)
            self.frames.append((at, im.reduce(SHRINK)))
            time.sleep(max(0, (int(at * FPS) + 1) / FPS - (time.monotonic() - start)))

    def stop(self):
        self.rolling = False
        self.join(5)

    def save(self, out):
        """One palette for the whole film (no flicker), equal frames as one."""
        shots = []
        for at, im in self.frames:
            if not shots or shots[-1][1].tobytes() != im.tobytes():
                shots.append((at, im))
        ends = [at for at, _ in shots[1:]] + [self.frames[-1][0] + 1]
        w, h = shots[0][1].size
        picks = [self.frames[i * (len(self.frames) - 1) // 11][1] for i in range(12)]
        sheet = Image.new("RGB", (w, h * len(picks)))
        for i, im in enumerate(picks):
            sheet.paste(im, (0, h * i))
        palette = sheet.quantize(255)
        images = [im.quantize(palette=palette, dither=Image.Dither.NONE) for _, im in shots]
        cs = [round(at * 100) for at, _ in shots] + [round(ends[-1] * 100)]   # GIF counts in 10 ms
        images[0].save(out, save_all=True, append_images=images[1:], loop=0, optimize=True,
                       duration=[(b - a) * 10 for a, b in zip(cs, cs[1:])])


class Tour(Live):
    """The scene. Live's own start and end: your workspace and focus back, no
    key left held."""
    started = []

    @classmethod
    def pick_workspaces(cls):
        """Two empty ones in a row, and empty ones beside them: the overview
        shows those too, and yours must not be in the film."""
        free = set(cls.empty_workspaces())
        for ws in range(1, 7):
            if {ws - 1, ws, ws + 1, ws + 2} <= free:
                return ws
        sys.exit("shoot_tour: needs four empty workspaces in a row")

    def popen(self, *cmd, **kw):   # as Sandbox.popen, which shoot_desktop.terminal calls
        p = subprocess.Popen([str(c) for c in cmd], start_new_session=True, **kw)
        self.started.append(p)
        return p

    def tap(self, *keys, wait=0.0):
        xtest(True, *keys)
        time.sleep(0.08)
        xtest(False, *keys)
        time.sleep(wait)

    def shown(self, name):
        ids = self.s._run("xdotool", "search", "--onlyvisible", "--classname", f"^{name}$").stdout.split()
        return max((self.s.info(int(i)) for i in ids), key=lambda i: i["width"], default=None)

    def scene(self):
        for i, cmd in enumerate(desktop.SHOWN, 1):
            desktop.terminal(self, self.s, i, cmd)
            time.sleep(1.1)
        self.tap("Alt_L", "space", wait=1.3)                 # the next layout, and the first again
        self.tap("Alt_L", "Shift_L", "space", wait=1.0)
        self.tap("Control_L", "Alt_L", "Right", wait=0.7)    # the workspace beside it: a picture
        self.popen("nsxiv", "-b", "-s", "F", "-g", "1240x760", PICTURE, cwd=REPO,   # -b: no line with its path
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2.0)
        self.tap("Super_L", wait=1.6)                        # all of them, in small
        self.tap("Left", wait=0.8)
        self.tap("Return", wait=1.2)
        self.tap("Alt_L", "slash", wait=2.8)                 # the help window
        self.tap("Alt_L", "slash", wait=0.7)
        self.tap("Control_L", "Alt_L", "t", wait=1.8)        # the theme panel, left as it was
        self.tap("Escape", wait=0.7)
        self.tap("XF86AudioRaiseVolume", wait=0.8)           # a pop-up
        self.tap("XF86AudioLowerVolume", wait=1.0)
        self.tap("Alt_L", "Shift_L", "c", wait=1.6)          # closed: a puff

    def film(self, out):
        volume = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True,
                                check=True).stdout.split()
        back = (time.time() + TAKES + 59) // 60 * 60
        notify("-u", "critical", "tour", "Filming your screen for the README",
               f"In {NOTICE} s. Settings back at {time.strftime('%H:%M', time.localtime(back))}. "
               "Don't touch the keyboard or mouse.")
        camera = None
        try:
            time.sleep(NOTICE)
            subprocess.run(["dunstctl", "close-all"], check=True)
            self.go(self.pick_workspaces())
            wait_for(self.bar_shown, 5, what="the bar")
            time.sleep(2)   # the bar's values, the workspace's zoom
            disguise = Disguise(ImageGrab.grab(xdisplay=self.s.display).convert("RGB"),
                                self.shown("xmobar"), self.shown("panel"))
            camera = Camera(self.s.display, disguise)
            camera.start()
            time.sleep(1.2)
            self.scene()
        finally:
            if camera:
                camera.stop()
            release_test_keys()
            for p in self.started:
                p.terminate()
            subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", volume[1]])
            subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", str(int("[MUTED]" in volume))])
        camera.save(out)
        return camera


def main():
    p = argparse.ArgumentParser(description="Films docs/tour.gif on your real screen.")
    p.add_argument("--yes", action="store_true", help="don't ask first")
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args()
    if not args.yes:
        if not sys.stdin.isatty():
            sys.exit("shoot_tour: needs a terminal to ask in first, or --yes")
        input("Films your real screen for ~40 s, on empty workspaces. Press Enter to start, Ctrl+C to cancel. ")
    Tour.setUpClass()
    try:
        camera = Tour().film(args.out)
    finally:
        Tour.tearDownClass()
        notify("tour", "Filming done", "Your settings are back")
    print(f"{args.out}: {args.out.stat().st_size // 1024} KiB, {len(camera.frames)} frames, "
          f"{camera.frames[-1][0]:.0f} s")


if __name__ == "__main__":
    main()
