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


# i3lock's window, until the test writes to the fifo; no keyboard grab
I3LOCK_WINDOW = LOG_STUB + f"""exec python3 {TESTS}/xclient.py --class i3lock \\
  --size 1920x1080 --colour 204060 <"$XM_TEST_LOG.unlock" >/dev/null
"""
PURPLE, RED = (0x8F, 0x4E, 0x8B), (0xFF, 0x7B, 0x72)


class Keyboard(unittest.TestCase):
    """Locked in ru, the password failed six times, and Super+Space did
    nothing: only a reboot helped. The lock starts in gb, switches with
    Super+Space, and shows the layout, Caps Lock and Num Lock (xm-lock-keys).
    On a hidden X server, with a window standing in for i3lock's."""

    def setUp(self):
        self.sb = Sandbox(real=["xm-lock", "xm-lock-keys", "xm-kbd"])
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
        """(x, y, width, height) of the window inside i3lock's, or None."""
        tree = self.x._run("xwininfo", "-root", "-tree").stdout
        m = re.search(r'"i3lock"\).*\n\s+1 child:\n.*?(\d+)x(\d+)\+\d+\+\d+\s+\+(\d+)\+(\d+)', tree)
        return m and (int(m[3]), int(m[4]), int(m[1]), int(m[2]))

    def lit(self, colour):
        """Where on the strip a cell is lit in this colour: its left edge."""
        x, y, w, h = self.strip()
        row = ImageGrab.grab(bbox=(x, y + 9, x + w, y + 10), xdisplay=self.x.display).convert("RGB")
        return next((i for i in range(w) if row.getpixel((i, 0)) == colour), None)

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


if __name__ == "__main__":
    unittest.main()
