"""xm-lock: Alt+L locks at once, and the lock xss-lock runs. i3lock, loginctl,
setxkbmap, xset and dunst are stubs: nothing here locks your screen."""
import os
import re
import time
import unittest

from PIL import ImageGrab

from xmtest import LOG_STUB, TESTS, Sandbox, XkbState, Xvfb, wait_for

I3LOCK_WAITING = "i3lock -n -c 000000 -e -f -k"
SETXKBMAP = LOG_STUB + """[ "$1" = -query ] && printf 'rules:      evdev\\nlayout:     gb,by,ru\\noptions:    grp:win_space_toggle,lv3:ralt_alt\\n'
exit 0
"""
QUERIES = ("pgrep", "pkill", "setxkbmap -query", "xset q", "dunstctl get-pause-level",
           "xm-lock-keys")   # started in the background: logged at any point, or killed before
# setxkbmap as it is after unlocking: SETXKBMAP's options without the toggle,
# which it has as if an xm-lock was killed before it took it off
OPTIONS_BACK = "setxkbmap -option  -option lv3:ralt_alt"
LOGINCTL = LOG_STUB + 'exit "${XM_TEST_LOGINCTL_RC:-0}"\n'


class Lock(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox(real=["xm-lock"])
        self.addCleanup(self.sb.cleanup)
        self.sb.stub("setxkbmap", SETXKBMAP)
        self.sb.stub("loginctl", LOGINCTL)

    def lock(self, *args, running="", **env):
        self.sb.env["XM_TEST_RUNNING"] = running
        self.sb.env.update(env)
        r = self.sb.run("xm-lock", *args, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        return [c for c in self.sb.calls() if not c.startswith(QUERIES)]

    def assertLockedDirectly(self, calls, i3lock=I3LOCK_WAITING, pause_level="0"):
        """Pop-ups paused, Super+Space switching the layout, the first one
        (gb) in use, screen off after 30 s, i3lock; then the keyboard,
        pop-ups and the screen timeouts as they were."""
        self.assertIn(i3lock, calls)
        i = calls.index(i3lock)
        self.assertIn("dunstctl set-pause-level 100", calls[:i])
        self.assertIn("setxkbmap -option grp:win_space_toggle", calls[:i])
        self.assertGreater(calls.index("xm-kbd first"), calls.index("setxkbmap -option grp:win_space_toggle"))
        self.assertIn("xset dpms 30 30 30", calls[:i])
        self.assertEqual(calls[i + 1:], [OPTIONS_BACK, f"dunstctl set-pause-level {pause_level}",
                                         "xset dpms 600 600 600"])
        self.assertNotIn("loginctl lock-session", calls)

    def test_alt_l_goes_through_xss_lock_when_it_runs(self):
        calls = self.lock("now", running="xss-lock")
        self.assertEqual(calls, ["loginctl lock-session"])

    def test_alt_l_locks_directly_without_xss_lock(self):
        self.assertLockedDirectly(self.lock("now"))

    def test_alt_l_locks_directly_when_loginctl_fails(self):
        calls = self.lock("now", running="xss-lock", XM_TEST_LOGINCTL_RC="1")
        self.assertEqual(calls[0], "loginctl lock-session")
        self.assertLockedDirectly(calls[1:])

    def test_alt_l_does_nothing_when_already_locked(self):
        self.assertEqual(self.lock("now", running="i3lock xss-lock"), [])

    def test_unlocking_keeps_do_not_disturb(self):
        """Alt+Shift+N's pause level (50) is put back, not turned off."""
        self.sb.stub("dunstctl", LOG_STUB + '[ "$1" = get-pause-level ] && echo 50\nexit 0\n')
        self.assertLockedDirectly(self.lock("now"), pause_level="50")

    def test_shows_the_screen_blurred_and_removes_it_after(self):
        """The screenshot is taken first (the layout reset shows a pop-up),
        and only lives while the screen is locked."""
        self.sb.stub("xm-lock-image", LOG_STUB + 'mkdir -p "$XDG_RUNTIME_DIR/xm-lock"\n'
                     'touch "$XDG_RUNTIME_DIR/xm-lock/screen.png"\n'
                     'echo "$XDG_RUNTIME_DIR/xm-lock/screen.png"\n')
        calls = self.lock()
        shot = self.sb.run_dir / "xm-lock" / "screen.png"
        self.assertEqual(calls[0], "xm-lock-image")
        self.assertLockedDirectly(calls[1:], f"{I3LOCK_WAITING} -i {shot}")
        self.assertFalse(shot.exists(), "the blurred screenshot outlived the lock")

    def test_an_image_elsewhere_is_left_alone(self):
        keep = self.sb.root / "keep.png"
        keep.touch()
        self.sb.stub("xm-lock-image", LOG_STUB + f"echo {keep}\n")
        calls = self.lock()
        self.assertIn(f"{I3LOCK_WAITING} -i {keep}", calls)
        self.assertTrue(keep.exists())

    def test_before_sleep_the_sleep_lock_is_released(self):
        """xss-lock --transfer-sleep-lock: i3lock forks once locked, then the
        fd is closed so suspend goes on (and i3lock must not keep it)."""
        r, w = os.pipe()
        self.sb.env["XSS_SLEEP_LOCK_FD"] = str(w)
        proc = self.sb.popen("xm-lock", pass_fds=[w])
        os.close(w)
        self.assertEqual(os.read(r, 1), b"", "the sleep lock fd was not closed")
        os.close(r)
        self.assertEqual(proc.wait(20), 0)
        calls = [c for c in self.sb.calls() if not c.startswith(QUERIES)]
        self.assertLockedDirectly(calls, "i3lock -c 000000 -e -f -k")


# i3lock's window, with the whole keyboard as it has it, until the test writes
# to the fifo
I3LOCK_WINDOW = LOG_STUB + f"""exec python3 {TESTS}/xclient.py --class i3lock \\
  --size 1920x1080 --at 0,0 --colour 204060 --grabs-keyboard <"$XM_TEST_LOG.unlock" >/dev/null
"""
PURPLE, RED = (0x8F, 0x4E, 0x8B), (0xFF, 0x7B, 0x72)


class Locked(unittest.TestCase):
    """Locked on a hidden X server, with a window standing in for i3lock's."""
    real = ("xm-lock", "xm-lock-keys", "xm-kbd")

    def setUp(self):
        self.sb = Sandbox(real=self.real)
        self.addCleanup(self.sb.cleanup)
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        self.sb.unstub("setxkbmap")
        self.sb.stub("i3lock", I3LOCK_WINDOW)
        self.sb.run("setxkbmap", "-layout", "gb,by,ru", "-option", "lv3:ralt_alt", check=True)
        self.xkb = XkbState(self.x.display)
        fifo = f"{self.sb.log}.unlock"
        os.mkfifo(fifo)
        self.fifo = os.open(fifo, os.O_RDWR)
        self.addCleanup(os.close, self.fifo)
        self.xkb.set(group=2, caps=True)
        self.proc = self.sb.popen("xm-lock")
        self.addCleanup(self.unlock)
        wait_for(self.strip, 10, what="the strip on the lock screen")

    def unlock(self):
        if self.proc.poll() is None:
            os.write(self.fifo, b"quit\n")
            self.proc.wait(10)

    def strip(self):
        """(x, y, width, height) of the window in i3lock's lower half, or None."""
        return next((w for w in self.inside() if w[1] > 540), None)

    def inside(self):
        """(x, y, width, height) of every window inside i3lock's that shows."""
        tree = self.x._run("xwininfo", "-root", "-tree").stdout
        block = re.search(r'"i3lock"\).*\n\s+\d+ child(?:ren)?:\n((?:\s+0x\w+ .*\n)+)', tree)
        found = re.findall(r"(0x\w+) .*?(\d+)x(\d+)\+-?\d+\+-?\d+\s+\+(\d+)\+(\d+)", block[1]) if block else []
        return [(int(x), int(y), int(w), int(h)) for wid, w, h, x, y in found if self.x.mapped(int(wid, 16))]

    def lit(self, colour):
        """Where on the strip a cell is lit in this colour: its left edge."""
        x, y, w, h = self.strip()
        row = ImageGrab.grab(bbox=(x, y + 9, x + w, y + 10), xdisplay=self.x.display).convert("RGB")
        return next((i for i in range(w) if row.getpixel((i, 0)) == colour), None)


class Keyboard(Locked):
    """Locked in ru, the password failed six times, and Super+Space did
    nothing: only a reboot helped. The lock starts in gb, switches with
    Super+Space, and shows the layout, Caps Lock and Num Lock (xm-lock-keys)."""

    def test_starts_in_the_first_layout_and_super_space_switches(self):
        self.assertEqual(self.xkb.get()[:2], (0, False), "still in ru, or with Caps Lock on")
        at = [wait_for(lambda: self.lit(PURPLE), what="the layout shown")]
        for layout in (1, 2, 0):
            self.xkb.press(self.xkb.SUPER, self.xkb.SPACE)
            self.assertEqual(self.xkb.get()[0], layout)
            wait_for(lambda: self.lit(PURPLE) not in (None, at[-1]), what="the strip to follow")
            at.append(self.lit(PURPLE))
        self.assertLess(at[0], at[1])
        self.assertLess(at[1], at[2])
        self.assertEqual(at[3], at[0])

    def test_shows_caps_lock(self):
        self.assertIsNone(self.lit(RED))
        self.xkb.press(self.xkb.CAPS)
        wait_for(lambda: self.lit(RED), what="Caps Lock lit")
        self.xkb.press(self.xkb.CAPS)
        wait_for(lambda: self.lit(RED) is None, what="Caps Lock off again")

    def test_unlocking_leaves_nothing_behind(self):
        self.unlock()
        self.assertNotIn("win_space_toggle", self.sb.run("setxkbmap", "-query").stdout)
        self.xkb.press(self.xkb.SUPER, self.xkb.SPACE)
        self.assertEqual(self.xkb.get()[0], 0, "X still switches it, besides xm-kbd")
        time.sleep(0.2)
        self.assertNotIn("i3lock", self.x._run("xwininfo", "-root", "-tree").stdout)


# The Fn keys as the keyboard sends them (evdev's keycodes)
FN = {121: "xm-volume mute", 122: "xm-volume down", 123: "xm-volume up",
      232: "xm-brightness down", 233: "xm-brightness up", 198: "xm-volume mic",
      172: "xm-media play-pause", 173: "xm-media previous", 171: "xm-media next"}
LETTER, ENTER = 38, 36


class FnKeys(Locked):
    """They did nothing while locked: i3lock has the whole keyboard."""

    def ran(self):
        return [c for c in self.sb.calls() if c.startswith(("xm-volume", "xm-brightness", "xm-media"))]

    def hold(self, code, down):
        self.xkb.xtst.XTestFakeKeyEvent(self.xkb.d, code, int(down), 0)
        self.xkb.x.XSync(self.xkb.d, 0)

    def test_each_does_what_it_does_unlocked(self):
        for layout in (0, 2):   # in ru too
            self.xkb.set(group=layout, caps=False)
            for code, command in FN.items():
                with self.subTest(command=command, layout=layout):
                    self.sb.clear_calls()
                    self.xkb.press(code)
                    wait_for(self.ran, what=command)
                    self.assertEqual(self.ran(), [command])

    def test_a_password_runs_nothing(self):
        for code in (LETTER, self.xkb.SPACE, ENTER):
            self.xkb.press(code)
        self.xkb.press(121)   # after them: they were read, too
        wait_for(self.ran, what="the mute key")
        self.assertEqual(self.ran(), ["xm-volume mute"])

    def test_held_brightness_goes_on_until_let_go(self):
        self.hold(233, True)
        wait_for(lambda: len(self.ran()) >= 4, what="the held key repeating")
        self.hold(233, False)
        time.sleep(0.3)
        n = len(self.ran())
        time.sleep(0.5)
        self.assertEqual(self.ran(), ["xm-brightness up"] * n, "it goes on after the key came up")

    def test_held_mute_switches_once(self):
        self.hold(121, True)
        time.sleep(1.2)
        self.hold(121, False)
        self.assertEqual(self.ran(), ["xm-volume mute"])

    def test_unlocked_they_are_xmonad_s_again(self):
        self.unlock()
        self.xkb.press(233)
        time.sleep(0.3)
        self.assertEqual(self.ran(), [])


class PopUps(Locked):
    """What the Fn keys change shows on the lock screen, not in dunst: paused,
    it showed the pop-up after unlocking."""
    real = (*Locked.real, "xm-brightness", "xm-notify")

    def setUp(self):
        super().setUp()
        self.pipe = self.sb.run_dir / "xm-lock" / "pop-ups"
        self.level(40)

    def level(self, percent):
        self.sb.stub("brightnessctl", LOG_STUB + f'case "$*" in *-m) echo x,backlight,1,{percent}%,100 ;; esac\n')

    def pop(self):
        """(x, y, width, height) of the pop-up, or None."""
        return next((w for w in self.inside() if w[1] < 540), None)

    def bar(self):
        """How much of the pop-up's bar is filled, in percent."""
        x, y, w, h = self.pop()
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h), xdisplay=self.x.display).convert("RGB")
        return max(sum(img.getpixel((i, j)) == PURPLE for i in range(w)) for j in range(h)) * 100 // (w - 24)

    def popped(self):
        return [c for c in self.sb.calls() if c.startswith("notify-send")]

    def test_brightness_shows_its_level_then_goes(self):
        self.xkb.press(233)
        x, y, w, h = wait_for(self.pop, what="the pop-up")
        self.assertEqual((x + w, y), (1920 - 12, 12), "not where dunst's are")
        self.assertAlmostEqual(wait_for(self.bar, what="its bar"), 40, delta=1)
        self.level(75)
        self.xkb.press(233)
        wait_for(lambda: self.pop() and abs(self.bar() - 75) <= 1, what="the new level")
        wait_for(lambda: self.pop() is None, what="the pop-up gone")
        self.assertIsNotNone(self.strip(), "the strip went with it")
        self.assertEqual(self.popped(), [], "it waits in dunst")

    def test_a_change_made_elsewhere_shows_too(self):
        """The keyboard light: the firmware switches it, xm-events tells."""
        self.sb.run("xm-notify", "-v", "66", "kbdlight", "Keyboard light 66%", check=True)
        wait_for(self.pop, what="the pop-up")
        self.assertAlmostEqual(wait_for(self.bar, what="its bar"), 66, delta=1)

    def test_other_pop_ups_wait_in_dunst(self):
        self.sb.run("xm-notify", "network", "Wi-Fi connected", "home", check=True)
        self.assertEqual(len(self.popped()), 1)
        self.assertIsNone(self.pop())

    def test_unlocked_they_are_dunst_s_again(self):
        self.assertTrue(self.pipe.is_fifo())
        self.unlock()
        self.assertFalse(self.pipe.exists())
        self.sb.run("xm-notify", "-v", "40", "volume", "Volume 40%", check=True)
        self.assertEqual(len(self.popped()), 1)

    def test_a_killed_strip_leaves_no_pipe_after_unlocking(self):
        """xm-notify would have written every volume pop-up into it."""
        self.sb.run("/usr/bin/pkill", "-9", "-f", f"{self.sb.realbin}/xm-lock-keys")
        self.assertTrue(self.pipe.exists())
        self.sb.run("xm-notify", "volume", "Volume 40%", check=True, timeout=5)   # doesn't hang
        self.unlock()
        self.assertFalse(self.pipe.exists())


if __name__ == "__main__":
    unittest.main()
