"""Your xmonad.hs, running in a hidden Xvfb screen with stand-in windows.
Nothing here touches your own session."""
import os
import re
import signal
import socket
import subprocess
import threading
import time
import unittest
from pathlib import Path

from PIL import ImageGrab

from live_screen import MAGENTA, VIDEO, near, pixels
from xmtest import BIN, BRIGHTNESS_SYSFS, LOG_STUB, SCREEN, TESTS, Sandbox, Window, Xmonad, Xvfb, bindings, wait_for, xdotool_key

FOCUSED, UNFOCUSED = (0xC6, 0x78, 0xDD), (0x3B, 0x3B, 0x3B)
# xmonad.hs starts these 2 s after login ("sleep 2; ..."): they can land in any test
LATE_STARTUP = {"xm-tray raise", "copyq"}


CLAUDE_APP = "/usr/lib/claude-desktop/claude-desktop"

# asks xmonad to close every window named, all in one go, as xm-splash does
ASK_ALL = f"""
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("xm_splash", {str(BIN / "xm-splash")!r})
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("xm_splash", loader))
loader.exec_module(mod)
x = mod.X()
for w in sys.argv[1:]:
    x.ask_xmonad(b"_NET_CLOSE_WINDOW", int(w))
"""


class XmonadCase(unittest.TestCase):
    real = ()   # repo scripts that run for real in this class's sandbox

    def setUp(self):
        self.sb = Sandbox(real=self.real)
        self.addCleanup(self.sb.cleanup)
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        self.before_xmonad()
        self.xm = Xmonad(self.x)
        self.addCleanup(self.xm.stop)
        self.addCleanup(self.no_x_errors)
        self.wait_startup()

    def before_xmonad(self):
        """For what must be in the home when it starts."""

    # X errors xmonad logs that are known and do nothing: xmonad-contrib's ewmh
    # at every start (a plain config too), and the border colour xmonad gives
    # every window, closingSlot's invisible stand-in too, which can't have one
    KNOWN_ERRORS = ("BadAtom (invalid Atom parameter), request code=18",
                    "BadMatch (invalid parameter attributes), request code=2,",
                    # a window that closed as xmonad asked about it: nobody's mistake
                    "BadWindow", "BadDrawable", "BadColor")

    def no_x_errors(self):
        errors = [line for line in self.xm.log_text().splitlines() if "X11 error" in line
                  and not any(k in line for k in self.KNOWN_ERRORS)]
        self.assertEqual(errors, [], "xmonad made a request X refused")

    def wait_startup(self):
        """Until xmonad's start-up commands have all run. Under load they
        came in after a test had begun, and a test expecting no commands
        found xmobar, udiskie... (failed now and then)."""
        startup = ("xmobar ", "udiskie ", "systemd-inhibit ")
        wait_for(lambda: all(any(c.startswith(p) for c in self.sb.calls()) for p in startup),
                 10, what="xmonad's start-up commands")
        last, still = None, 0
        while still < 3:   # and nothing new for 0.3 s
            n = len(self.calls())
            still = still + 1 if n == last else 0
            last = n
            time.sleep(0.1)

    def window(self, **kw):
        w = Window(self.x, **kw)
        self.addCleanup(w.close)
        wait_for(lambda: self.x.desktop_of(w.id) is not None, what="xmonad to manage the window")
        time.sleep(0.1)
        return w

    def calls(self):
        return [c for c in self.sb.calls() if c not in LATE_STARTUP]

    def wait_calls(self, line, timeout=3):
        wait_for(lambda: line in self.sb.calls(), timeout, what=repr(line))

    def is_fullscreen(self, w):
        i = w.info()
        return i and (i["x"], i["y"], i["width"], i["height"], i["border"]) == (0, 0, *SCREEN, 0)


class FirstLogin(XmonadCase):
    """install.sh's questions leave a mark: the help window opens by itself, once."""

    def before_xmonad(self):
        mark = self.sb.home / ".local/state/xm-first-login"
        mark.parent.mkdir(parents=True)
        mark.touch()

    def test_help_opens_once(self):
        opened = lambda: [c for c in self.sb.calls() if c.startswith("xm-keys-hold")]
        wait_for(opened, 6, what="the help window")
        self.assertRegex(opened()[0], r"^xm-keys-hold \S+/xmonad-keys\.txt$")
        self.assertFalse((self.sb.home / ".local/state/xm-first-login").exists())
        self.xm.restart()
        time.sleep(1.5)
        self.assertEqual(len(opened()), 1, "again after Alt+Q")


class Tiling(XmonadCase):
    def test_one_window_has_6px_gaps_and_3px_border(self):
        w = self.window()
        i = w.info()
        # 6 px gap at the screen edge + 6 px around the window, then a 3 px border
        self.assertEqual((i["x"], i["y"], i["border"]), (12, 12, 3))
        self.assertEqual((i["width"], i["height"]), (SCREEN[0] - 24 - 6, SCREEN[1] - 24 - 6))

    def test_focused_border_is_purple_others_grey(self):
        a = self.window(cls="A")
        b = self.window(cls="B")   # new windows take the focus
        wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") == b.id)
        for w, colour in ((b, FOCUSED), (a, UNFOCUSED)):
            i = w.info()   # x, y: the outer corner, so the border starts there
            self.assertEqual(self.x.pixel(i["x"] + 1, i["y"] + 40), colour, w.proc.args)

    def test_alt_space_cycles_tall_wide_full(self):
        for name in ("[]=", "TTT", "[ ]", "[]="):
            wait_for(lambda: name in (self.x.root_prop("_XMONAD_LOG") or ""), what=name)
            self.x.key("alt+space")

    def test_alt_brackets_resize_and_alt_h_l_no_longer_do(self):
        self.window(cls="A")
        b = self.window(cls="B")   # master, on the left
        width = b.info()["width"]
        self.x.key("alt+h", "alt+l")   # removed duplicates (Alt+L now locks)
        time.sleep(0.2)
        self.assertEqual(b.info()["width"], width)
        self.x.key("alt+bracketright")
        wait_for(lambda: b.info()["width"] > width, what="wider master")
        self.x.key("alt+bracketleft", "alt+bracketleft")
        wait_for(lambda: b.info()["width"] < width, what="narrower master")

    def test_workspace_keys(self):
        """Ctrl+Alt+arrows only: Alt+1..9 and Alt+Shift+1..9 are gone."""
        w = self.window()
        self.x.key("alt+3")
        time.sleep(0.2)
        self.assertEqual(self.x.current_ws(), 0)
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1, what="next workspace")
        self.assertFalse(w.mapped())
        self.x.key("ctrl+alt+Left")
        wait_for(lambda: self.x.current_ws() == 0, what="previous workspace")
        self.x.key("ctrl+alt+shift+Right")
        wait_for(lambda: self.x.desktop_of(w.id) == 1, what="window taken to workspace 2")
        self.assertEqual(self.x.current_ws(), 1)
        self.assertTrue(w.mapped())

    def test_back_to_the_last_workspace(self):
        """Alt+Ctrl+Up flips between the two latest; the drop-down terminal's
        hidden workspace is never one of them."""
        there = lambda n: wait_for(lambda: self.x.current_ws() == n, what=f"workspace {n + 1}")
        self.x.key("ctrl+alt+Right", "ctrl+alt+Right")
        there(2)
        self.x.key("ctrl+alt+Up")
        there(1)
        self.x.key("ctrl+alt+Up")
        there(2)

    def test_workspace_keys_skip_the_drop_down_terminals_workspace(self):
        """Alt+` hides the drop-down terminal on a hidden workspace (NSP):
        Ctrl+Alt+Left from the first stepped onto it (the terminal tiled
        there), and the Shift one lost a window there."""
        term = self.window(cls="Terminator")
        self.x._run("xprop", "-id", str(term.id), "-f", "WM_WINDOW_ROLE", "8s",
                    "-set", "WM_WINDOW_ROLE", "scratchpad")
        other = self.window(cls="Other")
        self.x.key("alt+grave")   # puts the terminal away
        wait_for(lambda: not term.mapped(), what="the terminal put away")
        self.assertNotIn("NSP", self.x.root_prop("_NET_DESKTOP_NAMES") or "")
        self.x._run("xdotool", "windowfocus", str(other.id))
        time.sleep(0.2)
        self.x.key("ctrl+alt+shift+Left")
        wait_for(lambda: self.x.current_ws() == 8, what="the ninth workspace, not NSP")
        self.assertEqual(self.x.desktop_of(other.id), 8)
        self.assertTrue(other.mapped())
        self.assertFalse(term.mapped(), "the hidden terminal shown")
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 0, what="back round to the first")

    def test_programs_cannot_choose_their_workspace(self):
        """Firefox's session restore asked to go to the 9th workspace and
        went there: a window stays where it opened."""
        w = self.window(cls="firefox_firefox")
        self.x._run("xdotool", "set_desktop_for_window", str(w.id), "8")   # what Firefox sends
        time.sleep(0.4)
        self.assertEqual(self.x.desktop_of(w.id), 0)
        self.assertTrue(w.mapped())
        self.x._run("xdotool", "set_desktop", "2")   # the bar's workspace clicks still work
        wait_for(lambda: self.x.current_ws() == 2, what="workspace 3 from a bar click")

    def test_dialogs_float_in_the_middle(self):
        self.window(cls="Main")
        d = self.window(cls="Dialog", dialog=True, size="400x300")
        i = d.info()
        b = i["border"]   # the border comes out of the window's own size
        self.assertEqual((i["width"] + 2 * b, i["height"] + 2 * b), (400, 300))
        self.assertAlmostEqual(i["x"] + 200, SCREEN[0] / 2, delta=4)
        self.assertAlmostEqual(i["y"] + 150, SCREEN[1] / 2, delta=4)


def top_first(x):
    """Every top-level window, the topmost first."""
    out = x._run("xwininfo", "-root", "-children").stdout
    return [int(i, 16) for i in re.findall(r"(?m)^\s+(0x[0-9a-f]+) ", out)]


