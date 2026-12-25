"""The sign (xm-logo): the Haskell logo drawn, GHCi's prompt under it. One
size everywhere, the logo as wide as its prompt; over a program slow to start
(xm-loading), through a real picom in a hidden Xvfb screen. The welcome and
goodbye screens' own part is in test_splash.py."""
import importlib.machinery
import importlib.util
import os
import re
import signal
import subprocess
import time
import unittest
from pathlib import Path

from PIL import ImageGrab

from test_workspace_zoom import ThroughPicom
from test_xmonad import XmonadCase, top_first
from xmtest import BIN, Window, wait_for

CLAUDE = "com.anthropic.Claude"
LIBREWOLF = "/usr/share/librewolf/librewolf"
DARK, LILAC = (0x45, 0x3a, 0x62), (0x8f, 0x4e, 0x8b)


def load_logo():
    loader = importlib.machinery.SourceFileLoader("xm_logo", str(BIN / "xm-logo"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("xm_logo", loader))
    loader.exec_module(mod)
    return mod


class Drawing(unittest.TestCase):
    def setUp(self):
        import cairo
        self.cairo, self.mod = cairo, load_logo()

    def drawn(self, prompt, what, size=(700, 500), letters=24):
        """The box (left, top, right, bottom) of what is drawn on a clear picture."""
        from PIL import Image
        surf = self.cairo.ImageSurface(self.cairo.FORMAT_ARGB32, *size)
        cr = self.cairo.Context(surf)
        sign = self.mod.place(cr, (0, 0, *size), prompt, letters)
        what(cr, sign)
        surf.flush()
        return Image.frombytes("RGBA", size, bytes(surf.get_data()), "raw", "RGBA", surf.get_stride()).getbbox(), sign

    def test_the_logo_is_as_wide_as_its_prompt(self):
        for prompt in [*self.mod.PROMPTS.values(), *map(self.mod.load, (CLAUDE, "TelegramDesktop", "Terminator"))]:
            for letters in (14, 24, 48):   # small, 1080, 4K
                with self.subTest(prompt=prompt, letters=letters):
                    def line(cr, sign):
                        self.mod.draw_prompt(cr, sign)
                        self.mod.draw_cursor(cr, sign)
                    logo, sign = self.drawn(prompt, lambda cr, sign: self.mod.draw_logo(cr, sign.box), (1400, 900), letters)
                    text, _ = self.drawn(prompt, line, (1400, 900), letters)
                    self.assertLessEqual(abs(logo[0] - text[0]), letters / 8 + 1, "the left edges")
                    self.assertLessEqual(abs(logo[2] - text[2]), 1, "the logo's right edge and the cursor's")
                    self.assertGreater(text[1], logo[3], "not under it")

    def test_nothing_is_drawn_outside_its_extent(self):
        """xm-splash redraws only that, and xm-loading's window is that big."""
        for logo in (0.1, 0.3, 0.6, 0.8, 1):
            for light in (False, True):
                def all_of_it(cr, sign):
                    self.mod.draw_loading(cr, sign.box, logo, light)
                    self.mod.draw_loading(cr, sign.box, (logo,) * 3, light)
                    self.mod.draw_prompt(cr, sign, light=light)
                    self.mod.draw_cursor(cr, sign, light=light)
                box, sign = self.drawn(":load Claude", all_of_it)
                x, y, w, h = self.mod.extent(sign)
                self.assertTrue(x <= box[0] and y <= box[1] and box[2] <= x + w and box[3] <= y + h, (box, (x, y, w, h)))

    def test_every_prompt_is_a_ghci_command(self):
        """`:command thing`, in commands GHCi has."""
        for prompt in [*self.mod.PROMPTS.values(), self.mod.load(CLAUDE)]:
            self.assertRegex(prompt, r"^:(load|reload|quit) \w+$")
        self.assertEqual(set(self.mod.PROMPTS), {"welcome", "logout", "reboot", "poweroff"})

    def test_a_program_s_name_from_its_window(self):
        for cls, name in ((CLAUDE, "Claude"), ("TelegramDesktop", "Telegram"), ("librewolf", "LibreWolf"),
                          ("org.gnome.Nautilus", "Nautilus"), ("mpv", "Mpv"), ("btop", "Btop"), ("", "Program"),
                          ("Xdg-desktop-portal-gtk", "Files"), ("firefox_firefox", "Firefox"), ("Mlightcad-studio", "Mlightcad-studio"),
                          ("Averyveryverylongname", "Averyveryverylongn")):
            self.assertEqual(self.mod.load(cls), f":load {name}")

    def test_both_loops_have_no_jump(self):
        for style, step in (("drawn", 0.03), ("lit", 0.06)):
            with self.subTest(style=style):
                looks = [self.mod.loading_at(n / 100, style) for n in range(1200)]
                logos = [l[0] if style == "lit" else (l[0],) for l in looks]
                self.assertLess(max(abs(x - y) for a, b in zip(logos, logos[1:]) for x, y in zip(a, b)), step, "it jumped")
                for each in zip(*logos):
                    self.assertGreater(max(each), 0.999, "never whole")
                    self.assertLess(min(each[300:]), self.mod.FAINT + 0.001, "never gone, or faint")
                typed = [l[1] for l in looks]
                self.assertEqual(typed, sorted(typed), "typed again")
                self.assertEqual({l[2] for l in looks[300:]}, {True, False}, "the cursor doesn't blink")

    def test_lit_one_after_the_other(self):
        """The colours in the logo's order, each round alike."""
        for turn in (0, 3):
            looks = [self.mod.loading_at(turn * self.mod.TURN_S + n / 100, "lit")[0] for n in range(180)]
            peaks = [max(range(180), key=lambda n: looks[n][c]) for c in range(3)]
            self.assertEqual(peaks, sorted(set(peaks)), "not in turn")

    def test_the_program_there_it_finishes(self):
        """Drawn: to the end or undrawn to the end, never stopped in between.
        Lit: the round, all faint again."""
        mod = self.mod
        turn = mod.DRAW_S + mod.HOLD_S + mod.UNDRAW_S + mod.PAUSE_S
        for n in range(700):
            t = n / 100
            end = mod.finished_at(t, "drawn")
            before, after = mod.loading_at(t, "drawn")[0], mod.loading_at(end, "drawn")[0]
            self.assertTrue(0 <= end - t <= mod.DRAW_S + 1e-6, (t, end))
            self.assertLess(min(after, 1 - after), 1e-6, f"half drawn at {end}, asked at {t}")
            part = t % turn
            if 0.01 < part < mod.DRAW_S:
                self.assertGreaterEqual(after, before, "undrawn instead")
            elif mod.DRAW_S + mod.HOLD_S < part:
                self.assertLessEqual(after, before, "drawn instead")
            end = mod.finished_at(t, "lit")
            self.assertTrue(0 <= end - t <= mod.TURN_S, (t, end))
            if end > mod.FAINT_IN_S:
                self.assertLess(max(mod.loading_at(end, "lit")[0]), mod.FAINT + 0.001, f"still lit at {end}, asked at {t}")

    def test_both_draw_it_from_the_one_file(self):
        for script in ("xm-splash", "xm-loading"):
            src = (BIN / script).read_text()
            self.assertIn('"xm-logo")', src)
            self.assertNotRegex(src, r"(?m)^LOGO = |λ>", f"{script} has its own")


class SignCase(ThroughPicom):
    real = ("xm-loading",)

    env = {}

    def setUp(self):
        super().setUp()
        for pid in self.sb.left_running():   # xmonad's own, started without env
            if b"xm-loading" in Path(f"/proc/{pid}/cmdline").read_bytes():
                os.kill(pid, signal.SIGTERM)
        time.sleep(0.2)
        self.sb.env.update(self.env)
        proc = self.sb.popen("xm-loading")
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        time.sleep(0.5)

    def sign(self):
        out = self.x._run("xdotool", "search", "--onlyvisible", "--class", "^xm-sign$").stdout.split()
        self.assertLessEqual(len(out), 1, "two signs")
        return int(out[0]) if out else None

    def frosted(self, w):
        return self.x.prop(w.id, "_XM_LOADING") is not None

    def slow(self, **kw):
        return self.window(cls=CLAUDE, page_after=kw.pop("page_after", 20000), **kw)

    def centre(self, wid):
        i = self.x.info(wid)
        return tuple(i[at] + i["border"] + i[size] / 2 for at, size in (("x", "width"), ("y", "height")))

    def in_the_middle(self, sign, w):
        return all(abs(a - b) <= 1 for a, b in zip(self.centre(sign), self.centre(w.id)))


class SlowStart(SignCase):
    def test_shows_and_finishes(self):
        w = self.slow(page_after=2500)
        sign = wait_for(self.sign, 0.5, 0.02, what="the sign, as the window opens")
        self.assertTrue(self.in_the_middle(sign, w))
        time.sleep(1.4)
        i = self.x.info(sign)
        box = (i["x"], i["y"], i["x"] + i["width"], i["y"] + i["height"])
        seen = {c for _, c in ImageGrab.grab(bbox=box, xdisplay=self.x.display).getcolors(1 << 20)}
        for colour in (DARK, LILAC):
            self.assertIn(colour, seen, "no logo in it")
        wait_for(lambda: not self.frosted(w), 4, what="the frost to go")
        wait_for(lambda: self.sign() is None, 2.4, what="the sign to finish")
        log = self.sb.home / ".local/state/xm-loading.log"
        self.assertRegex(wait_for(lambda: log.exists() and log.read_text(), 5, what="the log"), r", sign \d+,")

    def test_clicks_and_the_mouse_go_through_it(self):
        w = self.slow()
        sign = wait_for(self.sign, 3, what="the sign")
        x, y = map(round, self.centre(sign))
        self.x._run("xdotool", "mousemove", str(x), str(y))
        under = self.x._run("xdotool", "getmouselocation", "--shell").stdout
        self.assertEqual(int(re.search(r"WINDOW=(\d+)", under)[1]), w.id)

    def test_only_over_its_own_window(self):
        """Under pop-ups and any window over its own, however they come and go."""
        w = self.slow()
        sign = wait_for(self.sign, 3, what="the sign")
        dialog = self.window(cls="Dialog", dialog=True, paint_delay=0)
        popup = Window(self.x, cls="Dunst", size="300x100", popup=True, window_type="notification")
        self.addCleanup(popup.close)
        for focus in (None, w, dialog):
            if focus:
                focus.activate()
                time.sleep(0.3)
            order = [i for i in top_first(self.x) if i in (popup.id, dialog.id, sign, w.id)]
            self.assertEqual(order, [popup.id, dialog.id, sign, w.id])

    def test_moves_with_its_window(self):
        w = self.slow()
        sign = wait_for(self.sign, 3, what="the sign")
        before = self.centre(sign)
        self.window(cls="Next", paint_delay=0)
        wait_for(lambda: self.in_the_middle(sign, w), 2, what="the sign in the middle again")
        self.assertNotEqual(self.centre(sign), before)

    def test_hidden_with_its_workspace_and_back(self):
        self.slow()
        wait_for(self.sign, 3, what="the sign")
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.sign() is None, 1, what="the sign gone: over another workspace")
        time.sleep(0.5)
        self.assertIsNone(self.sign())
        self.x.key("ctrl+alt+Left")
        wait_for(self.sign, 2, what="the sign back")

    def test_gone_when_the_window_closes(self):
        for hide_first in (True, False):
            with self.subTest(hide_first=hide_first):
                w = self.slow()
                wait_for(self.sign, 3, what="the sign")
                w.close(hide_first=hide_first)
                wait_for(lambda: self.sign() is None, 0.5, what="the sign gone")

    def test_a_window_too_small_gets_none(self):
        w = self.window(cls="Small", dialog=True, size="300x200", paint_delay=20000)
        end = time.monotonic() + 1.3
        while time.monotonic() < end:
            self.assertIsNone(self.sign())
        self.assertTrue(self.frosted(w))

    def test_other_programs_only_when_they_are_slow(self):
        w = self.window(cls="Quick", paint_delay=0)
        end = time.monotonic() + 1.3
        while time.monotonic() < end:
            self.assertIsNone(self.sign())
        self.assertFalse(self.frosted(w))
        w.close()
        start = time.monotonic()
        self.window(cls="Slow", paint_delay=20000)
        wait_for(self.sign, 3, 0.02, what="the slow one's sign")
        self.assertGreater(time.monotonic() - start, 0.8)


