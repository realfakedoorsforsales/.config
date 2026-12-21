"""Opt-in checks on your real screen: tests/run --live (never in tests/run or
the pre-push hook). They look at what the hidden Xvfb can't show: picom
drawing frames on your GPU, and the bar and tray as you see them.

They work on two empty workspaces with their own stand-in windows, change
the wallpaper to the next one and back, and show two test pop-ups; then they
put back your workspace and focus. Don't touch the keyboard or mouse while
they run.
"""
import os
import re
import subprocess
import threading
import time
import unittest
from pathlib import Path

from PIL import ImageGrab

from xmtest import Screen, Window, wait_for

MAGENTA = (255, 0, 255)   # the window behind: must never be seen
VIDEO = (16, 48, 32)      # the fullscreen "video"


def near(a, b, tol=12):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def pixels(im):
    """(r, g, b) of every pixel."""
    data = im.convert("RGB").tobytes()
    return [tuple(data[i:i + 3]) for i in range(0, len(data), 3)]


class Live(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        display = os.environ.get("DISPLAY")
        if not display:
            raise unittest.SkipTest("no DISPLAY: run from your desktop")
        cls.s = Screen(display, dict(os.environ))
        if not cls.s.root_prop("_XMONAD_LOG"):
            raise unittest.SkipTest("xmonad is not running on this display")
        for prog in ("picom", "xmobar"):
            if subprocess.run(["pgrep", "-x", prog], capture_output=True).returncode:
                raise unittest.SkipTest(f"{prog} is not running")
        cls.size = cls.screen_size()
        cls.home_ws = cls.s.current_ws()
        cls.home_focus = cls.s.window_id_prop("_NET_ACTIVE_WINDOW")
        free = cls.empty_workspaces()
        if len(free) < 2:
            raise unittest.SkipTest("needs two empty workspaces")
        cls.ws_test, cls.ws_away = free[-1], free[-2]

    @classmethod
    def tearDownClass(cls):
        cls.s._run("xdotool", "set_desktop", str(cls.home_ws))
        if cls.home_focus:
            cls.s._run("xdotool", "windowactivate", str(cls.home_focus))
        # never leave you without the bar, whatever a check did: as xmonad says
        time.sleep(0.5)
        if not cls.bar_shown():
            subprocess.run(["xm-bar", "sync"])

    @classmethod
    def bar_shown(cls):
        ids = cls.s._run("xdotool", "search", "--classname", "^xmobar$").stdout.split()
        return bool(ids) and all("IsViewable" in cls.s._run("xwininfo", "-id", i).stdout for i in ids)

    @classmethod
    def screen_size(cls):
        out = cls.s._run("xwininfo", "-root").stdout
        return int(re.search(r"Width:\s+(\d+)", out).group(1)), int(re.search(r"Height:\s+(\d+)", out).group(1))

    @classmethod
    def empty_workspaces(cls):
        ids = re.findall(r"0x[0-9a-f]+", cls.s.root_prop("_NET_CLIENT_LIST") or "")
        used = {cls.s.desktop_of(int(w, 16)) for w in ids}
        return [ws for ws in range(9) if ws not in used]

    def go(self, ws):
        self.s.key(f"alt+{ws + 1}")
        wait_for(lambda: self.s.current_ws() == ws, what=f"workspace {ws + 1}")

    def grab(self, box):
        return ImageGrab.grab(bbox=box, xdisplay=self.s.display)

    def record(self, box, action, after=0.6):
        """Grabs box over and over while action runs and for `after` s more."""
        frames, stop = [], threading.Event()

        def loop():
            while not stop.is_set():
                frames.append((time.monotonic(), self.grab(box)))
        t = threading.Thread(target=loop)
        t.start()
        time.sleep(0.05)
        action()
        time.sleep(after)
        stop.set()
        t.join()
        return frames


class FullscreenFlash(Live):
    """The window behind a fullscreen video must not show for even a frame
    when you come back to the workspace (it flashed for 15-28 ms)."""

    def test_no_flash_of_the_window_behind(self):
        self.go(self.ws_test)
        # 32-bit windows, like LibreWolf's: see-through until painted
        behind = Window(self.s, cls="xm-live-behind", colour="ff00ff", paint_delay=0, argb=True)
        self.addCleanup(behind.close)
        # paints 150 ms after it is shown, like a browser repainting a video
        video = Window(self.s, cls="xm-live-video", colour="103020", paint_delay=150, argb=True)
        self.addCleanup(video.close)
        wait_for(lambda: self.s.desktop_of(video.id) == self.ws_test, what="test windows")
        video.fullscreen(True)
        w, h = self.size
        wait_for(lambda: (video.info() or {}).get("width") == w, what="fullscreen")
        time.sleep(0.4)
        strip = (0, h // 2, w, h // 2 + 2)
        for n in range(5):
            self.go(self.ws_away)
            time.sleep(0.3)
            frames = self.record(strip, lambda: self.go(self.ws_test), after=0.5)
            with self.subTest(round=n):
                gaps = [b[0] - a[0] for a, b in zip(frames, frames[1:])]
                self.assertLess(sum(gaps) / len(gaps), 0.03, "screen grabs too slow to see a flash")
                flashes = [t for t, im in frames if any(near(p, MAGENTA) for p in pixels(im))]
                self.assertFalse(flashes, f"the window behind the fullscreen one showed for "
                                 f"~{(flashes[-1] - flashes[0]) * 1000:.0f} ms" if flashes else "")
                self.assertTrue(near(frames[-1][1].getpixel((w // 2, 0)), VIDEO), "video never drawn")
        # The bar comes back once the video is gone. Quick switches used to
        # leave it hidden: a late "hide" finished after the "show".
        video.close()
        behind.close()
        self.go(self.ws_away)
        wait_for(self.bar_shown, 3, what="the bar back after the video closed")
        time.sleep(2.5)   # past xm-bar's second look after a restart
        self.assertTrue(self.bar_shown(), "the bar was hidden again")


class WallpaperFade(Live):
    """The crossfade as picom shows it: many frames, no long stall."""

    def test_fade_is_smooth(self):
        fehbg = Path.home() / ".fehbg"
        m = re.search(r"--bg-\w+\s+'((?:[^']|'\\'')+)'", fehbg.read_text() if fehbg.exists() else "")
        if not m:
            self.skipTest("no wallpaper set (~/.fehbg)")
        original = m.group(1).replace("'\\''", "'")
        self.addCleanup(subprocess.run, ["xm-wallpaper", original])   # fades back
        subprocess.run(["xm-wallpaper-fade", "--warm"])   # as at login: copies ready
        self.go(self.ws_test)   # empty: only the wallpaper in the middle
        w, h = self.size
        box = (w // 2 - 100, h // 2 - 1, w // 2 + 100, h // 2 + 1)
        frames = self.record(box, lambda: subprocess.run(["xm-wallpaper", "next"]), after=0.3)
        means = [(t, tuple(sum(c) / len(c) for c in zip(*pixels(im)))) for t, im in frames]
        changes = [t for (t, a), (_, b) in zip(means, means[1:]) if max(abs(x - y) for x, y in zip(a, b)) > 0.3]
        if len(changes) < 2:
            self.skipTest("the next wallpaper looks the same in the middle of the screen")
        stall = max(b - a for a, b in zip(changes, changes[1:]))
        self.assertGreaterEqual(len(changes), 15, f"only {len(changes)} frames in the fade")
        self.assertLess(stall, 0.07, f"the fade stood still for {stall * 1000:.0f} ms")
        # xmobar draws its see-through background from the wallpaper pixmap:
        # a fade once killed it (a frame freed while xmobar was using it)
        time.sleep(1)
        self.assertEqual(subprocess.run(["pgrep", "-x", "xmobar"], capture_output=True).returncode, 0,
                         "the bar (xmobar) died during the fade; Alt+Q brings it back")


class BarAndTray(Live):
    """See-through, and the tray the same shade as the bar: one strip."""

    def test_one_see_through_strip(self):
        self.go(self.ws_test)   # no windows: the bar shows, nothing casts a shadow
        time.sleep(0.5)
        find = lambda cls: self.s._run("xdotool", "search", "--classname", f"^{cls}$").stdout.split()
        bars, trays = find("xmobar"), find("panel")
        if not bars or not trays:
            self.skipTest("bar or tray not running")
        bar = self.s.info(int(bars[0]))
        tray = max((self.s.info(int(t)) for t in trays), key=lambda i: i["width"])
        img = self.grab((0, 0, *self.size))
        # row 0 is background in both (text and tray icons start lower); the
        # 6 px margin above shows the wallpaper the strip should let through
        y_bar, y_above = bar["y"], bar["y"] - 3
        shade = 1 - 217 / 255                            # xmobarrc alpha: 85% black

        def check(xs, what):
            off = []
            for x in xs:
                above, got = img.getpixel((x, y_above))[:3], img.getpixel((x, y_bar))[:3]
                want = tuple(round(c * shade) for c in above)
                if not near(got, want, 8):
                    off.append(f"x={x}: {got}, expected ~{want} over {above}")
            # a stray pixel may still be text or an icon edge: most must match
            self.assertLessEqual(len(off), len(xs) // 5, f"{what} is not 85% black over the wallpaper:\n"
                                 + "\n".join(off[:8]))
        check(range(bar["x"] + 20, tray["x"] - 10, 17), "bar")
        check(range(tray["x"] + 2, tray["x"] + tray["width"] - 2, 3), "tray")


class ClaudePopups(Live):
    def popup(self, app):
        r = subprocess.run(["notify-send", "-p", "-a", app, "-u", "low", "tests/run --live",
                            f"test pop-up as {app}"], capture_output=True, text=True)
        nid = r.stdout.strip()
        self.addCleanup(subprocess.run, ["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications",
                                         "--object-path", "/org/freedesktop/Notifications", "--method",
                                         "org.freedesktop.Notifications.CloseNotification", nid],
                        capture_output=True)

    def displayed(self):
        return int(subprocess.run(["dunstctl", "count", "displayed"], capture_output=True, text=True).stdout)

    def test_claude_stays_while_others_close_after_2s(self):
        before = self.displayed()
        self.popup("xm-live-other")
        self.popup("Claude")
        time.sleep(3.5)
        self.assertEqual(self.displayed(), before + 1, "expected only Claude's pop-up still showing")


if __name__ == "__main__":
    unittest.main()
