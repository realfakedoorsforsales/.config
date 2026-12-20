"""xm-wallpaper (next / prev / pick / restore) and the crossfade."""
import ctypes
import fcntl
import subprocess
import threading
import time
import unittest
from pathlib import Path

from PIL import Image

from xmtest import SCREEN, Sandbox, Xvfb, wait_for

RED, GREEN, BLUE = (220, 30, 30), (30, 220, 30), (30, 30, 220)


def fehbg_line(path):
    """~/.fehbg as feh (and xm-wallpaper-fade) write it."""
    quoted = "'" + str(path).replace("'", "'\\''") + "'"
    return f"#!/bin/sh\nfeh --no-fehbg --bg-fill {quoted} \n"


class WallpaperCase(unittest.TestCase):
    real = ("xm-wallpaper",)

    def setUp(self):
        self.sb = Sandbox(real=self.real)
        self.addCleanup(self.sb.cleanup)
        self.dir = self.sb.home / "Pictures" / "Wallpapers"
        self.dir.mkdir(parents=True)

    def image(self, name, colour=(128, 128, 128)):
        p = self.dir / name
        Image.new("RGB", (320, 200), colour).save(p)
        return p

    def set_fehbg(self, path):
        f = self.sb.home / ".fehbg"
        f.write_text(fehbg_line(path))
        f.chmod(0o755)

    def target(self):
        t = self.sb.run_dir / "xm-wallpaper" / "target"
        return Path(t.read_text().strip()) if t.exists() else None

    def wallpaper(self, *args):
        return self.sb.run("xm-wallpaper", *args, timeout=60)


