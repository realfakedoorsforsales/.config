"""xm-lock: Alt+L locks at once, and the lock xss-lock runs. i3lock, loginctl,
setxkbmap, xset and dunst are stubs: nothing here locks your screen."""
import os
import unittest

from xmtest import LOG_STUB, Sandbox

I3LOCK_WAITING = "i3lock -n -c 000000 -e -f"
SETXKBMAP = LOG_STUB + """[ "$1" = -query ] && printf 'rules:      evdev\\nlayout:     gb,by,ru\\noptions:    grp:win_space_toggle,lv3:ralt_alt\\n'
exit 0
"""
QUERIES = ("pgrep", "pkill", "setxkbmap -query", "xset q", "dunstctl get-pause-level")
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
        """Pop-ups paused, layout back to the first (gb), screen off after
        30 s, i3lock; then pop-ups and the screen timeouts as they were."""
        self.assertIn(i3lock, calls)
        i = calls.index(i3lock)
        self.assertIn("dunstctl set-pause-level 100", calls[:i])
        self.assertTrue(any(c.startswith("setxkbmap -layout gb,by,ru") for c in calls[:i]), calls)
        self.assertIn("xset dpms 30 30 30", calls[:i])
        self.assertEqual(calls[i + 1:], [f"dunstctl set-pause-level {pause_level}",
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
        self.assertLockedDirectly(calls, "i3lock -c 000000 -e -f")


if __name__ == "__main__":
    unittest.main()
