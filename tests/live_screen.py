"""Opt-in checks on your real screen: tests/run --live (never in tests/run or
the pre-push hook). They look at what the hidden Xvfb can't show: picom
drawing frames on your GPU, and the bar and tray as you see them.

They work on two empty workspaces with their own stand-in windows, show two
test pop-ups, switch the keyboard layout and back, open and close the help
window (Alt+/) and the net panel (Alt+Ctrl+/), open a Terminator and a slow
window (frosted while it loads); then they put back your workspace, layout
and focus. Your wallpaper is left alone (its fade: XM_LIVE_WALLPAPER=1). Don't touch the
keyboard or mouse while they run.
"""
import ctypes
import importlib.machinery
import importlib.util
import sys
import os
import re
import subprocess
import threading
import time
import unittest
from pathlib import Path

from PIL import ImageGrab

from xmtest import BIN, Screen, Window, wait_for

MAGENTA = (255, 0, 255)   # the window behind: must never be seen
VIDEO = (16, 48, 32)      # the fullscreen "video"


def near(a, b, tol=12):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def pixels(im):
    """(r, g, b) of every pixel."""
    data = im.convert("RGB").tobytes()
    return [tuple(data[i:i + 3]) for i in range(0, len(data), 3)]


def xtest(down, *keysyms):
    """Presses (or releases, in reverse) keys by keycode through XTest.
    xdotool looks a key up across all three layouts (it may type "/" on a
    spare key xmonad never grabbed), and its --clearmodifiers once left
    Shift held down."""
    x11, xtst = ctypes.cdll.LoadLibrary("libX11.so.6"), ctypes.cdll.LoadLibrary("libXtst.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XStringToKeysym.restype = ctypes.c_ulong
    x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XKeysymToKeycode.restype = ctypes.c_ubyte
    xtst.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    x11.XFlush.argtypes = x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    dpy = x11.XOpenDisplay(None)
    for name in (keysyms if down else reversed(keysyms)):
        code = name if isinstance(name, int) else x11.XKeysymToKeycode(dpy, x11.XStringToKeysym(name.encode()))
        xtst.XTestFakeKeyEvent(dpy, code, int(down), 0)
    x11.XFlush(dpy)
    x11.XCloseDisplay(dpy)


def release_test_keys():
    """Lets go of every key X's test keyboard still holds (a held Shift made
    every key press, yours too, a shifted one)."""
    out = subprocess.run(["xinput", "query-state", "Virtual core XTEST keyboard"],
                         capture_output=True, text=True).stdout
    held = [int(k) for k in re.findall(r"key\[(\d+)\]=down", out)]
    if held:
        xtest(False, *held)
    return held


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
        release_test_keys()
        cls.match_test_keyboard()
        cls.size = cls.screen_size()
        cls.home_ws = cls.s.current_ws()
        cls.home_focus = cls.s.window_id_prop("_NET_ACTIVE_WINDOW")
        free = cls.empty_workspaces()
        if len(free) < 2:
            raise unittest.SkipTest("needs two empty workspaces")
        cls.ws_test, cls.ws_away = free[-1], free[-2]

    @classmethod
    def tearDownClass(cls):
        release_test_keys()
        cls.s._run("xdotool", "set_desktop", str(cls.home_ws))
        if cls.home_focus:
            cls.s._run("xdotool", "windowactivate", str(cls.home_focus))
        # never leave you without the bar, whatever a check did: as xmonad says
        time.sleep(0.5)
        if not cls.bar_shown():
            subprocess.run(["xm-bar", "sync"])

    @classmethod
    def match_test_keyboard(cls):
        """xdotool types through X's test keyboard, which has plain "us": X
        hands the keyboard's layouts over to whichever device typed last, so
        one xdotool key left you with one layout ("us" on the bar) until you
        typed again. It gets your layouts and options too."""
        q = dict(re.findall(r"^(\w+):\s+(.*)$", subprocess.run(["setxkbmap", "-query"], capture_output=True,
                                                             text=True).stdout, re.M))
        dev = subprocess.run(["xinput", "list", "--id-only", "Virtual core XTEST keyboard"],
                             capture_output=True, text=True).stdout.strip()
        if dev and "layout" in q:
            subprocess.run(["setxkbmap", "-device", dev, "-layout", q["layout"],
                            "-variant", q.get("variant", ""), "-option", "", "-option", q.get("options", "")])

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
        """Straight to a workspace, through xmonad's EWMH support (the same
        switch as the keys; Alt+1..9 are gone, and Ctrl+Alt+arrows would
        pass through the workspaces in between)."""
        self.s._run("xdotool", "set_desktop", str(ws))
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
    """The crossfade as picom shows it: many frames, no long stall. Your
    wallpaper changes only when you change it, so this one runs only when
    asked: XM_LIVE_WALLPAPER=1 tests/run --live (it shows the next wallpaper,
    then fades back to yours)."""

    @unittest.skipUnless(os.environ.get("XM_LIVE_WALLPAPER") == "1",
                         "changes your wallpaper for a moment: XM_LIVE_WALLPAPER=1 to run it")
    def test_fade_is_smooth(self):
        fehbg = Path.home() / ".fehbg"
        m = re.search(r"--bg-\w+\s+'((?:[^']|'\\'')+)'", fehbg.read_text() if fehbg.exists() else "")
        if not m:
            self.skipTest("no wallpaper set (~/.fehbg)")
        original = m.group(1).replace("'\\''", "'")
        self.addCleanup(subprocess.run, ["xm-wallpaper", original])   # fades back
        subprocess.run(["xm-wallpaper-fade", "--warm"])   # as at login: copies ready
        self.go(self.ws_test)   # empty: only the wallpaper in the middle
        time.sleep(0.5)         # the switch repaints first: not a fade frame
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
        self.assertEqual(len(bars), 1, "an old bar is still under the new one")
        bar = self.s.info(int(bars[0]))
        tray = max((self.s.info(int(t)) for t in trays), key=lambda i: i["width"])
        img = self.grab((0, 0, *self.size))
        # row 0 is background in both (text and tray icons start lower); the
        # 6 px margin above shows the wallpaper the strip should let through
        y_bar, y_above = bar["y"], bar["y"] - 3
        shade = 1 - 217 / 255                            # xmobarrc alpha: 85% black

        def mean(x, y, n=12):
            px = [img.getpixel((x + i, y))[:3] for i in range(n)]
            return tuple(sum(c) / n for c in zip(*px))

        def check(xs, what):
            # 12 px averages: a textured wallpaper (pebbles) differs pixel by
            # pixel between the bar's row and the row 3 px above it
            off = []
            for x in xs:
                above, got = mean(x, y_above), mean(x, y_bar)
                want = tuple(c * shade for c in above)
                if not near(got, want, 8):
                    off.append(f"x={x}: {tuple(map(round, got))}, expected ~{tuple(map(round, want))}")
            # a stray span may still be text or an icon edge: most must match
            self.assertLessEqual(len(off), len(xs) // 5, f"{what} is not 85% black over the wallpaper:\n"
                                 + "\n".join(off[:8]))
        check(range(bar["x"] + 20, tray["x"] - 22, 17), "bar")
        check(range(tray["x"] + 2, tray["x"] + tray["width"] - 14, 6), "tray")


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


def load_xm_kbd():
    """xm-kbd as a module: its libX11 calls read and set the layout."""
    loader = importlib.machinery.SourceFileLoader("xm_kbd", str(BIN / "xm-kbd"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("xm_kbd", loader))
    sys.dont_write_bytecode = True
    loader.exec_module(mod)
    return mod


class KeyboardLayout(Live):
    """Super+Space (xm-kbd) with your real gb/by/ru: Xvfb holds only one
    layout, so this is the only place the switch itself is seen."""

    def setUp(self):
        self.kbd = load_xm_kbd()
        x = self.kbd.x11
        self.dpy = x.XOpenDisplay(None)
        ints = [ctypes.c_int() for _ in range(3)] + [ctypes.c_int(1), ctypes.c_int(0)]
        x.XkbQueryExtension(self.dpy, *map(ctypes.byref, ints))
        if self.kbd.layout_count() < 3:
            self.skipTest("fewer than three keyboard layouts")
        xtest(True, "Shift_L"); xtest(False, "Shift_L")   # the layouts in use: the test keyboard's (yours)
        wait_for(lambda: self.groups() >= 3, what="three layouts in the keymap")
        stack = Path(self.kbd.STACK)
        saved = stack.read_text() if stack.exists() else None
        group = self.group()
        # your layout and stack back, whatever happens
        self.addCleanup(lambda: stack.write_text(saved) if saved is not None else stack.unlink(missing_ok=True))
        self.addCleanup(self.set_group, group)
        self.addCleanup(xtest, False, "Super_L")

    def groups(self):
        out = subprocess.run(["xkbcomp", "-w", "0", self.s.display, "-"], capture_output=True, text=True).stdout
        return len(re.findall(r"name\[group\d\]", out))

    def group(self):
        state = self.kbd.XkbStateRec()
        self.kbd.x11.XkbGetState(self.dpy, self.kbd.XKB_USE_CORE_KBD, ctypes.byref(state))
        return state.group

    def set_group(self, g):
        self.kbd.x11.XkbLockGroup(self.dpy, self.kbd.XKB_USE_CORE_KBD, g)
        self.kbd.x11.XSync(self.dpy, 0)
        wait_for(lambda: self.group() == g, what=f"layout {g + 1}")

    def kbd_next(self):
        subprocess.run(["xm-kbd", "next"], timeout=15)

    def test_xkb_no_longer_toggles_on_its_own(self):
        out = subprocess.run(["setxkbmap", "-query"], capture_output=True, text=True).stdout
        self.assertNotIn("grp:", out, "XKB's own Super+Space toggle is back: Super+Space would switch twice")

    def test_a_tap_flips_between_the_two_latest(self):
        self.set_group(0)
        Path(self.kbd.STACK).write_text("0 2 1\n")       # gb, then ru used last
        self.kbd_next()
        self.assertEqual(self.group(), 2, "a tap goes back to the last used (ru), not the next (by)")
        self.kbd_next()
        self.assertEqual(self.group(), 0)

    def test_held_super_walks_further_back(self):
        self.set_group(0)
        Path(self.kbd.STACK).write_text("0 2 1\n")
        xtest(True, "Super_L")
        first = subprocess.Popen(["xm-kbd", "next"])     # stays while Super is down
        wait_for(lambda: self.group() == 2, what="the first step (ru)")
        self.kbd_next()                                   # Space again, Super still down
        wait_for(lambda: self.group() == 1, what="one further back (by)")
        xtest(False, "Super_L")
        first.wait(5)
        self.assertEqual(self.group(), 1)
        self.assertEqual(Path(self.kbd.STACK).read_text().split()[0], "1", "the one kept is on top")


class ToggledWindows(Live):
    """Alt+/ (help window), Alt+Ctrl+/ (net panel) and Alt+Ctrl+T (theme): a tap opens it,
    centred and in front, on glass (picom blurs what's behind); it stays
    after you let go; the next tap closes it. It fades in once drawn (no
    frame shows the focus border around nothing: that empty frame showed
    while GTK started) and fades out (no jump to the desktop)."""
    WINDOWS = [("xm-keys", ["Alt_L", "slash"], 800), ("xm-netwatch", ["Control_L", "Alt_L", "slash"], 900),
               ("xm-theme-panel", ["Control_L", "Alt_L", "t"], 400)]

    def find(self, cls):
        return self.s._run("xdotool", "search", "--onlyvisible", "--classname", f"^{cls}$").stdout.split()

    def tap(self, keys):
        self.addCleanup(xtest, False, *keys)
        xtest(True, *keys)
        time.sleep(0.15)
        xtest(False, *keys)

    def watch(self, box, seconds):
        """[(focus border pixels, title/keycap pixels, mean brightness)] per frame."""
        imgs, end = [], time.monotonic() + seconds
        while time.monotonic() < end:   # grab only: counting pixels between grabs took ~150 ms a frame
            imgs.append(self.grab(box))
        out = []
        for img in imgs:
            px = pixels(img)
            out.append((sum(near(p, (0xc6, 0x78, 0xdd), 30) for p in px),
                        sum(near(p, (0x8f, 0x4e, 0x8b), 40) or near(p, (0x45, 0x3a, 0x62), 25) for p in px),
                        sum(sum(p) for p in px) / len(px) / 3))
        return out

    @staticmethod
    def between(means):
        """Frames in the middle of the change from the first to the last brightness."""
        a, b = means[0], means[-1]
        lo, hi = min(a, b) + abs(a - b) * 0.1, max(a, b) - abs(a - b) * 0.1
        return sum(lo < m < hi for m in means)

    def test_a_tap_opens_and_the_next_closes(self):
        self.go(self.ws_test)
        for cls, keys, min_width in self.WINDOWS:
            with self.subTest(window=cls):
                self.assertEqual(release_test_keys(), [], "a key was still held before the check")
                self.tap(keys)
                wid = int(wait_for(lambda: self.find(cls), 3, what=cls)[0])
                info = self.s.info(wid)
                corner = (info["x"], info["y"], info["x"] + 260, info["y"] + 110)   # border, first title, keycaps
                frames = self.watch(corner, 1.2)   # GTK draws the help window ~0.4 s after it maps, then 0.2 s of fade
                empty = [i for i, (b, content, _) in enumerate(frames) if b > 60 and content < 15]
                self.assertEqual(empty, [], "the focus border showed around an empty window")
                self.assertGreaterEqual(self.between([m for *_, m in frames]), 2, "no fade in: it jumped (xm-loading fades it in: is it running?)")
                self.assertTrue(self.find(cls), "closed when the keys came up: it toggles now")
                info = self.s.info(wid)
                w, h = self.size
                self.assertGreater(info["width"], min_width)
                self.assertTrue(0 <= info["x"] and info["x"] + info["width"] <= w
                                and 0 <= info["y"] and info["y"] + info["height"] <= h, f"off the screen: {info}")
                img = self.grab((info["x"], info["y"], info["x"] + info["width"], info["y"] + info["height"]))
                px = pixels(img)
                purple = sum(near(p, (0x8f, 0x4e, 0x8b), 40) or near(p, (0x5e, 0x50, 0x86), 30) for p in px)
                self.assertGreater(purple, 500, "no purple titles or keycaps drawn")
                black = sum(p == (0, 0, 0) for p in px) / len(px)
                self.assertLess(black, 0.3, f"{black:.0%} pure black: no glass (the wallpaper should show blurred)")
                xtest(True, *keys)               # the fade starts on the press: watch from there
                frames = self.watch(corner, 0.5)
                xtest(False, *keys)
                self.assertGreaterEqual(self.between([m for *_, m in frames]), 2, "no fade out: it jumped")
                wait_for(lambda: not self.find(cls), 1, what="the next tap to close it")
                time.sleep(0.5)
                self.assertFalse(self.find(cls), "opened again after closing")

    def test_left_on_another_workspace_it_fades_in_here(self):
        """Unmapped there, X kept none of its picture: brought straight here,
        its border showed before GTK redrew it (the empty frame again)."""
        cls, keys, _ = self.WINDOWS[0]
        self.go(self.ws_away)
        self.assertEqual(release_test_keys(), [], "a key was still held before the check")
        self.tap(keys)
        wid = int(wait_for(lambda: self.find(cls), 3, what=cls)[0])
        self.addCleanup(lambda: self.find(cls) and self.tap(keys))
        time.sleep(1)
        self.go(self.ws_test)
        time.sleep(0.3)
        info = self.s.info(wid)
        corner = (info["x"], info["y"], info["x"] + 260, info["y"] + 110)
        self.tap(keys)
        frames = self.watch(corner, 1.2)   # GTK draws the help window ~0.4 s after it maps, then 0.2 s of fade
        self.assertEqual(self.s.desktop_of(wid), self.ws_test, "not brought here")
        empty = [i for i, (b, content, _) in enumerate(frames) if b > 60 and content < 15]
        self.assertEqual(empty, [], "the focus border showed around an empty window")
        self.assertGreaterEqual(self.between([m for *_, m in frames]), 2, "no fade in: it jumped")
        self.tap(keys)
        wait_for(lambda: not self.find(cls), 1, what="the next tap to close it")


class TerminatorColours(Live):
    """Your Terminator config as Terminator really draws it: light, in the
    desktop's palette."""

    def test_light_background_and_theme_colours(self):
        self.go(self.ws_test)
        script = "printf '\\e[41m%40s\\e[0m\\n\\e[42m%40s\\e[0m\\n' '' ''; sleep 20"
        proc = subprocess.Popen(["terminator", "-u", "-T", "xm-live-terminal", "-x", "bash", "-c", script],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        find = lambda: self.s._run("xdotool", "search", "--onlyvisible", "--name", "xm-live-terminal").stdout.split()
        wait_for(find, 10, what="the test Terminator")
        time.sleep(1.5)
        i = self.s.info(int(find()[0]))
        px = pixels(self.grab((i["x"], i["y"], i["x"] + i["width"], i["y"] + i["height"])))
        background = sum(near(p, (0xf7, 0xf5, 0xfb), 3) for p in px)
        self.assertGreater(background, len(px) // 2, "the background is not the light #f7f5fb")
        for name, colour in (("red", (0xcf, 0x22, 0x2e)), ("green", (0x1a, 0x7f, 0x37))):
            self.assertTrue(any(near(p, colour, 6) for p in px), f"no {name} from the palette")

class Btop(Live):
    """Clicking the bar's CPU: frosted until btop itself has drawn, also when
    it has to wake the NVIDIA card first (the empty terminal showed then)."""

    def test_no_empty_terminal(self):
        self.go(self.ws_test)
        proc = subprocess.Popen(["terminator", "-u", "-r", "btop", "-x", "btop"], start_new_session=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        ours = lambda: [w for w in self.s._run("xdotool", "search", "--onlyvisible", "--pid", str(proc.pid)).stdout.split()
                        if self.s.prop(w, "WM_WINDOW_ROLE") == '"btop"']
        w = wait_for(ours, 10, what="btop's Terminator")[0]
        self.assertEqual(self.s.prop(w, "_XM_LOADING"), "4",
                         "not marked: is this session's xmonad the new build? (Alt+Q)")
        wait_for(lambda: self.s.prop(w, "_XM_LOADING") is None, 6, 0.01, what="the frost to go")
        i = self.s.info(int(w))
        px = pixels(self.grab((i["x"], i["y"] + 40, i["x"] + i["width"], i["y"] + i["height"])))
        empty = sum(near(p, (0xf7, 0xf5, 0xfb), 3) for p in px) / len(px)
        self.assertLess(empty, 0.5, f"{empty:.0%} still the empty terminal as the frost went")


class OverFullscreen(Live):
    """Alt+Tab from a fullscreen video and back: the window grows over it
    and shrinks away over it, with no flash of frost (only your GPU draws
    frost.glsl)."""

    def test_over_the_video_and_back(self):
        self.go(self.ws_test)
        tiled = Window(self.s, cls="xm-live-tiled", colour="ff00ff")
        self.addCleanup(tiled.close)
        video = Window(self.s, cls="xm-live-video", colour="103020")
        self.addCleanup(video.close)
        wait_for(lambda: self.s.prop(video.id, "_XM_LOADING") is None, 4, what="its frost to go")
        video.fullscreen(True)
        wait_for(lambda: (video.info() or {}).get("width") == self.size[0], what="fullscreen")
        time.sleep(1)
        w, h = self.size
        centre = (w // 2, h // 2, w // 2 + 1, h // 2 + 1)
        for end, name in ((MAGENTA, "the window over it"), (VIDEO, "the video again")):
            def tab():
                xtest(True, "Alt_L", "Tab")
                xtest(False, "Alt_L", "Tab")
            self.addCleanup(xtest, False, "Alt_L", "Tab")
            shades = [im.getpixel((0, 0))[:3] for _, im in self.record(centre, tab, after=0.8)]
            self.assertTrue(near(shades[-1], end), f"not {name}: {shades[-1]}")
            # both colours are low in green; the frost's light tint isn't
            self.assertLess(max(g for _, g, _ in shades), 70, f"a flash of frost before {name}")


class FrostedPlaceholder(Live):
    """A new window is frosted glass while its program starts, on your GPU:
    Xvfb's GL never shows a window drawn late, so only here is it seen."""

    def test_frosted_then_the_window(self):
        if subprocess.run(["pgrep", "-f", "bin/xm-loading"], capture_output=True).returncode:
            self.skipTest("xm-loading is not running (it starts with the session)")
        self.go(self.ws_test)
        time.sleep(0.5)
        w, h = self.size
        # not the middle: the logo shows there, and finishes over the window
        # once the frost is gone
        spot = (w // 2, h // 5, w // 2 + 1, h // 5 + 1)
        seen = lambda: self.grab(spot).getpixel((0, 0))[:3]
        tint = (245, 242, 250)   # frost.glsl's TINT: plain frost till the program has drawn
        win = Window(self.s, cls="xm-live-slow", colour="c678dd", paint_delay=1500, argb=True)
        self.addCleanup(win.close)
        time.sleep(0.6)
        self.assertEqual(self.s.prop(win.id, "_XM_LOADING"), "3",
                         "not marked: is this session's xmonad the new build? (Alt+Q)")
        frost = seen()
        self.assertTrue(near(frost, tint, 6), f"not plain frost: {frost}, expected ~{tint}")
        wait_for(lambda: self.s.prop(win.id, "_NET_WM_WINDOW_OPACITY") is None, 3, what="the frost to fade")
        time.sleep(0.2)
        self.assertTrue(near(seen(), (0xc6, 0x78, 0xdd), 10), f"the window itself didn't show: {seen()}")
        # closing, as programs do (hide, then destroy): a frost puff, then nothing
        frames = self.record(spot, lambda: win.close(hide_first=True), after=0.4)
        shades = [im.getpixel((0, 0))[:3] for _, im in frames]
        # the puff is the frost over what is left: brighter than the bare
        # wallpaper, as at opening (not a fixed brightness: over a dark
        # wallpaper the frost stays darker than 150, and the puff was missed)
        bare = seen()
        puff = [c for c in shades if not near(c, (0xc6, 0x78, 0xdd), 30)
                and all(x - b > 15 for x, b in zip(c, bare))]
        self.assertTrue(puff, f"no frost puff on closing over {bare}: brightest "
                              f"{max(shades, key=lambda c: min(x - b for x, b in zip(c, bare)))}")

if __name__ == "__main__":
    unittest.main()