class EveryProgram(SignCase):
    """The experiment, off by default: SIGN_ALL."""
    env = {"XM_LOADING_SIGN_ALL": "1"}

    def finishing(self):
        """A window whose frost has gone while its logo is still being drawn:
        any program quick to start."""
        w = self.window(cls="Quick", paint_delay=0)
        sign = wait_for(self.sign, 3, what="the sign")
        wait_for(lambda: not self.frosted(w), 3, 0.01, what="the frost to go")
        self.assertEqual(self.sign(), sign, "it went with the frost, half drawn")
        return w, sign

    def test_the_frost_goes_first_then_the_logo_finishes(self):
        w, sign = self.finishing()
        i = self.x.info(sign)
        box = (i["x"], i["y"], i["x"] + i["width"], i["y"] + i["height"])
        # its lilac, down to ~60%: whole for a frame or two only, then it fades
        # (the logo's other purples are bluer, faint or fading too)
        near = lambda c: c[0] - c[1] > 40 and c[0] >= c[2] - 2
        most, end = 0, time.monotonic() + 3
        while self.sign() and time.monotonic() < end:
            seen = ImageGrab.grab(bbox=box, xdisplay=self.x.display).getcolors(1 << 20)
            most = max(most, sum(n for n, c in seen if near(c)))
        self.assertIsNone(self.sign(), "never went")
        whole = 20 * ((i["width"] - 103) / 18.2) ** 2   # its two bars: 20 of the logo's square units
        self.assertGreater(most, whole * 0.8, "faded before it had finished")
        self.assertFalse(self.frosted(w))

    def test_closed_or_hidden_while_it_finishes(self):
        for how in ("closed", "hidden"):
            with self.subTest(how=how):
                w, _ = self.finishing()
                if how == "closed":
                    w.close(hide_first=True)
                else:
                    self.x.key("ctrl+alt+Right")
                wait_for(lambda: self.sign() is None, 0.4, 0.02, what="the sign gone")

    def test_a_dialog_only_when_it_is_slow(self):
        """No program starting: a file chooser had it each time."""
        w = self.window(cls="Chooser", dialog=True, size="900x700", paint_delay=0)
        end = time.monotonic() + 1.2
        while time.monotonic() < end:
            self.assertIsNone(self.sign())
        self.assertFalse(self.frosted(w))
        w.close()
        start = time.monotonic()
        self.window(cls="Chooser", dialog=True, size="900x700", paint_delay=20000)
        wait_for(self.sign, 3, 0.02, what="the slow one's sign")
        self.assertGreater(time.monotonic() - start, 0.8)

    def test_two_programs_at_once_have_one_each(self):
        a, b = self.window(cls="One", paint_delay=20000), self.window(cls="Two", paint_delay=20000)
        find = lambda: self.x._run("xdotool", "search", "--onlyvisible", "--class", "^xm-sign$").stdout.split()
        self.assertTrue(wait_for(find, 0.5, 0.02, what="a sign at once"))
        wait_for(lambda: len(find()) == 2, 1, what="both signs")
        for w in (a, b):
            wait_for(lambda: sum(self.in_the_middle(int(s), w) for s in find()) == 1, 1, what="one in each")