class PopUpsStayOnTop(XmonadCase):
    """A pop-up already up stays in view when a window opens: X puts a new
    window above everything, pop-ups too."""

    def above(self, popup, w):
        order = top_first(self.x)
        return order.index(popup) < order.index(w.id)

    def test_new_windows_open_under_a_pop_up(self):
        self.window(cls="Before")
        popup = Window(self.x, cls="Dunst", size="300x100", popup=True, window_type="notification")
        self.addCleanup(popup.close)
        for kw in ({"cls": "Tiled"}, {"cls": "Dialog", "dialog": True}, {"cls": "Second"},
                   {"cls": "mpv", "fullscreen_at_map": True}):
            with self.subTest(**kw):
                self.assertTrue(self.above(popup.id, self.window(**kw)), "it covers the pop-up")

    def test_the_real_dunst(self):
        """Its own window and marks, on a message bus of its own. It goes back
        on top when a window is created, but not when that window is raised
        again as it is shown, as some programs do."""
        self.sb.unstub("dunst")
        self.sb.unstub("notify-send")
        bus = self.sb.popen("dbus-run-session", "--", "sh", "-c",
                            "dunst -conf /dev/null & sleep 0.7; notify-send -t 0 title body; sleep 30",
                            start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(bus.wait, 5)
        self.addCleanup(lambda: os.killpg(bus.pid, signal.SIGTERM))
        find = lambda: self.x._run("xdotool", "search", "--onlyvisible", "--class", "^dunst$").stdout.split()
        popup = int(wait_for(find, 8, what="dunst's pop-up")[0])
        self.assertTrue(self.above(popup, self.window(cls="New", map_raised=True)), "it covers the pop-up")

    def test_a_closing_window_s_puff_goes_under_it(self):
        loading = self.sb.popen(str(BIN / "xm-loading"))
        self.addCleanup(loading.wait, 5)
        self.addCleanup(loading.terminate)
        time.sleep(0.5)
        w = self.window(cls="Closes")
        wait_for(lambda: self.x.prop(w.id, "_XM_LOADING") is None, 3, what="it to open")
        popup = Window(self.x, cls="Dunst", size="300x100", popup=True, window_type="notification")
        self.addCleanup(popup.close)
        w.close(hide_first=True)
        puff = int(wait_for(lambda: self.x._run("xdotool", "search", "--class", "^xm-puff$").stdout.split(),
                            1, 0.005, what="the puff")[0])
        order = top_first(self.x)
        self.assertLess(order.index(popup.id), order.index(puff), "it blurred the pop-up")


class FocusComesBack(XmonadCase):
    """Flameshot takes the keyboard itself, past xmonad. As it closes X gives
    the focus to the root: the keys went to whatever lay under the mouse."""

    def screenshot(self):
        w = Window(self.x, cls="flameshot", popup=True, takes_focus=True, size="%dx%d" % SCREEN)
        self.addCleanup(w.close)
        wait_for(lambda: self.x.keyboard() == w.id, what="the keyboard on it")
        return w

    def test_to_the_focused_window_wherever_the_mouse_is(self):
        self.window(cls="Under")
        focused = self.window(cls="Focused")
        self.x._run("xdotool", "mousemove", "5", "5")   # in the gap: over no window
        wait_for(lambda: self.x.keyboard() == focused.id, what="the focus")
        for hide_first in (False, True):
            with self.subTest(hide_first=hide_first):
                self.screenshot().close(hide_first=hide_first)
                wait_for(lambda: self.x.keyboard() == focused.id, 2, what="the keyboard back")
                self.assertEqual(self.x.window_id_prop("_NET_ACTIVE_WINDOW"), focused.id)

    def test_not_from_another_one_that_has_it(self):
        """A pop-up closing under Flameshot: it keeps the keyboard."""
        self.window(cls="Focused")
        popup = Window(self.x, cls="Dunst", size="300x100", popup=True, window_type="notification")
        self.addCleanup(popup.close)
        shot = self.screenshot()
        popup.close()
        time.sleep(0.3)
        self.assertEqual(self.x.keyboard(), shot.id)


class Fullscreen(XmonadCase):
    """Video in a browser: fullscreen covers the screen, hides the bar, and the
    windows tiled behind it are hidden (the flash of the normal LibreWolf
    window when switching back to a private-window video)."""

    def setUp(self):
        super().setUp()
        self.tiled = self.window(cls="librewolf", colour="ffffff")
        self.video = self.window(cls="librewolf", colour="000000")
        self.sb.clear_calls()
        self.video.fullscreen(True)
        wait_for(lambda: self.is_fullscreen(self.video), what="fullscreen")

    def wait_bar(self, want):
        """xmonad wrote the state and ran xm-bar sync, which applies it."""
        state = self.sb.run_dir / "xm-bar.state"
        wait_for(lambda: state.exists() and state.read_text() == want + "\n", what=f"bar state {want}")
        self.wait_calls("xm-bar sync")

    def test_covers_the_screen_without_border_and_hides_the_bar(self):
        self.wait_bar("fullscreen")

    def test_windows_behind_it_are_hidden(self):
        wait_for(lambda: not self.tiled.mapped(), what="tiled window hidden")

    def test_switching_away_and_back(self):
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: not self.video.mapped(), what="video hidden on workspace 2")
        self.assertFalse(self.tiled.mapped())
        self.wait_bar("windowed")
        self.sb.clear_calls()
        self.x.key("ctrl+alt+Left")
        wait_for(lambda: self.video.mapped(), what="video back")
        self.assertFalse(self.tiled.mapped(), "the window behind the video was shown again")
        self.assertTrue(self.is_fullscreen(self.video))
        self.wait_bar("fullscreen")

    def test_leaving_fullscreen_brings_the_others_back(self):
        self.sb.clear_calls()
        self.video.fullscreen(False)
        wait_for(lambda: self.tiled.mapped(), what="tiled window back")
        wait_for(lambda: not self.is_fullscreen(self.video), what="video tiled again")
        self.assertEqual(self.video.info()["border"], 3)
        self.wait_bar("windowed")

    def test_restart_does_not_leave_hidden_windows_on_screen(self):
        self.xm.restart()
        wait_for(lambda: not self.tiled.mapped(), what="tiled window hidden after restart")
        self.assertTrue(self.is_fullscreen(self.video))
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1)
        time.sleep(0.2)
        self.assertFalse(self.tiled.mapped(), "still mapped on another workspace")

    def in_front(self, *wins):
        """Which of these is on top (of those shown)."""
        out = self.x._run("xwininfo", "-root", "-children").stdout   # top first
        order = [int(i, 16) for i in re.findall(r"(?m)^\s+(0x[0-9a-f]+) ", out)]
        return next(w for i in order for w in wins if w.id == i and w.mapped())

    def go(self, w, key="alt+Tab"):
        self.x.key(key)
        wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") == w.id, what="the focus there")
        time.sleep(0.1)

    def test_alt_tab_shows_the_window_over_the_video_and_back(self):
        wait_for(lambda: not self.tiled.mapped(), what="hidden behind it")
        self.go(self.tiled)
        self.assertTrue(self.tiled.mapped(), "the window you went to doesn't show")
        self.assertTrue(self.is_fullscreen(self.video), "the video left fullscreen")
        self.assertIs(self.in_front(self.tiled, self.video), self.tiled)
        i = self.tiled.info()
        self.assertEqual((i["x"], i["border"]), (12, 3), "not in its usual place")
        self.assertEqual((self.sb.run_dir / "xm-bar.state").read_text(), "fullscreen\n", "the bar came back")
        self.go(self.video)
        wait_for(lambda: not self.tiled.mapped(), what="hidden again")
        self.assertTrue(self.is_fullscreen(self.video))
        wait_for(lambda: self.x.prop(self.tiled.id, "_XM_JUMP") is None, 2, what="its mark to go")

    def test_with_more_windows_each_shows_alone_in_turn(self):
        self.go(self.tiled)
        other = self.window(cls="other")   # opened over the video too: you see what you type in
        self.assertIs(self.in_front(self.tiled, self.video, other), other)
        self.assertFalse(self.tiled.mapped())
        shown = set()
        for _ in range(3):
            before = self.x.window_id_prop("_NET_ACTIVE_WINDOW")
            self.x.key("alt+shift+Tab")
            wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") != before, what="the next one")
            time.sleep(0.1)
            front = self.in_front(self.tiled, self.video, other)
            self.assertEqual(front.id, self.x.window_id_prop("_NET_ACTIVE_WINDOW"))
            self.assertLessEqual(self.tiled.mapped() + other.mapped(), 1)
            shown.add(front.id)
        self.assertEqual(len(shown), 3)

    def test_the_mouse_over_the_video_does_not_take_the_window_away(self):
        """The focus follows the mouse: passing over the strip of video round
        the window hid it. A click there goes back to the video."""
        self.x._run("xdotool", "mousemove", "960", "540")
        self.go(self.tiled)
        self.x._run("xdotool", "mousemove", "960", "3")   # above it: the video
        time.sleep(0.3)
        self.assertTrue(self.tiled.mapped())
        self.assertEqual(self.x.window_id_prop("_NET_ACTIVE_WINDOW"), self.tiled.id)
        self.x._run("xdotool", "click", "1")
        wait_for(lambda: not self.tiled.mapped(), what="back on the video")
        self.assertEqual(self.x.window_id_prop("_NET_ACTIVE_WINDOW"), self.video.id)

    def test_pop_ups_stay_above_both(self):
        popup = Window(self.x, cls="Dunst", size="300x100", popup=True)
        self.addCleanup(popup.close)
        for w in (self.tiled, self.video):
            self.go(w)
            self.assertIs(self.in_front(popup, self.tiled, self.video), popup)

    def test_switching_away_and_back_keeps_the_window_over_it(self):
        self.go(self.tiled)
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: not self.tiled.mapped() and not self.video.mapped(), what="both hidden")
        self.x.key("ctrl+alt+Left")
        wait_for(lambda: self.tiled.mapped() and self.video.mapped(), what="both back")
        time.sleep(0.1)
        self.assertIs(self.in_front(self.tiled, self.video), self.tiled)

    def test_closing_the_window_over_the_video_goes_back_to_it(self):
        self.go(self.tiled)
        self.tiled.close(hide_first=True)
        wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") == self.video.id, what="the video")
        self.assertTrue(self.is_fullscreen(self.video))


