"""xm-splash: the welcome screen at login and the goodbye screen of the
session menu, in Xvfb. systemctl, loginctl and pop-ups are stubs: nothing
here logs you out or powers anything off."""
import re
import sys
import subprocess
import time
import unittest

from pathlib import Path

from xmtest import BIN, LOG_STUB, SCREEN, Sandbox, Xvfb, wait_for

# a program that stays up under its own name (a script's process is named after it)
STAYS_UP = "#!/bin/sh\nsleep 30\n"
GREEN = (40, 120, 40)
LOGO_PURPLE = (0x5e, 0x50, 0x86)   # the lambda's


def load_splash():
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("xm_splash", str(BIN / "xm-splash"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("xm_splash", loader))
    loader.exec_module(mod)
    return mod


def logo_point(caption=None):
    """A pixel well inside the logo's lambda (units (9, 5) of 17 x 12), on
    the test screen (no RandR monitors: the whole screen is the primary)."""
    import cairo
    mod = load_splash()
    cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 1, 1))
    left, top, lw, lh = mod.place(cr, SCREEN, None, caption)[0]
    return round(left + 9 * lw / 17), round(top + 5 * lh / 12)


class Splash(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox(real=["xm-splash", "xm-session"])
        self.addCleanup(self.sb.cleanup)
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        self.procs = []
        self.addCleanup(self.stop_all)

    def stop_all(self):
        for p in self.procs:
            p.kill()
            p.wait()
            p.stderr.close()

    def start(self, *cmd, **env):
        self.sb.env.update(env)
        p = self.sb.popen(*cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.procs.append(p)
        return p

    def splash_window(self):
        out = self.x._run("xdotool", "search", "--classname", "^xm-splash$").stdout.split()
        for wid in out:
            info = self.x.info(int(wid))
            if info and info["mapped"]:
                return int(wid)
        return None

    def override_redirect(self, wid):
        return "Override Redirect State: yes" in self.x._run("xwininfo", "-id", str(wid)).stdout

    def pending(self):
        r = self.sb.run("xm-splash", "pending")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    # --- welcome ---

    def test_welcome_covers_the_whole_screen_above_everything(self):
        p = self.start("xm-splash", "welcome", XM_SPLASH_MAX="5")
        wid = wait_for(self.splash_window, 10, what="the welcome screen")
        info = self.x.info(wid)
        self.assertEqual((info["x"], info["y"], info["width"], info["height"]), (0, 0, *SCREEN))
        self.assertTrue(self.override_redirect(wid), "xmonad and xm-loading must leave it alone")
        self.assertIsNone(p.poll())

    def test_welcome_leaves_at_the_latest_after_max(self):
        """Something that never starts doesn't keep it up for good."""
        p = self.start("xm-splash", "welcome", XM_SPLASH_MAX="1.5")
        wait_for(self.splash_window, 10, what="the welcome screen")
        self.assertEqual(p.wait(10), 0, p.stderr.read())
        self.assertIsNone(self.splash_window())

    def test_welcome_is_the_root_background_until_the_wallpaper(self):
        """picom's first frames at start draw only the root background:
        black there was a black flash over the welcome screen."""
        (self.sb.home / ".fehbg").write_text("feh --no-fehbg --bg-fill '/nowhere.jpg'\n")
        p = self.start("xm-splash", "welcome", XM_SPLASH_MAX="2")
        wait_for(self.splash_window, 10, what="the welcome screen")
        pm = self.x.window_id_prop("_XROOTPMAP_ID")
        self.assertTrue(pm, "no root picture for picom")
        self.assertEqual(pm, self.x.window_id_prop("_XM_SPLASH_ROOT"))
        self.assertIn("wallpaper", self.pending(), "its own picture is not the wallpaper")
        self.assertEqual(p.wait(10), 0, p.stderr.read())
        self.assertIsNone(self.x.window_id_prop("_XROOTPMAP_ID"), "given back when it leaves")
        self.assertIsNone(self.x.window_id_prop("_XM_SPLASH_ROOT"))

    def test_welcome_picture_is_on_the_root_before_the_window(self):
        """The root window shows the picture itself (painted before GTK
        loads): the screen isn't black while the window is still coming."""
        from PIL import Image
        login = self.sb.home / "login"
        login.mkdir()
        Image.new("RGB", (64, 36), (40, 120, 40)).save(login / "background.png")
        self.start("xm-splash", "welcome", XM_SPLASH_MAX="5", XM_LOGIN_DIR=str(login))
        wid = wait_for(self.splash_window, 10, what="the welcome screen")
        self.x._run("xdotool", "windowunmap", "--sync", str(wid))
        self.assertEqual(self.x.pixel(100, 100), (40, 120, 40), "the root, under the window")

    def test_welcome_logo_comes_up_out_of_the_login_picture(self):
        """The login screen has no Haskell logo: the root picture (what is
        on screen before the window) hasn't either, the window brings it."""
        from PIL import Image
        login = self.sb.home / "login"
        login.mkdir()
        Image.new("RGB", (64, 36), GREEN).save(login / "background.png")
        self.start("xm-splash", "welcome", XM_SPLASH_MAX="5", XM_LOGIN_DIR=str(login))
        wid = wait_for(self.splash_window, 10, what="the welcome screen")
        at = logo_point()
        wait_for(lambda: self.x.pixel(*at) == LOGO_PURPLE, 3, what="the logo up")
        self.x._run("xdotool", "windowunmap", "--sync", str(wid))
        self.assertEqual(self.x.pixel(*at), GREEN, "no logo on the root picture")

    def test_welcome_leaves_a_wallpaper_alone(self):
        self.x._run("xprop", "-root", "-f", "_XROOTPMAP_ID", "32x", "-set", "_XROOTPMAP_ID", "0x1234")
        self.start("xm-splash", "welcome", XM_SPLASH_MAX="5")
        wait_for(self.splash_window, 10, what="the welcome screen")
        self.assertEqual(self.x.root_prop("_XROOTPMAP_ID"), str(0x1234))
        self.assertIsNone(self.x.window_id_prop("_XM_SPLASH_ROOT"))

    def test_welcome_waits_for_xmonad_and_what_it_starts(self):
        left = self.pending()
        for name in ("xmonad", "picom", "xm-loading", "dunst", "xm-events", "xss-lock",
                     "xm-wifi-agent", "udiskie", "copyq", "gammastep"):
            self.assertIn(name, left)
        self.assertNotIn("xmobar", left, "the bar may come after")
        self.assertNotIn("trayer", left)
        self.assertNotIn("wallpaper", left, "no wallpaper set: nothing to wait for")

        self.x._run("xprop", "-root", "-f", "_NET_SUPPORTING_WM_CHECK", "32x",
                    "-set", "_NET_SUPPORTING_WM_CHECK", "0x1")
        for name in ("dunst", "xss-lock", "copyq"):
            self.sb.stub(name, STAYS_UP)
            self.start(name)
        left = wait_for(lambda: (l := self.pending()) and "copyq" not in l and l, 5, what="pending")
        for name in ("xmonad", "dunst", "xss-lock", "copyq"):
            self.assertNotIn(name, left)
        self.assertIn("udiskie", left)

    def test_welcome_waits_for_the_wallpaper_and_the_night_light_only_when_set(self):
        (self.sb.home / ".fehbg").write_text("feh --no-fehbg --bg-fill '/nowhere.jpg'\n")
        state = self.sb.home / ".local/state/xm-nightlight"
        state.parent.mkdir(parents=True)
        state.write_text("off\n")
        left = self.pending()
        self.assertIn("wallpaper", left)
        self.assertNotIn("gammastep", left)

    def test_another_display_s_programs_do_not_count(self):
        self.sb.stub("udiskie", STAYS_UP)
        self.start("udiskie", DISPLAY=":4242")
        time.sleep(0.2)
        self.sb.env["DISPLAY"] = self.x.display
        self.assertIn("udiskie", self.pending())

    def test_a_finished_test_s_late_programs_do_not_count(self):
        """A test's X server stops, its "sleep 2; copyq" starts later, and
        the next test's X server got the same display number: copyq
        counted as started (it failed now and then)."""
        self.sb.stub("udiskie", STAYS_UP)
        other = self.sb.root / "other-run"
        other.mkdir()
        self.start("udiskie", XDG_RUNTIME_DIR=str(other))
        time.sleep(0.2)
        self.sb.env["XDG_RUNTIME_DIR"] = str(self.sb.run_dir)
        self.assertIn("udiskie", self.pending())

    # --- goodbye ---

    def test_goodbye_shows_then_does_it(self):
        p = self.start("xm-splash", "goodbye", "poweroff")
        wid = wait_for(self.splash_window, 10, what="the goodbye screen")
        self.assertTrue(self.override_redirect(wid))
        wait_for(lambda: "systemctl poweroff" in self.sb.calls(), 5, what="systemctl poweroff")
        calls = self.sb.calls()
        self.assertLess(calls.index("xm-lock-image"), calls.index("systemctl poweroff"),
                        "the screen is read before it goes out of focus")
        time.sleep(0.3)
        self.assertIsNone(p.poll(), "it stays until the session ends")
        self.assertTrue(self.splash_window())

    def goodbye_on_green(self, action):
        from PIL import Image
        shot = self.sb.run_dir / "xm-lock" / "screen.png"
        shot.parent.mkdir(exist_ok=True)
        Image.new("RGB", SCREEN, GREEN).save(shot)
        self.sb.stub("xm-lock-image", LOG_STUB + f"echo {shot}\n")
        for name in ("systemctl", "loginctl"):   # the logo seen before the action is under way
            self.sb.stub(name, LOG_STUB + "sleep 1\n")
        self.sb.env["XDG_SESSION_ID"] = "7"
        mod = load_splash()
        glyph, _, doing, cmd = mod.ACTIONS[action]
        cmd = cmd[:-1] + ["7"] if action == "logout" else cmd
        self.start("xm-splash", "goodbye", action)
        wait_for(self.splash_window, 10, what="the goodbye screen")
        at = logo_point((glyph, doing))
        wait_for(lambda: self.x.pixel(*at) == LOGO_PURPLE, 3, what="the logo shown")
        wait_for(lambda: " ".join(cmd) in self.sb.calls(), 5, what=" ".join(cmd))
        return at

    def test_goodbye_dims_the_logo(self):
        for action in ("logout", "reboot", "poweroff"):
            with self.subTest(action=action):
                self.stop_all()
                self.procs.clear()
                wait_for(lambda: self.splash_window() is None, 5, what="the last one gone")
                at = self.goodbye_on_green(action)
                wait_for(lambda: self.x.pixel(*at) == GREEN, 3, what="the logo dimmed into the picture")
                self.assertTrue(self.splash_window(), "the screen itself stays")

    def test_goodbye_each_action(self):
        for action, call in [("reboot", "systemctl reboot"), ("logout", "loginctl terminate-session 7")]:
            with self.subTest(action=action):
                self.sb.clear_calls()
                self.start("xm-splash", "goodbye", action, XDG_SESSION_ID="7")
                wait_for(lambda: call in self.sb.calls(), 10, what=call)

    def test_goodbye_that_fails_goes_away_with_a_pop_up(self):
        self.sb.stub("systemctl", LOG_STUB + "echo 'Access denied' >&2\nexit 1\n")
        p = self.start("xm-splash", "goodbye", "poweroff")
        self.assertEqual(p.wait(15), 0, p.stderr.read())
        self.assertIsNone(self.splash_window())
        pop = [c for c in self.sb.calls() if c.startswith("xm-notify")]
        self.assertEqual(len(pop), 1, self.sb.calls())
        self.assertRegex(pop[0], r"^xm-notify -u critical session .*Shut down didn't happen Access denied$")

    def test_goodbye_removes_the_screenshot(self):
        """The sharp screen blurred, like the lock's: it lives only in memory."""
        from PIL import Image
        shot = self.sb.run_dir / "xm-lock" / "screen.png"
        shot.parent.mkdir()
        Image.new("RGB", SCREEN, (40, 120, 40)).save(shot)
        self.sb.stub("xm-lock-image", LOG_STUB + f"echo {shot}\n")
        self.start("xm-splash", "goodbye", "poweroff")
        wait_for(self.splash_window, 10, what="the goodbye screen")
        wait_for(lambda: "systemctl poweroff" in self.sb.calls(), 5, what="systemctl poweroff")
        self.assertFalse(shot.exists())
        self.assertEqual(self.x.pixel(100, 100), (40, 120, 40), "the screenshot, behind the logo")

    def test_session_menu_says_goodbye_first(self):
        """Log out, reboot and shut down go through the goodbye screen; lock
        and suspend don't."""
        for line, call in [(3, "xm-splash goodbye logout"), (4, "xm-splash goodbye reboot"),
                           (5, "xm-splash goodbye poweroff"), (1, "loginctl lock-session"),
                           (2, "systemctl suspend")]:
            with self.subTest(entry=line):
                self.sb.stub("xm-splash")   # here only what xm-session runs
                self.sb.stub("xm-dmenu", f"#!/bin/sh\nsed -n {line}p\n")
                self.sb.clear_calls()
                r = self.sb.run("xm-session")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.sb.calls(), [call])


class Picture(unittest.TestCase):
    """The logo's fade: the picture without and with it, mixed."""

    def setUp(self):
        import cairo
        self.cairo, self.mod = cairo, load_splash()
        self.bare = self.mod.render_picture((340, 240), [], None, None, logo=False)
        self.full, self.box = self.mod.add_logo(self.bare, None)
        x, y, w, h = self.box
        self.at = (x + 1 + round(9 * (w - 3) / 17), y + 1 + round(5 * (h - 3) / 12))

    def pixel(self, surf, at):
        surf.flush()
        b, g, r, a = bytes(surf.get_data()[at[1] * surf.get_stride() + at[0] * 4:][:4])
        return r, g, b, a

    def drawn(self, alpha, logo):
        out = self.cairo.ImageSurface(self.cairo.FORMAT_ARGB32, 340, 240)
        self.mod.blend(self.cairo.Context(out), self.bare, self.full, self.box, alpha, logo)
        return out

    def test_bare_has_no_logo(self):
        self.assertEqual(self.pixel(self.bare, self.at), self.pixel(self.bare, (5, 5)))
        self.assertEqual(self.pixel(self.full, self.at)[:3], LOGO_PURPLE)
        self.assertEqual(self.pixel(self.full, (5, 5)), self.pixel(self.bare, (5, 5)))

    def test_logo_mixes_in(self):
        bg = self.pixel(self.bare, self.at)
        for logo in (0.0, 0.5, 1.0):
            with self.subTest(logo=logo):
                got = self.pixel(self.drawn(1.0, logo), self.at)
                want = [round(b + (l - b) * logo) for b, l in zip(bg[:3], LOGO_PURPLE)]
                for g, w in zip(got[:3], want):
                    self.assertLessEqual(abs(g - w), 1, (got, want))
                self.assertEqual(got[3], 255)

    def test_see_through_mid_fade_is_one_blend(self):
        """Half shown, logo half in: half the mix, not the logo laid twice."""
        got = self.pixel(self.drawn(0.5, 0.5), self.at)
        mix = self.pixel(self.drawn(1.0, 0.5), self.at)
        self.assertLessEqual(abs(got[3] - 128), 1)
        for g, m in zip(got[:3], mix[:3]):   # premultiplied
            self.assertLessEqual(abs(g - m / 2), 1.5, (got, mix))


class ProcessNames(unittest.TestCase):
    """What the welcome screen waits for is found by process name."""

    def test_a_name_cut_mid_character_is_no_error(self):
        # The kernel keeps 15 bytes of a name: a long Cyrillic one ends
        # mid-character. Reading it as text raised, the splash's timer died
        # with it, and the splash stayed over the whole session.
        import subprocess
        mod = load_splash()
        child = subprocess.Popen([sys.executable, "-c", (
            "import ctypes, sys; ctypes.CDLL(None).prctl(15, 'приложение'.encode(), 0, 0, 0); "
            "sys.stdout.write('ok\\n'); sys.stdout.flush(); sys.stdin.read()")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        def stop():
            child.kill()
            child.wait(5)
            child.stdin.close()
            child.stdout.close()
        self.addCleanup(stop)
        self.assertEqual(child.stdout.readline().strip(), "ok")
        comm = Path(f"/proc/{child.pid}/comm").read_bytes()
        with self.assertRaises(UnicodeDecodeError):   # the trap is really set
            comm.decode()
        self.assertEqual(mod.running({"no-such-program"}), set())


if __name__ == "__main__":
    unittest.main()