class DrawnAsItWas(SignCase):
    """The other look: XM_LOADING_LOGO=drawn, the pen's."""
    env = {"XM_LOADING_SIGN_ALL": "1", "XM_LOADING_LOGO": "drawn"}
    finishing = EveryProgram.finishing
    test_the_frost_goes_first_then_the_logo_finishes = EveryProgram.test_the_frost_goes_first_then_the_logo_finishes


class Ghosts(SignCase):
    """Programs that look loaded and aren't: their window is drawn, nearly
    empty, long before what it is to show. Which ones: learned from the log."""
    env = {"XM_LOADING_GHOST_CAP": "3"}

    def log_file(self):
        return self.sb.home / ".local/state/xm-loading.log"

    def known(self, *openings, name="Ghosty", size="1890x1020"):
        """The log says it opened so: (cells as the frost went, 2 s later)."""
        self.log_file().parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_file(), "a") as f:
            for first, later in openings:
                f.write(f"2026-12-25 12:00:00 up 9 min, {name} {size}: {size} 0, drawn 300; detail {first} then {later}\n")

    def held(self, w, until):
        while time.monotonic() < until:
            self.assertTrue(self.frosted(w), "the frost went, nothing there")
            time.sleep(0.05)

    def test_frost_and_logo_until_it_is_really_there(self):
        self.known((3, 60), (150, 150))
        start = time.monotonic()
        w = self.window(cls="Ghosty", page_after=1700)
        self.assertTrue(wait_for(self.sign, 0.5, 0.02, what="the logo at once"))
        self.held(w, start + 1.6)
        wait_for(lambda: not self.frosted(w), 2, what="the frost to go")
        self.assertRegex(wait_for(lambda: "ghost" in self.log_file().read_text() and self.log_file().read_text(),
                                  4, what="the log"), r", ghost \d+, drawn")

    def test_a_new_one_is_learned_from_its_first_start(self):
        first = self.window(cls="Newghost", page_after=1200)
        wait_for(lambda: not self.frosted(first), 1.1, what="the frost to go: nobody knows it yet")
        wait_for(lambda: self.log_file().exists() and "EARLY" in self.log_file().read_text(), 5, what="the log's line")
        first.close()
        start = time.monotonic()
        again = self.window(cls="Newghost", page_after=1200)
        self.assertTrue(wait_for(self.sign, 0.5, 0.02, what="the logo at once"))
        self.held(again, start + 1.1)
        wait_for(lambda: not self.frosted(again), 2, what="the frost to go")

    def test_nothing_comes_so_it_goes_in_the_end(self):
        self.known((3, 60))
        start = time.monotonic()
        w = self.window(cls="Ghosty", paint_delay=0)
        self.held(w, start + 2.8)
        wait_for(lambda: not self.frosted(w), 1.5, what="the frost to go")

    def test_a_terminal_and_small_windows_are_none(self):
        self.known((1, 1), (0, 2), (1, 59), name="Terminal")
        self.known((3, 60))
        for kw in ({"cls": "Terminal"}, {"cls": "Ghosty", "dialog": True, "size": "1200x900"},):
            with self.subTest(**kw):
                w = self.window(paint_delay=0, **kw)
                wait_for(lambda: not self.frosted(w), 1.1, what="the frost to go")
                self.assertIsNone(self.sign())
                w.close()

    def title(self, w, title):
        self.x._run("xprop", "-id", str(w.id), "-f", "_NET_WM_NAME", "8u", "-set", "_NET_WM_NAME", title)

    def test_a_browser_s_private_window_is_none(self):
        """Nearly empty, and stays so. Its title says it, a moment later."""
        self.known((12, 60), (266, 266), name="librewolf")
        before = self.log_file().read_text()
        w = self.window(cls="librewolf", role="browser", paint_delay=0)
        self.title(w, "LibreWolf Private Browsing")
        time.sleep(0.1)
        end = time.monotonic() + 1.2
        while time.monotonic() < end:
            self.assertIsNone(self.sign())
        self.assertFalse(self.frosted(w), "held for what never comes")
        time.sleep(2.2)   # past the log's second look
        self.assertEqual(self.log_file().read_text(), before, "a private window in the log")

    def test_a_title_that_comes_late_takes_the_logo_away(self):
        self.known((12, 60), (266, 266), name="librewolf")
        w = self.window(cls="librewolf", role="browser", paint_delay=0)
        wait_for(self.sign, 1, 0.02, what="a browser's logo")
        self.title(w, "Some page \u2014 LibreWolf Private Browsing")
        wait_for(lambda: self.sign() is None, 0.3, 0.02, what="the logo gone")
        wait_for(lambda: not self.frosted(w), 1.2, what="the frost to go")

    def test_not_looked_at_before_it_has_painted(self):
        """LibreWolf's borders alone at first: X's leftovers in the rest
        passed for a full window."""
        self.known((3, 60))
        self.window(cls="Page", page_after=0)   # what lies under it is full
        w = self.window(cls="Ghosty", paint_delay=20000, argb=True)
        self.held(w, time.monotonic() + 1.5)

    def test_which_ones_the_log_says(self):
        loader = importlib.machinery.SourceFileLoader("xm_loading", str(BIN / "xm-loading"))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("xm_loading", loader))
        loader.exec_module(mod)
        mod.log_file = lambda: self.log_file()
        self.assertEqual(mod.ghosts(), set(), "without a log")
        self.known((8, 224), (224, 224), name="firefox_firefox")
        self.known((12, "None"), (266, 266), (130, "None"), name="librewolf")
        self.known((1, 1), (8, 8), (0, 59), (174, 174), (1, 2), name="Terminator")   # empty, and stays so
        self.known((243, 244), name="TelegramDesktop")                               # never empty
        self.known((4, 60), name="Small", size="600x400")
        self.known((3, 60), (5, 5), (5, 5), name="Blankpage")                        # held for nothing since
        with open(self.log_file(), "a") as f:
            f.write("half a line\n2026-12-25 12:00:00 up 9 min, Held 1890x1020: 1890x1020 0, ghost 900, drawn 990; detail 80 then 80\n")
        self.assertEqual(mod.ghosts(), {"firefox_firefox", "librewolf", "held"})