class Stepping(WallpaperCase):
    """The fade is a stub here: these check which image is picked."""

    def setUp(self):
        super().setUp()
        self.a, self.b, self.c = (self.image(n) for n in ("a.png", "b.jpg", "c.webp"))

    def test_next_and_prev_go_by_name_and_wrap_round(self):
        self.set_fehbg(self.b)
        for arg, want in [("next", self.c), ("next", self.a), ("prev", self.c), ("prev", self.b)]:
            self.wallpaper(arg)
            self.assertEqual(self.target(), want, arg)
        self.assertIn("xm-wallpaper-fade", self.sb.calls())

    def test_quick_presses_each_move_one_on(self):
        """The target of a fade still running is where the next press starts."""
        self.set_fehbg(self.a)
        for _ in range(4):
            self.wallpaper("next")
        self.assertEqual(self.target(), self.b)   # a -> b -> c -> a -> b

    def test_start_from_the_first_or_last(self):
        for fehbg, arg, want in [(None, "next", "a"), (self.dir / "gone.png", "next", "a"),
                                 (self.dir / "gone.png", "prev", "c")]:
            with self.subTest(fehbg=fehbg, arg=arg):
                (self.sb.run_dir / "xm-wallpaper" / "target").unlink(missing_ok=True)
                (self.sb.home / ".fehbg").unlink(missing_ok=True)
                if fehbg:
                    self.set_fehbg(fehbg)
                self.wallpaper(arg)
                self.assertEqual(self.target().stem, want)

    def test_names_with_quotes(self):
        odd = self.image("b it's.png")   # sorts between a and b.jpg
        self.set_fehbg(odd)
        self.wallpaper("next")
        self.assertEqual(self.target(), self.b)

    def test_given_file_is_made_absolute(self):
        self.wallpaper(str(self.c))
        self.assertEqual(self.target(), self.c)
        r = self.sb.run("xm-wallpaper", "c.webp", cwd=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.target(), self.c)

    def test_missing_file_fails(self):
        r = self.wallpaper(str(self.dir / "nope.png"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no such file", r.stderr)

    def test_restore_runs_fehbg_and_prepares_quick_fades(self):
        self.set_fehbg(self.a)
        self.sb.stub("feh")
        (self.sb.run_dir / "xm-wallpaper").mkdir(exist_ok=True)
        (self.sb.run_dir / "xm-wallpaper" / "target").write_text(str(self.c))
        self.wallpaper("restore")
        wait_for(lambda: "xm-wallpaper-fade --warm" in self.sb.calls(), what="--warm")
        self.assertIn(f"feh --no-fehbg --bg-fill {self.a}", self.sb.calls())
        self.assertIsNone(self.target(), "restore keeps an old target")


class EmptyFolder(WallpaperCase):
    def test_says_where_to_put_images(self):
        for arg in ("next", "prev", "random"):
            with self.subTest(arg=arg):
                self.sb.clear_calls()
                r = self.wallpaper(arg)
                self.assertEqual(r.returncode, 0)
                calls = self.sb.calls()
                self.assertTrue(any(c.startswith("xm-notify wallpaper") for c in calls), calls)
                self.assertNotIn("xm-wallpaper-fade", calls)


# ---------------------------------------------------------------- the real fade

class X11:
    """Asks the X server whether a pixmap still exists."""

    def __init__(self, display):
        self.x = ctypes.CDLL("libX11.so.6")
        self.x.XOpenDisplay.restype = ctypes.c_void_p
        self.x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.errors = 0

        def on_error(d, e):
            self.errors += 1
            return 0
        self.handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(on_error)
        self.x.XSetErrorHandler.argtypes = [ctypes.c_void_p]
        self.x.XSetErrorHandler(ctypes.cast(self.handler, ctypes.c_void_p))
        self.dpy = self.x.XOpenDisplay(display.encode())

    def pixmap_exists(self, pm):
        u, i = ctypes.c_uint(), ctypes.c_int()
        self.x.XGetGeometry.argtypes = [ctypes.c_void_p, ctypes.c_ulong] + [ctypes.c_void_p] * 7
        before = self.errors
        ok = self.x.XGetGeometry(self.dpy, pm, *[ctypes.byref(v) for v in (ctypes.c_ulong(), i, i, u, u, u, u)])
        self.x.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.x.XSync(self.dpy, 0)
        return bool(ok) and self.errors == before

    def close(self):
        self.x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.x.XCloseDisplay(self.dpy)


class Fade(WallpaperCase):
    real = ("xm-wallpaper", "xm-wallpaper-fade", "xm-lock-image")
    centre = (SCREEN[0] // 2, SCREEN[1] // 2)

    def setUp(self):
        super().setUp()
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        self.sb.stub("feh")   # the fade sets the root window itself; feh only by hand
        self.red, self.green, self.blue = (self.image(n, c) for n, c in
                                           (("1-red.png", RED), ("2-green.png", GREEN), ("3-blue.png", BLUE)))

    def assertColour(self, got, want, tol=6):
        self.assertTrue(all(abs(g - w) <= tol for g, w in zip(got, want)), f"{got} != {want}")

    def root_pixmaps(self):
        return self.x.window_id_prop("_XROOTPMAP_ID"), self.x.window_id_prop("ESETROOT_PMAP_ID")

    def test_fades_in_and_keeps_the_wallpaper(self):
        r = self.wallpaper("next")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertColour(self.x.pixel(*self.centre), RED)
        xroot, eset = self.root_pixmaps()
        self.assertTrue(xroot and xroot == eset, "picom and the next setter need both")
        self.assertEqual((self.sb.home / ".fehbg").read_text(), fehbg_line(self.red))
        self.assertIsNone(self.target())
        self.assertNotIn("feh", " ".join(self.sb.calls()))

    def test_passes_through_blended_frames(self):
        self.wallpaper("next")
        seen, stop = [], threading.Event()

        def sample():
            while not stop.is_set():
                seen.append(self.x.pixel(*self.centre))
        t = threading.Thread(target=sample)
        t.start()
        self.wallpaper("next")
        stop.set()
        t.join()
        between = [p for p in seen if 60 < p[0] < 190 and 60 < p[1] < 190]
        self.assertGreaterEqual(len(between), 3, f"no crossfade frames in {len(seen)} samples")
        self.assertColour(self.x.pixel(*self.centre), GREEN)

    def test_the_previous_wallpaper_is_freed(self):
        self.wallpaper("next")
        old = self.root_pixmaps()[0]
        self.wallpaper("next")
        new = self.root_pixmaps()[0]
        self.assertNotEqual(old, new)
        x = X11(self.x.display)
        self.addCleanup(x.close)
        self.assertTrue(x.pixmap_exists(new))
        self.assertFalse(x.pixmap_exists(old), "old wallpaper left in the X server")

    def test_quick_presses_land_on_the_right_image(self):
        self.wallpaper("next")   # red
        procs = []
        for _ in range(4):       # green, blue, red, green
            procs.append(self.sb.popen("xm-wallpaper", "next"))
            time.sleep(0.1)
        for p in procs:
            self.assertEqual(p.wait(60), 0)
        self.assertColour(self.x.pixel(*self.centre), GREEN)
        self.assertEqual((self.sb.home / ".fehbg").read_text(), fehbg_line(self.green))
        self.assertIsNone(self.target())
        with open(self.sb.run_dir / "xm-wallpaper" / "fade.lock") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)   # no fade left running

    def test_wallpaper_pixmap_stays_valid_while_others_read_it(self):
        """xmobar (see-through) and picom read _XROOTPMAP_ID and use that
        pixmap a moment later. A fade freed each frame at once, and xmobar
        died on one it had just read (BadDrawable)."""
        self.wallpaper("next")
        x = X11(self.x.display)
        self.addCleanup(x.close)
        reads, gone, stop = [0], [], threading.Event()

        def reader():
            while not stop.is_set():
                pm = self.x.window_id_prop("_XROOTPMAP_ID")
                time.sleep(0.003)   # xmobar's moment between reading and drawing
                if pm:
                    reads[0] += 1
                    if not x.pixmap_exists(pm):
                        gone.append(pm)
        t = threading.Thread(target=reader)
        t.start()
        for _ in range(2):
            self.wallpaper("next")
        stop.set()
        t.join()
        self.assertGreater(reads[0], 50)
        self.assertEqual(gone, [], f"{len(gone)} of {reads[0]} reads found the pixmap already freed")

    def test_see_through_xmobar_survives_fades(self):
        rc = self.sb.root / "xmobarrc"   # alpha like yours; redraws 10 times a second
        rc.write_text('Config { font = "monospace 10", bgColor = "#000000", fgColor = "#ffffff", '
                      'alpha = 217, position = BottomH 24, '
                      'commands = [Run Com "date" ["+%N"] "ns" 1], template = "%ns%" }\n')
        bar = self.sb.popen("/usr/bin/xmobar", rc, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True)
        self.addCleanup(bar.wait, 5)
        self.addCleanup(lambda: bar.poll() is None and bar.terminate())
        time.sleep(1)
        self.assertIsNone(bar.poll(), "xmobar did not start")
        for n in range(5):
            self.wallpaper("next")
            if bar.poll() is not None:
                self.fail(f"xmobar died during fade {n + 1}: " + bar.stderr.read().strip()[:200])

    def test_lock_screen_image_is_the_wallpaper_darkened(self):
        self.wallpaper("next")
        r = self.sb.run("xm-lock-image")
        img = Image.open(r.stdout.strip())
        self.assertEqual(img.size, SCREEN)
        self.assertColour(img.getpixel(self.centre), tuple(round(c * 0.55) for c in RED), tol=4)

    def test_lock_screen_image_with_a_quote_in_the_name(self):
        odd = self.image("it's blue.png", BLUE)
        self.wallpaper(str(odd))
        self.assertEqual((self.sb.home / ".fehbg").read_text(), fehbg_line(odd))
        out = self.sb.run("xm-lock-image").stdout.strip()
        self.assertTrue(out, "no lock image: the lock screen would be plain black")
        self.assertColour(Image.open(out).getpixel(self.centre), tuple(round(c * 0.55) for c in BLUE), tol=4)


if __name__ == "__main__":
    unittest.main()