class FlashThroughPicom(XmonadCase):
    """What you saw, through a real picom: coming back to a workspace with a
    fullscreen video, the window behind flashed for a frame or two. Stand-ins
    are 32-bit windows like LibreWolf's (see-through until painted), and the
    "video" repaints 150 ms late. Fails without hideBehindFullscreen."""

    def test_window_behind_never_shows(self):
        picom = subprocess.Popen(["/usr/bin/picom", "--backend", "xrender", "--config", "/dev/null"],
                                 env=self.sb.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(picom.wait, 5)
        self.addCleanup(picom.terminate)
        time.sleep(0.5)
        self.assertIsNone(picom.poll(), "picom did not start")
        self.window(cls="behind", colour="ff00ff", paint_delay=0, argb=True)
        video = self.window(cls="video", colour="103020", paint_delay=150, argb=True)
        video.fullscreen(True)
        wait_for(lambda: self.is_fullscreen(video), what="fullscreen")
        strip = (0, SCREEN[1] // 2, SCREEN[0], SCREEN[1] // 2 + 2)
        for n in range(3):
            self.x.key("ctrl+alt+Right")
            wait_for(lambda: self.x.current_ws() == 1)
            time.sleep(0.2)
            seen, stop = [], threading.Event()

            def grab():
                while not stop.is_set():
                    seen.append(ImageGrab.grab(bbox=strip, xdisplay=self.x.display))
            t = threading.Thread(target=grab)
            t.start()
            self.x.key("ctrl+alt+Left")
            time.sleep(0.4)
            stop.set()
            t.join()
            with self.subTest(round=n):
                self.assertGreater(len(seen), 20, "screen grabs too slow to see a flash")
                flashed = sum(any(near(p, MAGENTA) for p in pixels(im)) for im in seen)
                self.assertEqual(flashed, 0, f"the window behind showed in {flashed} of {len(seen)} grabs")
                self.assertTrue(near(seen[-1].getpixel((SCREEN[0] // 2, 0)), VIDEO), "video never drawn")


class AskingForFullscreenAtStart(XmonadCase):
    def test_terminator_and_claude_tile_instead(self):
        for cls in ("Terminator", "com.anthropic.Claude"):
            w = self.window(cls=cls, fullscreen_at_map=True)
            i = w.info()
            self.assertEqual(i["border"], 3, cls)
            self.assertLess(i["width"], SCREEN[0] - 20, cls)
            w.close()

    def test_other_programs_go_fullscreen(self):
        w = self.window(cls="mpv", fullscreen_at_map=True)
        wait_for(lambda: self.is_fullscreen(w), what="fullscreen")


class Keys(XmonadCase):
    """Every key that runs a command runs it (the programs are stubs)."""

    SKIP = {"M-q"}   # recompiles and restarts: covered by Fullscreen's restart test

    def test_every_command_key(self):
        for key, name, kind, cmd in bindings():
            if kind != "run" or key in self.SKIP:
                continue
            with self.subTest(key=key, name=name):
                self.sb.clear_calls()
                self.x.key(xdotool_key(key))
                self.wait_calls(cmd)

    def test_keys_asked_for(self):
        for xkey, cmd in [("alt+l", "xm-lock now"),
                          ("super+bracketright", "xm-wallpaper next"),
                          ("super+bracketleft", "xm-wallpaper prev"),
                          ("super+space", "xm-kbd next")]:
            with self.subTest(key=xkey):
                self.sb.clear_calls()
                self.x.key(xkey)
                self.wait_calls(cmd)

    def test_cheat_sheets(self):
        for xkey, prog in [("alt+slash", "xm-keys-hold")]:
            with self.subTest(key=xkey):
                self.sb.clear_calls()
                self.x.key(xkey)
                wait_for(lambda: any(c.split()[0] == prog for c in self.sb.calls()), what=prog)

    def test_drop_down_terminal(self):
        self.x.key("alt+grave")
        self.wait_calls("terminator -u -r scratchpad -T scratchpad")

    def test_super_space_switches_the_layout_not_the_windows(self):
        self.sb.clear_calls()
        log = self.x.root_prop("_XMONAD_LOG")
        self.x.key("super+space")
        self.wait_calls("xm-kbd next")
        self.assertEqual(self.x.root_prop("_XMONAD_LOG"), log)   # window layout unchanged

    def test_only_the_keys_in_xmonad_hs(self):
        """xmonad's own default keys are gone (Alt+H shrank the main area
        after its binding was removed), and so are the keys taken out on
        purpose: Alt+J/K/M, Alt+Shift+J/K, Alt+1..9, Alt+X, Alt+F1."""
        self.window(cls="A")
        b = self.window(cls="B")
        active = self.x.window_id_prop("_NET_ACTIVE_WINDOW")
        width = b.info()["width"]
        self.sb.clear_calls()
        self.x.key("alt+h", "alt+j", "alt+k", "alt+m", "alt+shift+j", "alt+2", "alt+shift+2",
                   "alt+x", "alt+F1")
        time.sleep(0.3)
        self.assertEqual(b.info()["width"], width)
        self.assertEqual(self.x.window_id_prop("_NET_ACTIVE_WINDOW"), active)
        self.assertEqual(self.x.current_ws(), 0)
        self.assertEqual(self.calls(), [])


class PopupJump(XmonadCase):
    """Alt+A (xm-popjump): to the window of the program the latest pop-up came
    from, wherever it is; Telegram and Claude closed to the tray started again.
    The notes are what dunst's [xm_popjump] rule has xm-popjump write."""
    real = ("xm-popjump",)

    def notes(self, *lines):
        (self.sb.run_dir / "xm-popups").write_text("".join("\t".join(l) + "\n" for l in lines))

    def jump(self):
        self.sb.clear_calls()
        self.x.key("alt+a")

    def test_to_the_window_on_another_workspace(self):
        tg = self.window(cls="TelegramDesktop")
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1, what="workspace 2")
        other = self.window(cls="Other")
        self.notes(("7", "Telegram Desktop", "org.telegram.desktop"))
        self.jump()
        wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") == tg.id, what="Telegram focused")
        self.assertEqual(self.x.current_ws(), 0)
        self.assertTrue(other.info() and not other.mapped(), "workspace 2 left")
        self.wait_calls("dunstctl close 7")

    def test_newest_pop_up_first_by_class_or_desktop_entry(self):
        claude = self.window(cls="com.anthropic.Claude")
        tg = self.window(cls="org.telegram.desktop")
        self.notes(("3", "Telegram Desktop", "org.telegram.desktop"), ("4", "Claude", ""))
        self.jump()
        wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") == claude.id, what="Claude focused")
        self.notes(("3", "Claude", ""), ("4", "Telegram Desktop", "org.telegram.desktop"))
        self.jump()
        wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") == tg.id, what="Telegram focused")

    def test_closed_to_the_tray_starts_it_again(self):
        self.window(cls="TelegramDesktop")
        self.notes(("3", "Telegram Desktop", ""), ("4", "Claude", ""))
        self.jump()
        self.wait_calls("xm-claude")
        self.wait_calls("dunstctl close 4")
        self.notes(("5", "Telegram Desktop", "org.telegram.desktop"))
        a = self.x.window_id_prop("_NET_ACTIVE_WINDOW")
        self.jump()   # Telegram's window is there: focused, not started
        time.sleep(0.4)
        self.assertNotIn("telegram-desktop", self.sb.calls())
        self.assertEqual(self.x.window_id_prop("_NET_ACTIVE_WINDOW"), a)

    def test_skips_a_program_without_a_window(self):
        tg = self.window(cls="TelegramDesktop")
        self.window(cls="Other")
        self.notes(("3", "Telegram Desktop", ""), ("4", "Some Daemon", ""))
        self.jump()
        wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") == tg.id, what="Telegram focused")

    def test_nothing_to_go_to_says_so(self):
        for lines in ((), (("4", "Some Daemon", ""),)):
            with self.subTest(notes=lines):
                self.notes(*lines)
                self.jump()
                wait_for(lambda: any(c.startswith("xm-notify popjump") for c in self.sb.calls()),
                         what="the pop-up")


class AltTab(XmonadCase):
    def test_alt_tab_goes_through_the_windows_on_this_workspace(self):
        """Not the workspaces: it was "back to the last workspace" for a while."""
        a, b, c = (self.window(cls=n) for n in "ABC")
        active = lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW")
        wait_for(lambda: active() == c.id, what="the newest window focused")
        seen = []
        for _ in range(3):
            before = active()
            self.x.key("alt+Tab")
            wait_for(lambda: active() != before, what="focus to move")
            seen.append(active())
        self.assertEqual(sorted(seen), sorted([a.id, b.id, c.id]))   # each once, then round again
        self.assertEqual(self.x.current_ws(), 0)
        self.x.key("alt+shift+Tab")
        wait_for(lambda: active() == seen[-2], what="back to the previous window")


# Stand-ins for the help window and the net panel: a window with its class,
# open 10 s
def toggled_stub(cls):
    return LOG_STUB + f'sleep 10 | exec python3 {TESTS}/xclient.py --class {cls} >/dev/null\n'


class ToggledWindows(XmonadCase):
    """Alt+/ (help window), Alt+Ctrl+/ (net panel), Alt+Ctrl+Z (night
    light) and Alt+Ctrl+T (theme): one press opens, the next closes. The window closes itself when xmonad marks it _XM_TOGGLE;
    test_perf.ToggledWindows runs the real ones."""
    KEYS = [("alt+slash", "xm-keys-hold", "xm-keys"), ("ctrl+alt+slash", "xm-netwatch", "xm-netwatch"),
            ("ctrl+alt+z", "xm-nightlight-panel", "xm-nightlight-panel"),
            ("ctrl+alt+t", "xm-theme-panel", "xm-theme-panel")]

    def open(self, xkey, prog, cls):
        self.sb.stub(prog, toggled_stub(cls))
        self.sb.clear_calls()
        self.x.key(xkey)
        found = lambda: self.x._run("xdotool", "search", "--classname", f"^{cls}$").stdout.split()
        return int(wait_for(found, what=cls)[0])

    def starts(self, prog):
        return [c for c in self.sb.calls() if c.split()[0] == prog]

    def test_key_repeat_starts_one_window(self):
        """Holding the keys repeats the press ~25 times a second; each
        repeat started the viewer again (85% CPU while held)."""
        for xkey, prog, cls in self.KEYS:
            with self.subTest(key=xkey):
                self.open(xkey, prog, cls)
                for _ in range(25):                     # what X's key repeat sends
                    self.x._run("xdotool", "key", xkey)
                time.sleep(0.3)
                self.assertEqual(len(self.starts(prog)), 1, self.starts(prog))
                self.assertEqual(self.starts(prog)[0].split()[1], "--key")

    def test_a_second_press_marks_the_window_to_close(self):
        for xkey, prog, cls in self.KEYS:
            with self.subTest(key=xkey):
                w = self.open(xkey, prog, cls)
                self.assertIsNone(self.x.prop(w, "_XM_TOGGLE"))
                self.x.key(xkey)
                wait_for(lambda: self.x.prop(w, "_XM_TOGGLE") == "1", 2, what="the mark")

    def test_open_on_another_workspace_it_comes_here(self):
        w = self.open("ctrl+alt+slash", "xm-netwatch", "xm-netwatch")
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1, what="the next workspace")
        self.x.key("ctrl+alt+slash")
        wait_for(lambda: self.x.desktop_of(w) == 1, 2, what="the panel brought here")
        self.assertTrue(self.x.mapped(w))
        self.assertIsNone(self.x.prop(w, "_XM_TOGGLE"), "closed instead of brought here")
        self.assertEqual(len(self.starts("xm-netwatch")), 1)

    def test_brought_here_it_fades_in_again(self):
        """Unmapped on a workspace left behind, X kept none of its picture:
        shown at once, its border came before GTK redrew it (an empty frame)."""
        proc = self.sb.popen(str(BIN / "xm-loading"))
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        time.sleep(0.5)
        self.sb.stub("xm-netwatch", LOG_STUB + f'sleep 10 | exec python3 {TESTS}/xclient.py'
                     ' --class xm-netwatch --paint-delay 300 >/dev/null\n')
        self.sb.clear_calls()
        self.x.key("ctrl+alt+slash")
        found = lambda: self.x._run("xdotool", "search", "--classname", "^xm-netwatch$").stdout.split()
        w = int(wait_for(found, what="the panel")[0])
        wait_for(lambda: self.x.prop(w, "_XM_LOADING") is None, 3, what="the first fade in")
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1, what="the next workspace")
        time.sleep(0.2)
        start = time.monotonic()
        self.x.key("ctrl+alt+slash")
        seen, end = [], time.monotonic() + 3
        while time.monotonic() < end:
            v = self.x.prop(w, "_NET_WM_WINDOW_OPACITY")
            if v is None and seen:
                break
            if v is not None and (not seen or seen[-1] != int(v)):
                seen.append(int(v))
        took = time.monotonic() - start
        self.assertEqual(self.x.desktop_of(w), 1, "not brought here")
        self.assertTrue(seen and seen[0] == 0, f"shown before it redrew: {seen}")
        rising = [v for v in seen if v > 0]
        self.assertGreaterEqual(len(rising), 2, f"no fade in, only {seen}")
        self.assertEqual(rising, sorted(rising), "it dimmed during the fade in")
        self.assertGreaterEqual(took, 0.3, "shown before it redrew")
        self.assertIsNone(self.x.prop(w, "_XM_LOADING"), "left marked")

    def test_in_view_on_the_other_monitor_it_stays_visible(self):
        """Brought over from a workspace shown on another monitor: drawn
        already, it stayed mapped and was left at opacity 0, invisible."""
        sb = Sandbox()
        self.addCleanup(sb.cleanup)
        x = Xvfb(sb, size=(2 * SCREEN[0], SCREEN[1]))
        self.addCleanup(x.stop)
        x._run("xrandr", "--setmonitor", "A", f"{SCREEN[0]}/500x{SCREEN[1]}/300+0+0", "screen")
        x._run("xrandr", "--setmonitor", "B", f"{SCREEN[0]}/500x{SCREEN[1]}/300+{SCREEN[0]}+0", "none")
        xm = Xmonad(x)
        self.addCleanup(xm.stop)
        time.sleep(1)
        loading = sb.popen(str(BIN / "xm-loading"))
        self.addCleanup(loading.wait, 5)
        self.addCleanup(loading.terminate)
        time.sleep(0.5)
        sb.stub("xm-netwatch", LOG_STUB + f'sleep 10 | exec python3 {TESTS}/xclient.py'
                ' --class xm-netwatch --paint-delay 300 >/dev/null\n')
        x.key("ctrl+alt+slash")
        found = lambda: x._run("xdotool", "search", "--classname", "^xm-netwatch$").stdout.split()
        w = int(wait_for(found, what="the panel")[0])
        wait_for(lambda: x.prop(w, "_XM_LOADING") is None, 3, what="the first fade in")
        x.key("alt+e")   # the other monitor: the panel's workspace stays in view on the first
        wait_for(lambda: x.current_ws() != x.desktop_of(w), what="the other monitor")
        x.key("ctrl+alt+slash")
        wait_for(lambda: x.desktop_of(w) == x.current_ws(), 2, what="brought over")
        time.sleep(1)
        self.assertIsNone(x.prop(w, "_XM_LOADING"), "left marked")
        self.assertNotEqual(x.prop(w, "_NET_WM_WINDOW_OPACITY"), "0", "left invisible")

    def test_they_float_in_the_middle(self):
        for xkey, prog, cls in self.KEYS:
            with self.subTest(key=xkey):
                i = self.x.info(self.open(xkey, prog, cls))
                centre = (i["x"] + i["width"] // 2, i["y"] + i["height"] // 2)
                self.assertLessEqual(abs(centre[0] - SCREEN[0] // 2), 10, i)   # the border shifts it a little
                self.assertLessEqual(abs(centre[1] - SCREEN[1] // 2), 20, i)


FROST = "3865470565"   # _NET_WM_WINDOW_OPACITY at full frost: 0.90, frost.glsl's band starts there
COVER = "3848290696"   # plain frost, the program not showing yet: 0.896


class FrostedPlaceholder(XmonadCase):
    """New windows stay frosted (marked for picom) until the program first
    draws into them: no empty bordered tile while it starts."""
    def start_watcher(self):
        """The real one, by path: what xmonad's own start-up runs is a
        logging stub here, so each test decides whether a watcher runs."""
        proc = self.sb.popen(str(BIN / "xm-loading"))
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        time.sleep(0.5)
        return proc

    def marks(self, w):
        return self.x.prop(w.id, "_XM_LOADING"), self.x.prop(w.id, "_NET_WM_WINDOW_OPACITY")

    def frost_time(self, **kw):
        """Seconds from starting the program until its frost goes (the
        start includes the stand-in's own ~0.2 s to show its window)."""
        start = time.monotonic()
        w = self.window(cls="Slow", **kw)
        self.assertIn(self.marks(w)[0], ("3",), "not frosted while it loads")
        wait_for(lambda: self.marks(w) == (None, None), 4, what="the frost to go")
        return time.monotonic() - start

    def test_a_fast_program_stays_frosted_the_minimum(self):
        """Terminator draws within 3 ms: ending the frost at the first paint
        made a blink of it."""
        self.start_watcher()
        took = self.frost_time(paint_delay=0)
        self.assertGreaterEqual(took, 0.55, "less than the minimum and the fade: a blink of frost")
        self.assertLess(took, 1.2)

    def test_frosted_until_drawn_then_quiet(self):
        self.start_watcher()
        took = self.frost_time(paint_delay=800)
        self.assertGreaterEqual(took, 1.2, "unfrosted before the program drew (and went quiet)")
        self.assertLess(took, 2.0, "not after the drawing: only at the 2 s cap")

    def test_frosted_while_it_keeps_drawing(self):
        """Telegram draws non-stop for 1.3 s as it starts: frosted till then."""
        self.start_watcher()
        took = self.frost_time(paint_delay=0, keep_painting=1000)
        self.assertGreaterEqual(took, 1.4, "unfrosted while it was still drawing")
        self.assertLess(took, 2.2, "not when it stopped drawing: only at the 2 s cap")

    def test_the_frost_fades_away(self):
        """From full frost (0.90) towards none (0.99) in steps, then a normal
        window: no jump from frosted to sharp."""
        self.start_watcher()
        w = self.window(cls="Slow", paint_delay=0)
        seen, end = [], time.monotonic() + 2
        while time.monotonic() < end:
            v = self.x.prop(w.id, "_NET_WM_WINDOW_OPACITY")
            if v is None:
                break
            if not seen or seen[-1] != int(v):
                seen.append(int(v))
        self.assertIsNone(self.x.prop(w.id, "_NET_WM_WINDOW_OPACITY"), "never back to a normal window")
        full, none = 0.90 * 0xffffffff, 0.99 * 0xffffffff
        between = [v for v in seen if full + 1 < v <= none + 1]
        self.assertGreaterEqual(len(between), 3, f"no fade, only {seen}")
        self.assertEqual(between, sorted(between), "the frost came back during the fade")

    def test_a_first_drawing_at_another_size_stays_under_plain_frost(self):
        """LibreWolf draws itself at its last size, in a corner, then at its
        tile's: blurred, that was a jerky zoom at its first start, and the
        frost could go in between. The program shows only once all is drawn."""
        self.start_watcher()
        w = self.window(cls="Browser", paint_delay=100, first_paint="600x400", whole_after=500)
        seen, start = [], time.monotonic()
        while time.monotonic() - start < 3 and (v := self.marks(w)[1]):
            seen.append((time.monotonic() - start, int(v)))
        self.assertIsNone(v, "never back to a normal window")
        first = next(t for t, v in seen if v != int(COVER))
        self.assertGreater(first, 0.3, "shown while only its corner was drawn")
        self.assertLess(first, 0.9, "not when it had drawn the rest: only at the cap")
        values = [v for _, v in seen]
        self.assertEqual(values, sorted(values), "the frost jumped back")
        self.assertTrue(any(int(COVER) < v < int(FROST) for v in values), "the cover didn't fade")

    def test_a_program_that_never_draws_its_whole_window_unfrosts(self):
        """After WHOLE_CAP (1 s), and without a jump: from the plain frost."""
        self.start_watcher()
        took = self.frost_time(paint_delay=0, first_paint="600x400")
        self.assertGreaterEqual(took, 1.2)
        self.assertLess(took, 2.0)

    def btop(self, **kw):
        """(seconds till the program showed at all, till its frost was gone)"""
        start = time.monotonic()
        w = self.window(cls="Terminator", role="btop", paint_delay=0, **kw)
        self.assertEqual(self.marks(w)[0], "4")   # at COVER, or on its way from it already
        wait_for(lambda: self.marks(w)[1] != COVER, 6, 0.01, what="the plain frost to go")
        showed = time.monotonic() - start
        wait_for(lambda: self.marks(w) == (None, None), 3, 0.01, what="the frost to go")
        return showed, time.monotonic() - start

    def test_btops_terminal_stays_frosted_until_btop_draws(self):
        """The terminal draws itself empty at once, btop up to 1.7 s later
        (it wakes the NVIDIA card): the frost had gone in between."""
        self.start_watcher()
        showed, gone = self.btop(program_after=1500)
        self.assertGreater(showed, 1.5, "the empty terminal showed")
        self.assertLess(showed, 2.2, "not when btop drew: only at the cap")
        # its last part 0.36 s later, a pause of 0.25 s, the fade of 0.25 s
        self.assertGreater(gone, 1.5 + 0.36 + 0.4, "sharp while btop was still drawing its parts")
        self.assertLess(gone, 3.2)

    def test_a_quick_btop_does_not_wait_longer(self):
        """The card already awake: btop draws in 0.15 s."""
        self.start_watcher()
        self.assertLess(self.btop(program_after=100)[1], 1.8)

    def test_a_btop_that_never_draws_unfrosts_after_4s(self):
        """A small drawing (the cursor, an error) isn't btop's."""
        self.start_watcher()
        gone = self.btop(program_after=300, program_size="300x40")[1]
        self.assertGreater(gone, 3.9)
        self.assertLess(gone, 5)

    def test_the_real_terminator_with_a_slow_program(self):
        """What the frost goes by: Terminator paints its whole empty window
        itself, and what runs in it only the part below the title bar."""
        self.start_watcher()
        self.sb.unstub("terminator")
        self.sb.stub("btop", LOG_STUB + "sleep 1.2; date +%s.%N >\"$XM_TEST_LOG.drew\"\n"
                     "printf '\\033[?1049h\\033[44m\\033[2J'; exec sleep 20\n")
        proc = self.sb.popen("terminator", "-u", "-r", "btop", "-x", "btop", start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(proc.wait, 5)
        self.addCleanup(lambda: os.killpg(proc.pid, signal.SIGTERM))
        find = lambda: self.x._run("xdotool", "search", "--onlyvisible", "--class", "terminator").stdout.split()
        w = wait_for(find, 15, what="Terminator")[0]
        wait_for(lambda: self.x.prop(w, "_XM_LOADING") == "4", 2, 0.01, what="its frost")
        wait_for(lambda: self.x.prop(w, "_NET_WM_WINDOW_OPACITY") != COVER, 6, 0.01, what="the plain frost to go")
        late = time.time() - float(Path(f"{self.sb.log}.drew").read_text())   # not there: went before it drew
        self.assertGreater(late, 0)
        self.assertLess(late, 0.8, "its drawing wasn't seen: only at the cap")
        wait_for(lambda: self.x.prop(w, "_XM_LOADING") is None, 2, what="the frost to go")

    def test_other_terminals_do_not_wait_for_a_program(self):
        self.start_watcher()
        w = self.window(cls="Terminator", paint_delay=0)
        self.assertEqual(self.marks(w)[0], "3")
        wait_for(lambda: self.marks(w) == (None, None), 1.2, what="the frost to go as always")

    def test_a_window_that_never_paints_unfrosts_after_2s(self):
        self.start_watcher()
        start = time.monotonic()
        w = self.window(cls="Stuck", paint_delay=20000)
        wait_for(lambda: self.marks(w) == (None, None), 4, what="the cap")
        self.assertGreater(time.monotonic() - start, 1.8)

    def test_hidden_before_its_paint_comes_back_frosted(self):
        """Another workspace while it opens: it came back bare, half drawn."""
        self.start_watcher()
        w = self.window(cls="Slow", paint_delay=400)
        self.assertEqual(self.marks(w), ("3", COVER))
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: not w.mapped(), what="hidden")
        time.sleep(0.3)
        self.x.key("ctrl+alt+Left")
        wait_for(lambda: w.mapped(), what="back")
        self.assertEqual(self.marks(w), ("3", COVER))
        wait_for(lambda: self.marks(w) == (None, None), 2.5, what="the frost to go")

    def test_hidden_for_long_comes_back_as_it_is(self):
        """It has long opened by then: a workspace switch shows no frost."""
        self.start_watcher()
        w = self.window(cls="Slow", paint_delay=5000)
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: not w.mapped(), what="hidden")
        self.assertEqual(self.marks(w)[0], "3")
        wait_for(lambda: self.marks(w) == (None, None), 3, what="the mark gone as its time was up")
        self.x.key("ctrl+alt+Left")
        wait_for(lambda: w.mapped(), what="back")
        self.assertEqual(self.marks(w), (None, None))

    def test_closed_while_frosted_and_shown_again(self):
        """To the tray before it had drawn: no mark waits on it there."""
        self.start_watcher()
        w = self.window(cls="Tray", paint_delay=5000)
        w.hide()
        wait_for(lambda: self.marks(w) == (None, None), 1, what="the mark cleared")

    def test_shown_again_by_the_program_it_frosts_again(self):
        """Claude closes to the tray (hides its window, a puff) and Super+C
        shows the same window again: it got no frost, as nobody watched it."""
        self.start_watcher()
        w = self.window(cls="Tray", paint_delay=0)
        wait_for(lambda: self.marks(w) == (None, None), 2, what="the first frost to go")
        w.hide()
        wait_for(lambda: not w.mapped(), what="hidden")
        time.sleep(0.5)   # its puff gone
        start = time.monotonic()
        w.hide(show=True)
        wait_for(lambda: w.mapped(), what="xmonad to show it again")
        self.assertEqual(self.marks(w)[0], "3", "not frosted when shown again")
        wait_for(lambda: self.marks(w) == (None, None), 3, what="the frost to go")
        took = time.monotonic() - start
        self.assertGreaterEqual(took, 0.5, "less than the minimum and the fade")
        self.assertLess(took, 1.5, "its repaint missed: only at the 2 s cap")

    def test_the_bar_frosts_when_it_opens_not_back_from_fullscreen(self):
        """As it opens (login, Alt+B): hidden till it has drawn, then its
        closing puff backwards, and the bar fades in over that. (Frosted as
        a program is, or under the pane, it went through grey: it is nearly
        black. A pane that waited for it was a light strip for 0.2 s; the
        bar in its place at once, a black flash.) Fullscreen video
        only hides it (xm-bar): back at once."""
        self.start_watcher()
        bar = Window(self.x, window_type="dock", cls="xmobar", size="400x24", paint_delay=0)
        self.addCleanup(bar.close)
        number = lambda v: int(v) / 0xffffffff if v and v.isdigit() else None
        opacity = lambda w: number(self.x.prop(w, "_NET_WM_WINDOW_OPACITY"))
        wait_for(lambda: self.marks(bar)[0] == "1", 1, 0.005, what="its mark")
        pane = int(wait_for(self.panes, 1, 0.005, what="its pane")[0])
        place = lambda w: [self.x.info(w)[k] for k in ("x", "y", "width", "height")]
        self.assertEqual(place(pane), place(bar.id))
        order = [int(i, 16) for i in re.findall(r"(?m)^\s+(0x[0-9a-f]+) ", self.x._run(
            "xwininfo", "-root", "-children").stdout)]   # top first
        self.assertLess(order.index(bar.id), order.index(pane), "the pane over the bar: grey")
        seen, end = [], time.monotonic() + 3
        while time.monotonic() < end and (o := opacity(pane)) is not None:
            shown = opacity(bar.id)
            if opacity(pane) is not None:   # the pane still up after the bar was read
                seen.append((time.monotonic(), o, shown))
        rising = [o for _, o, b in seen if b == 0]
        self.assertEqual(rising, sorted(rising))
        self.assertGreaterEqual(len(set(rising)), 5, f"popped up: {rising}")
        light = [t for t, o, _ in seen if o > 0.8]
        self.assertLess(light[-1] - light[0] if light else 0, 0.1, "it stayed up: a light strip")
        bars = [b for *_, b in seen if b]
        self.assertEqual(bars, sorted(bars), "the bar dimmed again")
        self.assertGreaterEqual(len(set(bars)), 6, f"the bar popped in: a black flash: {bars}")
        self.assertLess(max(bars), 0.895, "in the frost band: grey")
        wait_for(lambda: self.marks(bar) == (None, None), 0.5, what="a normal window")
        self.assertEqual(self.panes(), [])
        bar.hide()   # xm-bar fullscreen
        wait_for(lambda: not bar.mapped(), what="hidden")
        bar.hide(show=True)   # xm-bar windowed
        wait_for(lambda: bar.mapped(), what="shown again")
        self.assertEqual(self.marks(bar), (None, None), "frosted coming back from fullscreen")

    def panes(self):
        return self.x._run("xdotool", "search", "--class", "^xm-puff$").stdout.split()

    def test_the_tray_inside_the_bar_shows_too(self):
        """Its place is under the bar's pane: it gets none, or loses its own."""
        self.start_watcher()
        for first, second in (("400x24", "64x24"), ("64x24", "400x24")):
            with self.subTest(first=first):
                docks = [Window(self.x, window_type="dock", cls="xmobar", size=size, paint_delay=0)
                         for size in (first, second)]
                wait_for(lambda: all(self.marks(d) == (None, None) for d in docks), 3, what="both shown")
                wait_for(lambda: not self.panes(), 1, what="no pane left")
                for d in docks:
                    d.close()
                time.sleep(0.5)

    def test_a_tray_on_an_open_bar_only_fades_in(self):
        """A pane there would be light over the dark bar."""
        self.start_watcher()
        bar = Window(self.x, window_type="dock", cls="xmobar", size="400x24", paint_delay=0)
        self.addCleanup(bar.close)
        wait_for(lambda: self.marks(bar)[0] == "1", 1, 0.005, what="its mark")
        wait_for(lambda: self.marks(bar) == (None, None) and not self.panes(), 3, what="the bar open")
        tray = Window(self.x, window_type="dock", cls="panel", size="64x24", paint_delay=0)
        self.addCleanup(tray.close)
        wait_for(lambda: self.marks(tray)[0] == "1", 1, 0.005, what="its mark")
        end = time.monotonic() + 3
        while self.marks(tray) != (None, None) and time.monotonic() < end:
            self.assertEqual(self.panes(), [])
        self.assertEqual(self.marks(tray), (None, None), "never shown")

    def test_a_bar_hidden_while_it_opens_comes_back_visible(self):
        """A video going fullscreen just then: not left at opacity 0."""
        self.start_watcher()
        bar = Window(self.x, window_type="dock", cls="xmobar", size="400x24", paint_delay=0)
        self.addCleanup(bar.close)
        wait_for(self.panes, 2, 0.005, what="its pane")
        bar.hide()
        wait_for(lambda: self.marks(bar) == (None, None) and not self.panes(), 1, what="the pane and marks to go")
        bar.hide(show=True)
        wait_for(bar.mapped, what="shown again")
        self.assertEqual(self.marks(bar), (None, None))

    def test_xmonad_starts_the_watcher_on_every_start(self):
        """Not spawnOnce: a restart (Alt+Q) brings back a watcher that died
        (it went with the app it was started from once)."""
        self.assertIn("xm-loading", self.sb.calls())
        self.sb.clear_calls()
        self.xm.restart()
        wait_for(lambda: "xm-loading" in self.sb.calls(), 5, what="xm-loading after a restart")

    def test_no_watcher_neighbours_move_in_at_once(self):
        """No puff to wait for: xmonad's own closing."""
        stays = self.window(cls="Stays")
        closes = self.window(cls="Closes")
        width = stays.info()["width"]
        closes.close(hide_first=True)
        wait_for(lambda: stays.info()["width"] > width, 0.2, what="the neighbour at once")

    def test_no_watcher_no_frost(self):
        """xmonad marks only while xm-loading runs: nothing can stay frosted."""
        w = self.window(cls="Slow", paint_delay=3000)
        self.assertEqual(self.marks(w), (None, None))

    def test_glass_windows_are_hidden_until_drawn_then_fade_in(self):
        """The help window and the net panel are see-through: no light frost,
        but no empty bordered frame either while GTK starts."""
        self.start_watcher()
        for cls in ("xm-keys", "xm-netwatch", "xm-nightlight-panel", "xm-theme-panel"):
            with self.subTest(cls=cls):
                start = time.monotonic()
                w = self.window(cls=cls, paint_delay=800)
                self.assertEqual(self.marks(w), ("2", "0"), "not hidden while it starts")
                seen, end = [], time.monotonic() + 3
                while time.monotonic() < end:
                    v = self.x.prop(w.id, "_NET_WM_WINDOW_OPACITY")
                    if v is None:
                        break
                    if not seen or seen[-1] != int(v):
                        seen.append(int(v))
                took = time.monotonic() - start
                self.assertEqual(self.marks(w), (None, None), "never a normal window")
                self.assertGreaterEqual(took, 0.9, "shown before it drew")
                self.assertLess(took, 1.6, "not soon after it drew")
                rising = [v for v in seen if v > 0]
                self.assertGreaterEqual(len(rising), 3, f"no fade in, only {seen}")
                self.assertEqual(rising, sorted(rising), "it dimmed during the fade in")
                self.assertLess(max(seen), 0.895 * 0xffffffff, "into frost.glsl's band: frosted")
                w.close()

    def older_watcher(self, *changes):
        """One that runs since before an install: other code than the repo's."""
        code = (BIN / "xm-loading").read_text() + "# as it was\n"
        for old, new in changes:
            self.assertIn(old, code)
            code = code.replace(old, new)
        path = self.sb.root / "older" / "xm-loading"
        path.parent.mkdir(exist_ok=True)
        path.write_text(code)
        path.chmod(0o755)
        proc = self.sb.popen(str(path), stderr=subprocess.DEVNULL)   # "X connection broken" as it ends
        self.addCleanup(proc.wait, 5)
        self.addCleanup(lambda: proc.poll() is None and proc.terminate())
        time.sleep(0.5)
        return proc

    def test_a_second_copy_leaves_the_first_alone(self):
        first = self.start_watcher()
        second = self.sb.popen(str(BIN / "xm-loading"))
        self.assertEqual(second.wait(5), 0)
        self.assertIsNone(first.poll())

    def test_a_newer_copy_takes_over(self):
        """Alt+Q after an install: the old one stayed till the next login and
        puffed where the new night light panel had already faded out. One
        from before copies said which code they run counts as older too."""
        glass = ('b"xm-nightlight-panel", ', "")
        for name, changes in (("older", [glass]), ("oldest", [glass, ("_XM_LOADING_CODE", "_XM_NOT_SAID")])):
            with self.subTest(which=name):
                old = self.older_watcher(*changes)
                slow = self.window(cls="Slow", paint_delay=20000)
                self.assertEqual(self.marks(slow)[0], "3")
                new = self.start_watcher()
                self.assertIsNotNone(old.poll(), "both run: two puffs for each window")
                self.assertIsNone(new.poll())
                self.assertEqual(self.marks(slow), (None, None), "left frosted by the old one")
                slow.close()
                time.sleep(0.5)
                w = self.window(cls="xm-nightlight-panel")
                self.assertEqual(self.marks(w)[0], "2", "nobody watches")
                wait_for(lambda: self.marks(w) == (None, None), 3, what="the fade in")
                w.close(hide_first=True)
                end = time.monotonic() + 0.4
                while time.monotonic() < end:
                    self.assertEqual(self.x._run("xdotool", "search", "--class", "^xm-puff$").stdout, "",
                                     "the old one still puffs")
                new.terminate()
                new.wait(5)

    def test_a_new_logo_alone_takes_over_too(self):
        """The running one has the old xm-logo loaded."""
        folder = self.sb.root / "older"
        folder.mkdir()
        (folder / "xm-loading").write_bytes((BIN / "xm-loading").read_bytes())
        (folder / "xm-logo").write_text((BIN / "xm-logo").read_text() + "# as it was\n")
        old = self.sb.popen("python3", str(folder / "xm-loading"), stderr=subprocess.DEVNULL)
        self.addCleanup(old.wait, 5)
        self.addCleanup(lambda: old.poll() is None and old.terminate())
        time.sleep(0.5)
        new = self.start_watcher()
        self.assertIsNotNone(old.poll())
        self.assertIsNone(new.poll())

    def test_marks_left_by_a_crashed_watcher_are_cleared(self):
        proc = self.start_watcher()
        w = self.window(cls="Slow", paint_delay=20000)
        proc.kill()
        proc.wait(5)
        self.assertEqual(self.marks(w), ("3", COVER))
        self.start_watcher()
        wait_for(lambda: self.marks(w) == (None, None), 2, what="the stale mark cleared on start")


class ClaudeOpens(XmonadCase):
    """Claude's window is empty for seconds: X fills it with its background,
    then it draws its shell, and every drawing reports the whole window. The
    frost took that for the program and was gone before the page came."""
    CLAUDE = "com.anthropic.Claude"
    marks, start_watcher = FrostedPlaceholder.marks, FrostedPlaceholder.start_watcher

    def log(self):
        f = self.sb.home / ".local/state/xm-loading.log"
        return f.read_text().splitlines() if f.exists() else []

    def test_plain_frost_until_its_page_is_there(self):
        self.start_watcher()
        start = time.monotonic()
        w = self.window(cls=self.CLAUDE, page_after=2600)   # past the 2 s every other window gets
        while time.monotonic() < start + 2.3:
            self.assertEqual(self.marks(w), ("5", COVER), f"after {time.monotonic() - start:.2f} s")
            time.sleep(0.1)
        wait_for(lambda: self.marks(w) == (None, None), 3, what="the frost to go")
        self.assertGreater(time.monotonic() - start, 2.6)
        self.assertLess(time.monotonic() - start, 4.2, "long after its page")
        line = wait_for(self.log, 5, what="the log's line")[0]
        self.assertRegex(line, r"com\.anthropic\.Claude .* page \d+, drawn \d+; detail \d+ then \d+$")

    def test_without_a_page_it_unfrosts_in_the_end(self):
        self.sb.env["XM_LOADING_PAGE_CAP"] = "4"   # 60 s
        self.start_watcher()
        start = time.monotonic()
        w = self.window(cls=self.CLAUDE, paint_delay=0, keep_painting=6000)
        time.sleep(3)
        self.assertEqual(self.marks(w), ("5", COVER))
        wait_for(lambda: self.marks(w) == (None, None), 3, what="the frost to go")
        self.assertGreater(time.monotonic() - start, 3.9)

    def test_its_dialogs_open_as_any_window(self):
        self.start_watcher()
        w = self.window(cls=self.CLAUDE, dialog=True, paint_delay=0)
        self.assertEqual(self.marks(w)[0], "3")
        wait_for(lambda: self.marks(w) == (None, None), 2, what="the frost to go")

    def test_the_log_tells_a_frost_that_went_too_early(self):
        """Another program that opens like Claude: found after the next boot."""
        self.start_watcher()
        self.window(cls="Slowpage", page_after=1200)
        line = wait_for(self.log, 6, what="the log's line")[0]
        self.assertRegex(line, r"up \d+ min, Slowpage .*; detail 0 then \d+ EARLY$")


class FirstStarts(XmonadCase):
    """Right after a boot: LibreWolf and Claude started together, everything
    slow, the Wi-Fi just up. Of 141 starts in Claude's own log, 30 took over
    10 s to load the page (the slowest 71), and the frost went at 10."""
    CLAUDE = "com.anthropic.Claude"
    marks, start_watcher = FrostedPlaceholder.marks, FrostedPlaceholder.start_watcher

    def setUp(self):
        super().setUp()
        self.start_watcher()

    def browser(self):   # its first start: a corner at first, all of it 0.9 s in, more after
        return self.window(cls="librewolf", paint_delay=130, first_paint="600x400", whole_after=900, keep_painting=1200)

    def gone(self, w):
        return self.marks(w) == (None, None)

    def test_both_at_once_each_in_its_own_time(self):
        start = time.monotonic()
        claude = self.window(cls=self.CLAUDE, page_after=4000)
        browser = self.browser()   # Claude's window gets half the size meanwhile
        self.assertEqual((self.marks(claude), self.marks(browser)), (("5", COVER), ("3", COVER)))
        wait_for(lambda: self.gone(browser), 4, what="LibreWolf's frost to go")
        self.assertEqual(self.marks(claude), ("5", COVER), "went with the other one's")
        while time.monotonic() - start < 3.8:
            self.assertEqual(self.marks(claude), ("5", COVER), "over a page not there yet")
            time.sleep(0.1)
        wait_for(lambda: self.gone(claude), 3, what="Claude's frost to go")

    def test_a_weak_connection(self):
        """Longer than the 10 s it used to get."""
        start = time.monotonic()
        claude = self.window(cls=self.CLAUDE, page_after=12000)
        while time.monotonic() - start < 11.8:
            self.assertEqual(self.marks(claude), ("5", COVER), f"bare after {time.monotonic() - start:.1f} s")
            time.sleep(0.2)
        wait_for(lambda: self.gone(claude), 3, what="the frost to go")

    def test_to_another_workspace_and_back_while_both_load(self):
        """As on 2026-12-25 15:06: LibreWolf left after 0.7 s, Claude opened
        on the next workspace and left after 6 s, its page not there."""
        browser = self.browser()
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: not browser.mapped(), what="LibreWolf hidden")
        claude = self.window(cls=self.CLAUDE, page_after=4000)
        start = time.monotonic()
        time.sleep(1)
        self.x.key("ctrl+alt+Left")
        wait_for(lambda: browser.mapped() and not claude.mapped(), what="back on LibreWolf's")
        wait_for(lambda: self.gone(browser), 3, what="LibreWolf's frost to go")
        self.assertEqual(self.marks(claude), ("5", COVER), "given up on while hidden")
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: claude.mapped(), what="back on Claude's")
        while time.monotonic() - start < 3.8:
            self.assertEqual(self.marks(claude), ("5", COVER), "came back bare, its page not there")
            time.sleep(0.1)
        wait_for(lambda: self.gone(claude), 3, what="Claude's frost to go")


@unittest.skipUnless(os.access(CLAUDE_APP, os.X_OK), "Claude isn't installed")
class RealClaude(XmonadCase):
    """The real one, a profile of its own, its connection only a socket here:
    what it draws without its page is up to its version."""
    marks, start_watcher = FrostedPlaceholder.marks, FrostedPlaceholder.start_watcher

    def claude(self, port):
        self.start_watcher()
        p = self.sb.popen(CLAUDE_APP, f"--proxy-server=http://127.0.0.1:{port}", "--disable-gpu",
                          f"--user-data-dir={self.sb.home}/claude", start_new_session=True,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait, 5)
        self.addCleanup(lambda: os.killpg(p.pid, signal.SIGKILL))
        find = lambda: self.x._run("xdotool", "search", "--onlyvisible", "--class", "com.anthropic.Claude").stdout.split()
        w = wait_for(find, 30, 0.02, what="its window")[0]
        wait_for(lambda: self.x.prop(w, "_XM_LOADING") == "5", 2, 0.02, what="its frost")
        return w

    def setUp(self):
        super().setUp()
        self.socket = socket.create_server(("127.0.0.1", 0))   # takes connections, never answers
        self.addCleanup(self.socket.close)

    def test_offline_its_error_shows(self):
        port = self.socket.getsockname()[1]
        self.socket.close()   # refused at once
        w = self.claude(port)
        wait_for(lambda: self.x.prop(w, "_XM_LOADING") is None, 12, what="the frost to go off its error page")

    def test_a_connection_that_hangs_stays_frosted(self):
        """Its window is all white then: bare after 10 s."""
        w = self.claude(self.socket.getsockname()[1])
        time.sleep(11.5)
        self.assertEqual(self.x.prop(w, "_NET_WM_WINDOW_OPACITY"), COVER)


class ClosePuff(XmonadCase):
    """Where a program closes its window, a frost puff (xm-loading) shows and
    fades out; a window xmonad hides (workspace, behind fullscreen) has none."""

    def setUp(self):
        super().setUp()
        proc = self.sb.popen(str(BIN / "xm-loading"))
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        time.sleep(0.5)

    def puffs(self):
        return self.x._run("xdotool", "search", "--class", "^xm-puff$").stdout.split()

    def opened_dock(self, **kw):
        """A bar or tray open for good: its opening pane is a puff too."""
        w = dock(self, **kw)
        wait_for(lambda: self.x.prop(w.id, "_XM_LOADING") is None and not self.puffs(), 3, what="it to open")
        return w

    def saw_puff(self, action, within=0.4):
        action()
        end = time.monotonic() + within
        while time.monotonic() < end:
            if self.puffs():
                return True
        return False

    def test_a_program_closing_its_window_puffs(self):
        w = self.window(cls="Closing")
        i = w.info()
        self.assertTrue(self.saw_puff(lambda: w.close(hide_first=True)), "no puff where it closed")
        p = self.x.info(int(self.puffs()[0]))
        b = i["border"]
        # x, y: the outer corner (where the border starts); the puff covers the border too
        self.assertEqual((p["x"], p["y"], p["width"], p["height"]),
                         (i["x"], i["y"], i["width"] + 2 * b, i["height"] + 2 * b), "not where it was")
        wait_for(lambda: not self.puffs(), 1, what="the puff to fade and go")

    def two_closing_at_once(self, **kw):
        """Most puffs seen together, for each of six pairs. As xmonad takes in
        the first one's closing it shows again every window it still has, the
        other one too, already hidden by its program."""
        most = []
        for n in range(6):
            pair = [self.window(cls=f"Pair{i}", closes_after=0, **kw) for i in (1, 2)]
            wait_for(lambda: all(self.x.prop(w.id, "_XM_LOADING") is None for w in pair) and not self.puffs(),
                     4, what="both open")
            self.sb.run("python3", "-c", ASK_ALL, *[str(w.id) for w in pair], check=True)
            seen, end = 0, time.monotonic() + 0.5
            while time.monotonic() < end:
                seen = max(seen, len(self.puffs()))
            most.append(seen)
            for w in pair:
                w.close()
        return most

    def test_two_closing_at_once_both_puff(self):
        """At a shut down every window closes at once: the second one's puff
        was missing about every fifth time."""
        self.assertEqual(self.two_closing_at_once(), [2] * 6)

    def test_two_hiding_at_once_both_puff(self):
        """The same, the windows not destroyed yet: heavy programs, the tray's."""
        self.assertEqual(self.two_closing_at_once(to_tray=True), [2] * 6)

    def test_destroyed_while_shown_puffs_too(self):
        w = self.window(cls="Closing")
        self.assertTrue(self.saw_puff(w.close))

    def test_switching_workspace_does_not_puff(self):
        w = self.window(cls="Staying")
        self.addCleanup(w.close)
        self.assertFalse(self.saw_puff(lambda: self.x.key("ctrl+alt+Right")))
        self.assertFalse(w.mapped())

    def test_windows_hidden_behind_fullscreen_do_not_puff(self):
        behind = self.window(cls="Behind")
        self.addCleanup(behind.close)
        video = self.window(cls="Video")
        self.addCleanup(video.close)
        self.assertFalse(self.saw_puff(lambda: video.fullscreen(True), within=0.6))
        wait_for(lambda: not behind.mapped(), what="the window behind hidden")

    def test_leaving_a_fullscreen_window_does_not_puff(self):
        """Ctrl+Alt+Right away from a fullscreen video puffed over the whole
        screen: LibreWolf's unmap came 10 ms before its iconic mark (see
        LateMarks for that race, which this stand-in doesn't lose)."""
        video = self.window(cls="Video")
        self.addCleanup(video.close)
        video.fullscreen(True)
        wait_for(lambda: self.is_fullscreen(video), what="fullscreen")
        time.sleep(0.3)
        self.assertFalse(self.saw_puff(lambda: self.x.key("ctrl+alt+Right"), within=0.6))
        self.assertFalse(video.mapped())

    def test_the_help_window_and_net_panel_do_not_puff(self):
        """They fade themselves out (their toggle part): a dark window, a
        frame of sharp desktop, then a puff was a blink."""
        for cls in ("xm-keys", "xm-netwatch", "xm-nightlight-panel", "xm-theme-panel"):
            with self.subTest(cls=cls):
                w = self.window(cls=cls)
                self.assertFalse(self.saw_puff(lambda: w.close(hide_first=True)))


    def test_the_bar_closing_puffs_once_with_the_tray(self):
        """Alt+B kills the bar, then the tray inside it: one pane, not the
        tray's tint twice over the bar's."""
        bar = self.opened_dock(cls="xmobar", size="400x24")
        tray = self.opened_dock(cls="panel", size="64x24")
        i = bar.info()
        self.assertTrue(self.saw_puff(bar.close), "no puff where the bar closed")
        p = self.x.info(int(self.puffs()[0]))
        self.assertEqual((p["x"], p["y"], p["width"], p["height"]), (i["x"], i["y"], i["width"], i["height"]))
        tray.close()
        end, most = time.monotonic() + 0.2, 0
        while time.monotonic() < end:
            most = max(most, len(self.puffs()))
        self.assertEqual(most, 1, "the tray puffed over the bar's puff")

    def test_windows_take_the_bars_space_after_its_puff(self):
        """Alt+B: the window below grew at once and lay under the fading
        puff. Now the bar hides and puffs, and frees its space as it quits."""
        w = self.window(cls="Tiled")
        bar = self.opened_dock(cls="xmobar", size="400x30", strut_bottom=30)
        tray = self.opened_dock(cls="panel", size="64x30")
        wait_for(lambda: w.info()["height"] < SCREEN[1] - 30, what="room for the bar")
        with_bar = w.info()["height"]
        hide = self.sb.popen(str(BIN / "xm-bar"), "hide")
        self.addCleanup(hide.wait, 5)
        seen = None
        end = time.monotonic() + 0.2
        while time.monotonic() < end and seen is None:
            if self.puffs():
                seen = w.info()["height"]
        self.assertIsNotNone(seen, "no puff as the bar hid")
        self.assertEqual(seen, with_bar, "the window grew under the puff")
        self.assertEqual(len(self.puffs()), 1, "the tray puffed over the bar's")
        bar.close(), tray.close()   # what xm-bar's pkill does in the session
        wait_for(lambda: w.info()["height"] > with_bar, what="the window to take the space")

    def test_neighbours_move_in_after_the_puff(self):
        """They moved in at once and lay under the fading puff. Focus moves
        on at once; the place is held by an invisible stand-in that goes."""
        stays = self.window(cls="Stays")
        closes = self.window(cls="Closes")   # the newest: focused
        before = stays.info()
        start = time.monotonic()
        self.assertTrue(self.saw_puff(lambda: closes.close(hide_first=True)), "no puff")
        self.assertEqual(stays.info()["width"], before["width"], "moved in under the puff")
        wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") == stays.id, 0.15,
                 what="focus on the window left, at once")
        wait_for(lambda: stays.info()["width"] > before["width"], 1, what="the neighbour to move in")
        self.assertGreaterEqual(time.monotonic() - start, 0.25, "before the puff was gone")
        clients = self.x._run("xprop", "-root", "_NET_CLIENT_LIST").stdout
        self.assertEqual(clients.count("0x"), 1, f"the stand-in stayed: {clients}")

    def test_the_bar_hidden_for_fullscreen_does_not_puff(self):
        """xm-bar hides it while a video is fullscreen: it didn't close."""
        bar = self.opened_dock(cls="xmobar", size="400x24")
        self.assertFalse(self.saw_puff(bar.hide), "a puff where the bar only hid")
        bar.hide(show=True)
        wait_for(lambda: bar.mapped(), what="shown again")
        self.assertTrue(self.saw_puff(bar.close), "no puff when it closed after coming back")


def dock(case, **kw):
    """A bar or tray: a dock window, which xmonad shows but doesn't manage."""
    w = Window(case.x, window_type="dock", **kw)
    case.addCleanup(w.close)
    wait_for(w.mapped, what="xmonad to show the dock")
    time.sleep(0.1)
    return w


class LateMarks(unittest.TestCase):
    """xm-loading against an Xvfb with no xmonad, the test playing its part:
    a shown window is unmapped, and only later marked hidden (iconic) or
    closed (_XM_CLOSING). xmonad marks a window iconic after it unmaps it;
    a fullscreen LibreWolf's mark came 10 ms late, xm-loading read "not
    iconic" as the unmap came and puffed on every workspace switch."""

    def setUp(self):
        self.sb = Sandbox()
        self.addCleanup(self.sb.cleanup)
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        self.w = Window(self.x, cls="Late")
        self.addCleanup(self.w.close)
        wait_for(self.w.mapped, what="the window shown")
        self.set(self.w.id, "WM_STATE", "1,0")   # as xmonad shows it
        proc = self.sb.popen(str(BIN / "xm-loading"))   # finds it shown: tracks it
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        time.sleep(0.5)

    def set(self, wid, name, value):
        self.x._run("xprop", "-id", str(wid), "-f", name, "32c", "-set", name, value)

    def puffs(self):
        return self.x._run("xdotool", "search", "--class", "^xm-puff$").stdout.split()

    def unmap_then_mark(self, name, value):
        """True if a puff showed within 0.4 s."""
        self.x._run("xdotool", "windowunmap", str(self.w.id))
        time.sleep(0.05)
        self.set(self.w.id, name, value)
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            if self.puffs():
                return True
        return False

    def test_hidden_late_does_not_puff(self):
        self.assertFalse(self.unmap_then_mark("WM_STATE", "3,0"), "puffed for a window xmonad hid")

    def test_closed_late_puffs(self):
        self.assertTrue(self.unmap_then_mark("_XM_CLOSING", "1"), "no puff for a window its program closed")


class MenuShadow(XmonadCase):
    """Your picom.conf on a white wallpaper: see-through menus and tooltips
    (the Claude app's rounded spell-check menu) draw their own shadow, so
    picom adds none (a square second border around the menu); other windows,
    and opaque menus, keep picom's."""

    def setUp(self):
        super().setUp()
        white = self.sb.root / "white.png"
        from PIL import Image
        Image.new("RGB", (8, 8), (255, 255, 255)).save(white)
        subprocess.run(["/usr/bin/feh", "--no-fehbg", "--bg-tile", str(white)], env=self.sb.env)
        picom = subprocess.Popen(["/usr/bin/picom", "--backend", "xrender", "--config",
                                  str(TESTS.parent / "config/picom/picom.conf"), "--no-vsync"],
                                 env=self.sb.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(picom.wait, 5)
        self.addCleanup(picom.terminate)
        time.sleep(1.5)

    def shadow_left_of(self, **kw):
        """Brightness 2 px left of the window, in the gap: below 255 is shadow."""
        w = self.window(cls="M", colour="303030", paint_delay=0, **kw)
        self.addCleanup(w.close)
        time.sleep(0.5)
        i = w.info()
        return self.x.pixel(i["x"] - 2, i["y"] + 200)[0]

    def test_see_through_menu_has_no_shadow_from_picom(self):
        self.assertEqual(self.shadow_left_of(argb=True, window_type="popup_menu"), 255)

    def test_see_through_tooltip_has_none_either(self):
        self.assertEqual(self.shadow_left_of(argb=True, window_type="tooltip"), 255)

    def test_normal_windows_keep_their_shadow(self):
        self.assertLess(self.shadow_left_of(argb=True), 240)

    def test_opaque_menus_keep_their_shadow(self):
        self.assertLess(self.shadow_left_of(argb=False, window_type="popup_menu"), 240)


PLAYERCTL_STATUS = LOG_STUB + '[ -n "$XM_PLAYERS" ] && printf "%s\\n" "$XM_PLAYERS"\nexit 0\n'


class HeldToggle(XmonadCase):
    """The real help window: brought over from another workspace by a press
    still held, the key's repeats closed it again at once."""
    real = ("xm-keys-hold",)

    def visible(self):
        return self.x._run("xdotool", "search", "--onlyvisible", "--classname", "^xm-keys$").stdout.split()

    def test_holding_the_keys_that_brought_it(self):
        self.x.key("alt+slash")
        w = int(wait_for(self.visible, 10, what="the help window")[0])
        time.sleep(0.5)   # keys up: the next press would close it
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1, what="the next workspace")
        time.sleep(0.3)
        self.x._run("xdotool", "keydown", "alt+slash")
        try:
            wait_for(lambda: self.x.desktop_of(w) == 1, 2, what="brought here")
            time.sleep(1.5)   # held past X's repeat delay: Xvfb repeats the press itself
            self.assertTrue(self.visible(), "closed by the held key's repeats")
        finally:
            self.x._run("xdotool", "keyup", "alt+slash")
        time.sleep(0.6)
        self.assertTrue(self.visible(), "gone when the keys came up")
        self.x.key("alt+slash")   # a new press still closes it
        wait_for(lambda: not self.visible(), 3, what="closed by a new press")


class OpenedFullscreen(XmonadCase):
    """A program that asks for fullscreen before its window opens (a game, a
    player started fullscreen): it was tiled with the flag set, and its own
    fullscreen key then did nothing."""

    def test_goes_fullscreen(self):
        w = self.window(cls="mpv", fullscreen_before_map=True)
        wait_for(lambda: self.is_fullscreen(w), what="fullscreen")

    def test_claude_and_terminator_still_tile(self):
        w = self.window(cls="com.anthropic.Claude", fullscreen_before_map=True)
        time.sleep(0.3)
        self.assertFalse(self.is_fullscreen(w))
        self.assertEqual(w.info()["border"], 3)


class MonitorGoesAway(unittest.TestCase):
    """The second monitor unplugged: what was on it can still be reached."""

    def test_its_windows_stay_on_their_workspace(self):
        sb = Sandbox()
        self.addCleanup(sb.cleanup)
        x = Xvfb(sb, size=(2 * SCREEN[0], SCREEN[1]))
        self.addCleanup(x.stop)
        x._run("xrandr", "--setmonitor", "A", f"{SCREEN[0]}/500x{SCREEN[1]}/300+0+0", "screen")
        x._run("xrandr", "--setmonitor", "B", f"{SCREEN[0]}/500x{SCREEN[1]}/300+{SCREEN[0]}+0", "none")
        xm = Xmonad(x)
        self.addCleanup(xm.stop)
        x.key("alt+e")
        wait_for(lambda: x.current_ws() == 1, what="the second monitor")
        w = Window(x, cls="Far")
        self.addCleanup(w.close)
        wait_for(lambda: x.desktop_of(w.id) == 1 and w.info()["x"] >= SCREEN[0], what="the window over there")
        x._run("xrandr", "--delmonitor", "B")
        x._run("xrandr", "--delmonitor", "A")
        x._run("xrandr", "--setmonitor", "A", f"{SCREEN[0]}/500x{SCREEN[1]}/300+0+0", "screen")
        xm.restart()   # postswitch does, after every layout change
        self.assertEqual(x.desktop_of(w.id), 1)
        if x.current_ws() != 1:
            x.key("ctrl+alt+Right")
        wait_for(lambda: x.current_ws() == 1 and w.mapped() and w.info()["x"] + w.info()["width"] <= SCREEN[0],
                 what="the window on the monitor left")


class IdleDim(XmonadCase):
    """xm-dim idle (xss-lock, after 5 min idle): dims, unless a video plays
    or a window covers the screen. Never dims or locks during video; does
    with music, and with Claude or Terminator (fullscreen flag, but tiled)."""

    def setUp(self):
        super().setUp()
        light = self.sb.root / "sys/class/backlight/amdgpu_bl1"
        light.mkdir(parents=True)
        self.level = light / "brightness"
        self.level.write_text("100000\n")
        self.sb.env["XM_SYS"] = str(self.sb.root / "sys")
        self.sb.stub("brightnessctl", BRIGHTNESS_SYSFS.replace("FILE", str(self.level)))
        self.sb.stub("playerctl", PLAYERCTL_STATUS)
        self.sb.unstub("xm-dim")   # the real one
        (self.sb.realbin / "xm-dim").symlink_to(TESTS.parent / "xmonad/bin/xm-dim")

    def idle(self, players=""):
        """'dimmed' or 'skipped'"""
        self.sb.env["XM_PLAYERS"] = players
        self.sb.clear_calls()
        proc = self.sb.popen("xm-dim", "idle")
        try:
            v = wait_for(lambda: ("dimmed" if self.level.read_text().strip() == "10000"
                                  else "skipped" if proc.poll() is not None else None),
                         what="xm-dim to dim or skip")
        finally:
            proc.terminate()
            proc.wait(5)
        if v == "skipped":
            self.assertIn("xset s reset", self.sb.calls())
        return v

    def test_tiled_claude_with_its_fullscreen_flag_still_dims(self):
        w = self.window(cls="com.anthropic.Claude", fullscreen_at_map=True)
        self.assertIn("_NET_WM_STATE_FULLSCREEN", self.x.prop(w.id, "_NET_WM_STATE") or "")
        self.assertEqual(self.idle(), "dimmed")

    def test_fullscreen_video_window_does_not(self):
        w = self.window(cls="mpv", fullscreen_at_map=True)
        wait_for(lambda: self.is_fullscreen(w), what="fullscreen")
        self.assertEqual(self.idle(), "skipped")

    def test_browser_video_does_not(self):
        self.window()
        self.assertEqual(self.idle("librewolf Playing"), "skipped")

    def test_keep_awake_does_not(self):
        self.window()
        self.sb.run("xm-dim", "awake", check=True)
        self.assertEqual(self.idle(), "skipped")
        self.sb.run("xm-dim", "awake", check=True)
        self.assertEqual(self.idle(), "dimmed")

    def test_activity_puts_the_brightness_back(self):
        """xss-lock kills it (TERM) on activity: the brightness from before."""
        self.window()
        self.sb.clear_calls()
        proc = self.sb.popen("xm-dim", "idle")
        wait_for(lambda: self.level.read_text().strip() == "10000", what="dimmed")
        proc.terminate()
        proc.wait(5)
        self.assertEqual(self.level.read_text().strip(), "100000")

    def test_music_alone_does(self):
        self.window()
        self.assertEqual(self.idle("spotify Playing\nfirefox Paused"), "dimmed")

    def test_video_player_in_a_window_does_not(self):
        # GNOME's Video Player and Celluloid: MPRIS names whose short form
        # ("org", "io") says nothing; the full name is matched.
        self.window()
        for player in ("org.gnome.Showtime Playing", "io.github.celluloid_player.Celluloid Playing",
                       "firefox.instance_1_42 Playing"):
            with self.subTest(player=player):
                self.assertEqual(self.idle(player), "skipped")
        self.assertEqual(self.idle("org.gnome.Showtime Paused"), "dimmed")


if __name__ == "__main__":
    unittest.main()