@unittest.skipUnless(os.access(LIBREWOLF, os.X_OK), "LibreWolf isn't installed")
class RealLibreWolf(SignCase):
    """The real one, a profile of its own: how it says that a window is
    private is up to its version."""
    known, log_file = Ghosts.known, Ghosts.log_file

    def test_a_private_window(self):
        self.known((12, 60), (266, 266), name="librewolf")
        before = self.log_file().read_text()
        (self.sb.home / "p").mkdir()
        p = self.sb.popen(LIBREWOLF, "--profile", str(self.sb.home / "p"), "--private-window", start_new_session=True,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait, 5)
        self.addCleanup(lambda: os.killpg(p.pid, signal.SIGKILL))
        find = lambda: self.x._run("xdotool", "search", "--onlyvisible", "--class", "^librewolf$").stdout.split()
        w = wait_for(find, 30, 0.02, what="its window")[0]
        wait_for(lambda: (self.x.prop(w, "_NET_WM_NAME") or "").endswith('Private Browsing"'), 5, 0.01, what="its title")
        time.sleep(0.05)
        self.assertIsNone(self.sign())
        end = time.monotonic() + 3
        while time.monotonic() < end and self.x.prop(w, "_XM_LOADING") is not None:
            self.assertIsNone(self.sign())
        self.assertIsNone(self.x.prop(w, "_XM_LOADING"), "held for what never comes")
        time.sleep(2.2)
        self.assertEqual(self.log_file().read_text(), before, "a private window in the log")


class WithoutPicom(XmonadCase):
    real = ("xm-loading",)

    def test_no_black_box(self):
        """See-through is black without a compositor."""
        proc = self.sb.popen("xm-loading")
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        time.sleep(0.5)
        self.window(cls=CLAUDE, page_after=20000)
        time.sleep(1.2)
        self.assertEqual(self.x._run("xdotool", "search", "--class", "^xm-sign$").stdout, "")


if __name__ == "__main__":
    unittest.main()
