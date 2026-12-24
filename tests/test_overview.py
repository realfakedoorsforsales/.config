"""The overview of all workspaces (a tap of Super: xm-overview), the real one
with your xmonad.hs in a hidden Xvfb screen."""
import importlib.machinery
import importlib.util
import sys
import time
import unittest
import unittest.mock

from PIL import ImageGrab

from test_xmonad import XmonadCase
from xmtest import BIN, SCREEN, wait_for

RED, GREEN, BLUE = (0xAA, 0x33, 0x33), (0x33, 0xAA, 0x33), (0x33, 0x33, 0xAA)


def script():
    """xm-overview as a module (nothing runs: its main is guarded)."""
    loader = importlib.machinery.SourceFileLoader("xm_overview", str(BIN / "xm-overview"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("xm_overview", loader))
    with unittest.mock.patch.object(sys, "dont_write_bytecode", True):   # no __pycache__ in xmonad/bin
        loader.exec_module(mod)
    return mod


class Steps(unittest.TestCase):
    """Which workspace an arrow key goes to (counted from 0)."""

    def test_arrows(self):
        step = script().step
        self.assertEqual([step(0, "Right"), step(2, "Right"), step(8, "Right")], [1, 3, 0])
        self.assertEqual([step(1, "Left"), step(3, "Left"), step(0, "Left")], [0, 2, 8])
        self.assertEqual([step(1, "Down"), step(7, "Down")], [4, 1])
        self.assertEqual([step(4, "Up"), step(1, "Up")], [1, 7])


class SuperTap(XmonadCase):
    """When Super opens it; the program itself is a stub that only logs."""

    def opened(self):
        return self.sb.calls().count("xm-overview")

    def test_a_tap_opens_it_super_with_a_letter_does_not(self):
        self.x.key("super+t")
        self.wait_calls("telegram-desktop")   # Super+letter works as before
        self.x.key("super+space")
        self.wait_calls("xm-kbd next")
        time.sleep(0.2)
        self.assertEqual(self.opened(), 0, "Super+T counted as a tap")
        self.x.key("Super_L")
        wait_for(self.opened, 2, what="the overview")
        self.assertEqual(self.opened(), 1)

    def test_with_num_lock_on(self):
        """On after every login: X tells it apart from no lock at all."""
        self.x._run("xdotool", "key", "Num_Lock")
        self.x._run("xdotool", "key", "Super_L")
        wait_for(self.opened, 2, what="the overview")

    def test_held_long_it_is_no_tap(self):
        self.x._run("xdotool", "keydown", "Super_L")
        time.sleep(0.6)
        self.x._run("xdotool", "keyup", "Super_L")
        time.sleep(0.3)
        self.assertEqual(self.opened(), 0)

    def test_xmonad_keeps_the_pictures_on_every_start(self):
        self.wait_calls("xm-overview watch")
        self.sb.clear_calls()
        self.xm.restart()
        self.wait_calls("xm-overview watch", 5)


class Overview(XmonadCase):
    real = ("xm-overview", "xm-loading")

    def setUp(self):
        super().setUp()
        wait_for(lambda: self.x._run("xprop", "-root", "_NET_SUPPORTED").stdout, what="X")
        self.red = self.window(cls="Red", colour="aa3333")
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1, what="workspace 2")
        self.green = self.window(cls="Green", colour="33aa33")

    def find(self):
        return self.x._run("xdotool", "search", "--onlyvisible", "--classname", "^xm-overview$").stdout.split()

    def open(self):
        self.x.key("Super_L")
        w = int(wait_for(self.find, 5, what="the overview")[0])
        wait_for(lambda: self.x.prop(w, "_XM_LOADING") is None, 4, what="it to have faded in")
        wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") == w, what="the focus on it")
        return w

    def closed(self):
        wait_for(lambda: not self.find(), 3, what="it to close")

    def tile(self, w, i):
        """The middle of workspace i's miniature, on the screen."""
        info, mod = self.x.info(w), script()
        tw, th = round(SCREEN[0] * mod.SCALE), round(SCREEN[1] * mod.SCALE)
        return (info["x"] + mod.GAP + i % 3 * (tw + mod.GAP) + tw // 2,
                info["y"] + 8 + int(i // 3 * (th + mod.NUMBER + mod.GAP / 2)) + mod.NUMBER + th // 2)

    def colours(self, w, n=3):
        shot = ImageGrab.grab(xdisplay=self.x.display).convert("RGB")
        return [shot.getpixel(self.tile(w, i)) for i in range(n)]

    def test_shows_every_workspace_as_it_looks(self):
        """Red's workspace isn't on screen: X itself has no picture of it."""
        w = self.open()
        info = self.x.info(w)
        self.assertLessEqual(info["y"] + info["height"], SCREEN[1], "taller than the screen")
        red, green, empty = self.colours(w)
        self.assertEqual((red, green), (RED, GREEN))
        self.assertNotIn(empty, (RED, GREEN))

    def test_the_picture_is_the_last_one(self):
        """At its size then, not the one it opened with: a second window
        halved Red's tile, and that one shows beside it."""
        self.x.key("ctrl+alt+Left")
        wait_for(lambda: self.x.current_ws() == 0, what="workspace 1")
        self.window(cls="Blue", colour="3333aa")
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1, what="workspace 2")
        time.sleep(0.2)
        w = self.open()
        x, y = self.tile(w, 0)
        shot = ImageGrab.grab(xdisplay=self.x.display).convert("RGB")
        self.assertEqual({shot.getpixel((x - 100, y)), shot.getpixel((x + 100, y))}, {RED, BLUE})

    def test_arrows_pick_and_enter_goes(self):
        self.open()
        self.x.key("Left")
        time.sleep(0.2)
        self.assertEqual(self.x.current_ws(), 1, "an arrow only picks")
        self.x.key("Return")
        wait_for(lambda: self.x.current_ws() == 0, 2, what="workspace 1")
        self.closed()
        self.assertTrue(self.red.mapped())
        self.open()
        self.x.key("Left", "Return")   # from the first on to the last
        wait_for(lambda: self.x.current_ws() == 8, 2, what="workspace 9")

    def test_a_click_goes(self):
        w = self.open()
        self.x._run("xdotool", "mousemove", *map(str, self.tile(w, 5)), "click", "1")
        wait_for(lambda: self.x.current_ws() == 5, 2, what="workspace 6")
        self.closed()

    def test_super_again_and_escape_stay_here(self):
        for key in ("Super_L", "Escape"):
            with self.subTest(key=key):
                self.open()
                self.x.key("Right", key)
                self.closed()
                self.assertEqual(self.x.current_ws(), 1)
                wait_for(lambda: self.x.window_id_prop("_NET_ACTIVE_WINDOW") == self.green.id,
                         what="the focus back")

    def test_the_mouse_beside_it_does_not_take_the_arrows_away(self):
        w = self.open()
        self.x._run("xdotool", "mousemove", "20", "500")
        time.sleep(0.3)
        self.assertEqual(self.x.window_id_prop("_NET_ACTIVE_WINDOW"), w)
        self.x._run("xdotool", "click", "1")   # a click there closes it
        self.closed()
        self.assertEqual(self.x.current_ws(), 1)

    def test_without_the_watcher_it_names_the_program(self):
        """Its pictures went with it (X frees them): no error, a plain tile."""
        for pid in self.sb.left_running():
            with open(f"/proc/{pid}/cmdline") as f:
                if f.read().endswith("xm-overview\0watch\0"):
                    self.sb.run("kill", pid)
        time.sleep(0.3)
        w = self.open()
        self.assertNotIn(RED, self.colours(w, 1))
        self.x.key("Escape")
        self.closed()

    def test_leaving_the_workspace_closes_it(self):
        self.open()
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 2, 2, what="workspace 3")
        self.closed()
        self.x.key("ctrl+alt+Left")
        time.sleep(0.5)
        self.assertEqual(self.find(), [], "it came back")


if __name__ == "__main__":
    unittest.main()
