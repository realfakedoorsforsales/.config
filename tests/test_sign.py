"""The sign (xm-logo): the Haskell logo drawn, GHCi's prompt under it. One
size everywhere, the logo as wide as its prompt; over a program slow to start
(xm-loading), through a real picom in a hidden Xvfb screen. The welcome and
goodbye screens' own part is in test_splash.py."""
import importlib.machinery
import importlib.util
import re
import time
import unittest

from PIL import ImageGrab

from test_workspace_zoom import ThroughPicom
from test_xmonad import XmonadCase, top_first
from xmtest import BIN, Window, wait_for

CLAUDE = "com.anthropic.Claude"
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
                    self.mod.draw_logo_part(cr, sign.box, logo, light)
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
                          ("Xdg-desktop-portal-gtk", "Files"), ("Averyveryverylongname", "Averyveryveryl")):
            self.assertEqual(self.mod.load(cls), f":load {name}")

    def test_it_loops_without_a_jump(self):
        looks = [self.mod.loading_at(n / 100) for n in range(1200)]
        self.assertLess(max(abs(a[0] - b[0]) for a, b in zip(looks, looks[1:])), 0.03, "the logo jumped")
        self.assertEqual({min(l[0] for l in looks), max(l[0] for l in looks)}, {0.0, 1.0})
        typed = [l[1] for l in looks]
        self.assertEqual(typed, sorted(typed), "typed again")
        self.assertEqual({l[2] for l in looks[300:]}, {True, False}, "the cursor doesn't blink")

    def test_both_draw_it_from_the_one_file(self):
        for script in ("xm-splash", "xm-loading"):
            src = (BIN / script).read_text()
            self.assertIn('"xm-logo")', src)
            self.assertNotRegex(src, r"(?m)^LOGO = |λ>", f"{script} has its own")


class SignCase(ThroughPicom):
    real = ("xm-loading",)

    def setUp(self):
        super().setUp()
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
    def test_shows_after_a_while_and_goes_with_the_frost(self):
        start = time.monotonic()
        w = self.slow(page_after=2500)
        while time.monotonic() - start < 0.75:
            self.assertIsNone(self.sign(), "at once: it would flicker on every start")
        sign = wait_for(self.sign, 2, what="the sign")
        self.assertTrue(self.in_the_middle(sign, w))
        time.sleep(1.4)
        i = self.x.info(sign)
        box = (i["x"], i["y"], i["x"] + i["width"], i["y"] + i["height"])
        seen = {c for _, c in ImageGrab.grab(bbox=box, xdisplay=self.x.display).getcolors(1 << 20)}
        for colour in (DARK, LILAC):
            self.assertIn(colour, seen, "no logo in it")
        wait_for(lambda: not self.frosted(w), 4, what="the frost to go")
        wait_for(lambda: self.sign() is None, 0.3, what="the sign to go with it")
        log = self.sb.home / ".local/state/xm-loading.log"
        self.assertRegex(wait_for(lambda: log.exists() and log.read_text(), 5, what="the log"), r", sign \d+,")

    def test_a_quick_start_never_shows_it(self):
        w = self.window(cls="Quick", paint_delay=0)
        end = time.monotonic() + 1.5
        while time.monotonic() < end:
            self.assertIsNone(self.sign())
        self.assertFalse(self.frosted(w))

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
