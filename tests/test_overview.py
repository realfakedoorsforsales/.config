"""The overview of all workspaces (a tap of Super: xm-overview), the real one
with your xmonad.hs in a hidden Xvfb screen."""
import fcntl
import importlib.machinery
import importlib.util
import sys
import time
import unittest
import unittest.mock

from PIL import ImageGrab

from test_xmonad import XmonadCase
from xmtest import BIN, SCREEN, Window, wait_for

RED, GREEN, BLUE = (0xAA, 0x33, 0x33), (0x33, 0xAA, 0x33), (0x33, 0x33, 0xAA)
FOCUS = (199, 120, 222)   # the picked one's frame, as cairo rounds it


def script():
    """xm-overview as a module (nothing runs: its main is guarded)."""
    loader = importlib.machinery.SourceFileLoader("xm_overview", str(BIN / "xm-overview"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("xm_overview", loader))
    with unittest.mock.patch.object(sys, "dont_write_bytecode", True):   # no __pycache__ in xmonad/bin
        loader.exec_module(mod)
    return mod


class Ring(unittest.TestCase):
    """What the ring shows (workspaces counted from 0)."""

    def test_arrows_turn_it_only_past_the_middle(self):
        step = script().step
        self.assertEqual(step(0, 0, 1), (0, 1))    # 1 | 2: to the other one
        self.assertEqual(step(0, 1, 1), (1, 1))    # on to 3: 2 | 3
        self.assertEqual(step(1, 1, -1), (1, 0))
        self.assertEqual(step(0, 0, -1), (-1, 0))  # to 9: 9 | 1

    def test_one_picked_at_a_side(self):
        """By the mouse: a click brings it to the middle, arrows go on from it."""
        step = script().step
        self.assertEqual([step(0, 2, 0), step(0, -1, 0)], [(1, 1), (-1, 0)])
        self.assertEqual([step(0, 2, -1), step(0, -1, 1)], [(0, 1), (0, 0)])
        self.assertEqual([step(0, 2, 1), step(0, -1, -1)], [(2, 1), (-2, 0)])

    def test_two_in_the_middle_one_at_each_side(self):
        mod = script()
        self.assertEqual([tuple(round(n, 6) for n in mod.place(d, 346)[1:]) for d in (-1, 0, 1, 2)],
                         [(mod.SIDE, mod.DIM), (1, 1), (1, 1), (mod.SIDE, mod.DIM)])
        self.assertEqual([mod.place(d, 346)[2] for d in (-2, 3, 4)], [0, 0, 0], "the others are hidden")
        self.assertEqual(mod.place(-1, 346)[0], -mod.place(2, 346)[0])

    def test_turning_it_nothing_jumps_or_overlaps(self):
        mod = script()
        for i in range(-200, 300):
            x, scale, _ = mod.place(i / 100, 346)
            self.assertLess(abs(mod.place(i / 100 + 0.01, 346)[0] - x), 6, f"a jump at {i / 100}")
            x2, scale2, seen = mod.place(i / 100 + 1, 346)
            if i > -150 and seen:
                self.assertGreater(x2 - x, 346 * (scale + scale2) / 2, f"an overlap at {i / 100}")

    def test_the_programs_as_a_haskell_list(self):
        listed = script().listed
        self.assertEqual(listed([], 30), "[]")
        self.assertEqual(listed(["Claude", "LibreWolf"], 30), "[Claude, LibreWolf]")
        self.assertEqual(listed(["Claude", "LibreWolf"], 18), "[Claude, ..]")
        self.assertEqual(listed(["Claude", "LibreWolf"], 5), "[..]")

    def test_the_prompt_says_what_enter_does(self):
        command = script().command
        self.assertEqual(command(1, 1, 0), 'windows $ W.view "3"')
        self.assertEqual(command(9, 0, 0), "pure ()")
        self.assertEqual(command(0, 2, 0), "take 2 . drop 1 $ cycle workspaces")
        self.assertEqual(command(0, -1, 0), "take 2 . drop 8 $ cycle workspaces")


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
        """Its program too: a tap while that still ends opens nothing (its
        lock), or has xmonad bring back the hidden window about to go."""
        wait_for(lambda: not self.find() and self.ended() and not self.exists(), 3, what="it to close")

    def exists(self):
        return self.x._run("xdotool", "search", "--classname", "^xm-overview$").stdout.split()

    def ended(self):
        with open(self.sb.run_dir / "xm-overview.lock") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return False
        return True

    def tile(self, w, d):
        """The middle of a miniature, on the screen: 0 and 1 the two in the
        middle, -1 and 2 the ones at the sides."""
        info, mod = self.x.info(w), script()
        x = mod.place(d, round(SCREEN[0] * mod.SCALE))[0]
        return (round(info["x"] + info["border"] + info["width"] / 2 + x),
                info["y"] + info["border"] + 8 + mod.NUMBER + round(SCREEN[1] * mod.SCALE) // 2)

    def colours(self, w):
        """From the left side to the right one."""
        shot = ImageGrab.grab(xdisplay=self.x.display).convert("RGB")
        return [shot.getpixel(self.tile(w, d)) for d in (-1, 0, 1, 2)]

    def edge(self, w, d):
        """The colour of a miniature's frame, in the middle of its left side."""
        mod = script()
        width = round(SCREEN[0] * mod.SCALE)
        x, y = self.tile(w, d)
        shot = ImageGrab.grab(xdisplay=self.x.display).convert("RGB")
        line = [shot.getpixel((round(x - width * mod.place(d, width)[1] / 2) + i, y)) for i in range(-5, 3)]
        return max(line, key=lambda c: c[2] - c[1])   # the most purple

    def turned(self, w, d, colour):
        wait_for(lambda: self.colours(w)[d + 1] == colour, 2, what=f"{colour} at {d}")

    def test_shows_every_workspace_as_it_looks(self):
        """Red's workspace isn't on screen: X itself has no picture of it.
        The one you are on is in the middle, on the left; Red's beside it is
        see-through (over black here: nothing blurs)."""
        w = self.open()
        info = self.x.info(w)
        self.assertLess(info["width"], SCREEN[0] * 0.7)
        self.assertLess(info["height"], SCREEN[1] * 0.3)
        red, green, empty, _ = self.colours(w)
        self.assertEqual(green, GREEN, "the ones in the middle are opaque")
        self.assertNotIn(empty, (RED, GREEN))
        self.assertGreater(red[0], 2 * red[1], "Red's isn't there")
        self.assertLess(red[0], RED[0] * 0.7, "Red's isn't see-through")
        self.x.key("Left")
        self.turned(w, 0, RED)
        self.turned(w, 1, GREEN)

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
        self.x.key("Left")
        time.sleep(0.4)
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

    def test_a_tap_as_it_goes_opens_it_again(self):
        """While it fades out, or hidden with the workspace just left: xmonad
        marked the window about to go, and the tap did nothing."""
        for leave, ws in (("Escape", 1), ("Return", 2)):
            with self.subTest(leave=leave):
                self.open()
                if leave == "Return":
                    self.x.key("Right")
                    time.sleep(0.3)
                self.x._run("xdotool", "key", leave, "sleep", "0.06", "key", "Super_L")
                time.sleep(0.6)   # the first one is gone
                w = int(wait_for(self.find, 5, what="the overview again")[0])
                wait_for(lambda: self.x.prop(w, "_XM_LOADING") is None, 4, what="it to have faded in")
                self.assertEqual(self.x.current_ws(), ws)
                self.x.key("Escape")
                self.closed()

    def test_a_click_goes(self):
        w = self.open()
        self.x._run("xdotool", "mousemove", *map(str, self.tile(w, 1)), "click", "1")
        wait_for(lambda: self.x.current_ws() == 2, 2, what="workspace 3")
        self.closed()

    def test_a_click_at_a_side_brings_it_to_the_middle(self):
        """Opaque there, and picked: only the next click, or Enter, goes. The
        mouse, still where it clicked, doesn't pick the next one there."""
        w = self.open()
        x, y = self.tile(w, -1)
        self.x._run("xdotool", "mousemove", str(x), str(y), "click", "1")
        self.turned(w, 0, RED)
        self.x._run("xdotool", "mousemove", str(x + 3), str(y))
        time.sleep(0.4)
        self.assertEqual(self.x.current_ws(), 1, "it went there at once")
        self.assertEqual((self.edge(w, 0), self.edge(w, -1) == FOCUS), (FOCUS, False))
        self.x._run("xdotool", "mousemove", *map(str, self.tile(w, 0)), "click", "1")
        wait_for(lambda: self.x.current_ws() == 0, 2, what="workspace 1")
        self.closed()
        w = self.open()   # 1 | 2, 3 at the right
        self.x._run("xdotool", "mousemove", *map(str, self.tile(w, 2)), "click", "1")
        self.turned(w, 0, GREEN)
        self.x.key("Return")
        wait_for(lambda: self.x.current_ws() == 2, 2, what="workspace 3")
        self.closed()

    def test_the_wheel_turns_it(self):
        """Up: the ones before. It goes nowhere, and what is under the mouse
        is picked, wherever the ring has turned."""
        w = self.open()
        self.x._run("xdotool", "mousemove", *map(str, self.tile(w, 0)), "click", "4")
        self.turned(w, 0, RED)
        self.x._run("xdotool", "click", "--repeat", "4", "5")
        time.sleep(0.4)
        self.assertEqual(self.x.current_ws(), 1, "the wheel only turns")
        self.assertNotIn(GREEN, self.colours(w))
        self.x.key("Return")
        wait_for(lambda: self.x.current_ws() == 4, 2, what="workspace 5")
        self.closed()

    def test_the_mouse_at_a_side_picks_but_does_not_turn_it(self):
        """The same bright frame as in the middle, on one only."""
        w = self.open()
        self.assertEqual(self.edge(w, 0), FOCUS)
        for d in (2, -1):
            x, y = self.tile(w, d)
            for i in range(5):
                self.x._run("xdotool", "mousemove", str(x + i), str(y))
            wait_for(lambda: self.edge(w, d) == FOCUS, 2, what=f"the frame at {d}")
            self.assertEqual([self.edge(w, o) == FOCUS for o in (-1, 0, 1, 2)], [o == d for o in (-1, 0, 1, 2)])
        self.assertEqual(self.colours(w)[1], GREEN, "it turned")
        self.assertLess(self.colours(w)[0][0], RED[0] * 0.7, "still see-through")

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

    def test_after_a_screenshot_of_it_the_keys_still_work(self):
        """Flameshot takes the keyboard past xmonad, and X gave it to nobody as
        it closed: with the mouse beside the overview Escape did nothing."""
        for key, ws in (("Escape", 1), ("Return", 0)):
            with self.subTest(key=key):
                w = self.open()
                shot = Window(self.x, cls="flameshot", popup=True, takes_focus=True, size="%dx%d" % SCREEN)
                self.addCleanup(shot.close)
                self.x._run("xdotool", "mousemove", "20", "500")   # where the selection ended
                time.sleep(0.2)
                self.assertEqual(self.find(), [str(w)], "it closed under Flameshot")
                shot.close()
                time.sleep(0.2)
                self.x.key("Left", key)
                self.closed()
                wait_for(lambda: self.x.current_ws() == ws, 2, what=f"workspace {ws + 1}")

    def test_without_the_watcher_it_names_the_program(self):
        """Its pictures went with it (X frees them): no error, a plain tile."""
        for pid in self.sb.left_running():
            with open(f"/proc/{pid}/cmdline") as f:
                if f.read().endswith("xm-overview\0watch\0"):
                    self.sb.run("kill", pid)
        time.sleep(0.3)
        w = self.open()
        self.x.key("Left")
        time.sleep(0.4)
        self.assertNotEqual(self.colours(w)[1], RED)   # opaque, had it a picture
        self.assertEqual(len(self.find()), 1, "it is gone")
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
