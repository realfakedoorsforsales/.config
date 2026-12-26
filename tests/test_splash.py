"""xm-splash: the welcome screen at login and the goodbye screen of the
session menu, in Xvfb. systemctl, loginctl and pop-ups are stubs: nothing
here logs you out or powers anything off."""
import sys
import subprocess
import time
import unittest

from pathlib import Path

from test_workspace_zoom import ThroughPicom
from xmtest import BIN, LOG_STUB, SCREEN, TESTS, Sandbox, Window, Xmonad, Xvfb, wait_for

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


def logo_point(what="welcome"):
    """A pixel well inside the logo's lambda (units (9, 5) of 17 x 12), on
    the test screen (no RandR monitors: the whole screen is the primary)."""
    import cairo
    mod = load_splash()
    cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 1, 1))
    left, top, lw, lh = mod.place(cr, SCREEN, None, mod.xm_logo.PROMPTS[what]).box
    return round(left + 9 * lw / 17), round(top + 5 * lh / 12)


class SplashCase(unittest.TestCase):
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


class Splash(SplashCase):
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

    def test_the_bar_and_tray_open_after_the_welcome_screen(self):
        """As xmonad started them they opened during it: the bar's frost was
        a white strip flashing at the bottom."""
        from PIL import Image, ImageGrab
        login = self.sb.home / "login"
        login.mkdir()
        Image.new("RGB", (64, 36), GREEN).save(login / "background.png")
        self.sb.unstub("xm-tray")
        (self.sb.realbin / "xm-tray").symlink_to(BIN / "xm-tray")
        dock = f"sleep 20 | exec python3 {TESTS}/xclient.py --type dock --strut-bottom 30 --colour ffffff"
        self.sb.stub("xmobar", LOG_STUB + f"{dock} --class xmobar --size 1900x24\n")
        self.sb.stub("trayer", LOG_STUB + f"{dock} --class panel --size 64x24\n")
        p = self.start("xm-splash", "welcome", XM_SPLASH_MAX="2.5", XM_LOGIN_DIR=str(login))
        time.sleep(0.2)   # ~0.35 s at a real login
        xm = Xmonad(self.x)
        self.addCleanup(xm.stop)
        started = lambda name: any(c.startswith(name) for c in self.sb.calls())
        up, end = False, time.monotonic() + 15
        while not (started("xmobar") or started("trayer")) and time.monotonic() < end:
            strip = ImageGrab.grab(bbox=(0, 1040, *SCREEN), xdisplay=self.x.display)
            self.assertNotIn((255, 255, 255), {c for _, c in strip.getcolors(1 << 20)}, "the bar showed")
            up = up or self.splash_window() is not None
        self.assertTrue(up, "started before the welcome screen was even up")
        self.assertIsNone(self.splash_window(), "started under it")
        wait_for(lambda: started("xmobar") and started("trayer"), 2, what="both the bar and tray")
        self.assertFalse(started("copyq"), "before the tray: its icon wouldn't show")
        wait_for(lambda: started("copyq"), 4, what="CopyQ")
        p.wait(5)
        self.sb.clear_calls()
        start = time.monotonic()
        xm.restart()   # Alt+Q: no welcome screen, no wait
        wait_for(lambda: started("xmobar"), 2, what="the bar after a restart")
        # xmonad stops only a bar its own command started: one from before an
        # update stayed under the new one
        ran = [c for c in self.sb.calls() if "xmobar" in c.split("/")[0]]
        self.assertLess(ran.index("pkill -x xmobar"), next(i for i, c in enumerate(ran) if c.startswith("xmobar ")))
        self.assertLess(time.monotonic() - start, 3)

    def test_a_welcome_screen_that_dies_does_not_keep_the_bar_away(self):
        p = self.start("xm-splash", "welcome", XM_SPLASH_MAX="12")
        wait_for(self.splash_window, 10, what="the welcome screen")
        lock = self.sb.run_dir / "xm-splash.lock"
        held = lambda: self.sb.run("flock", "-s", "-n", lock, "true").returncode != 0
        self.assertTrue(held())
        p.kill()
        p.wait()
        self.assertFalse(held())

    def test_welcome_logo_is_drawn_on_the_login_picture(self):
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
                     "xm-wifi-agent", "udiskie", "gammastep"):
            self.assertIn(name, left)
        self.assertNotIn("xmobar", left, "the bar may come after")
        self.assertNotIn("trayer", left)
        self.assertNotIn("copyq", left, "it waits for this screen: they'd wait for each other")
        self.assertNotIn("wallpaper", left, "no wallpaper set: nothing to wait for")

        self.x._run("xprop", "-root", "-f", "_NET_SUPPORTING_WM_CHECK", "32x",
                    "-set", "_NET_SUPPORTING_WM_CHECK", "0x1")
        for name in ("dunst", "xss-lock"):
            self.sb.stub(name, STAYS_UP)
            self.start(name)
        left = wait_for(lambda: (l := self.pending()) and "xss-lock" not in l and l, 5, what="pending")
        for name in ("xmonad", "dunst", "xss-lock"):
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
        self.sb.env["XDG_SESSION_ID"] = "7"
        mod = load_splash()
        cmd = mod.ACTIONS[action][-1]
        cmd = cmd[:-1] + ["7"] if action == "logout" else cmd
        self.start("xm-splash", "goodbye", action)
        at = logo_point(action)   # the logo over the picture: neither X's black nor green
        wait_for(lambda: self.x.pixel(*at) not in ((0, 0, 0), GREEN), 10, what="the logo shown")
        self.assertNotIn(" ".join(cmd), self.sb.calls(), "it ran before the logo was undrawn")
        wait_for(lambda: " ".join(cmd) in self.sb.calls(), 5, what=" ".join(cmd))
        return at

    def test_goodbye_undraws_the_logo_before_the_action(self):
        """X stops ~25 ms into a power off and the panel keeps the last
        frame: undrawn once it was under way, the logo stood there whole
        until the power went."""
        for action in ("logout", "reboot", "poweroff"):
            with self.subTest(action=action):
                self.stop_all()
                self.procs.clear()
                self.sb.clear_calls()
                wait_for(lambda: self.splash_window() is None, 5, what="the last one gone")
                self.x._run("xsetroot", "-solid", "black")   # the last one's picture
                at = self.goodbye_on_green(action)
                self.assertEqual(self.x.pixel(*at), GREEN, "the logo is still there as the action runs")
                self.assertTrue(self.splash_window(), "the screen itself stays")
                ran = [c for c in self.sb.calls() if c.startswith(("systemctl", "loginctl"))]
                self.assertEqual(len(ran), 1, ran[:5])

    def test_goodbye_each_action(self):
        for action, call in [("reboot", "systemctl reboot"), ("logout", "loginctl terminate-session 7")]:
            with self.subTest(action=action):
                self.sb.clear_calls()
                self.start("xm-splash", "goodbye", action, XDG_SESSION_ID="7")
                wait_for(lambda: call in self.sb.calls(), 10, what=call)

    def test_two_goodbye_screens_both_get_to_their_action(self):
        """Log out pressed twice: each raised itself over the other without
        end, thousands of times, and neither drew or did anything (once the
        logo's frames redrew only its own area)."""
        for _ in range(3):   # it took hold about every third time
            self.sb.clear_calls()
            for action in ("reboot", "poweroff"):
                self.start("xm-splash", "goodbye", action)
            for action in ("reboot", "poweroff"):
                wait_for(lambda: f"systemctl {action}" in self.sb.calls(), 4, what=action)
            for p in self.procs[-2:]:
                p.kill()
                p.wait()

    def program(self, name, body=STAYS_UP, **env):
        """A running program of this session (or, by env, of another)."""
        self.sb.stub(name, body)
        p = subprocess.Popen([str(self.sb.stubs / name)], env={**self.sb.env, **env}, stderr=subprocess.PIPE,
                             start_new_session=True)
        self.procs.append(p)
        wait_for(lambda: Path(f"/proc/{p.pid}/comm").read_text().strip() == name[:15], what=name)
        return p

    def test_logout_closes_the_programs_then_xmonad_exits(self):
        """loginctl terminate-session stopped GDM's own process too, which
        hung: 90 s of black console before the login screen."""
        xm = Xmonad(self.x)
        self.addCleanup(xm.stop)
        prog = self.program("someprog")
        p = self.start("xm-splash", "goodbye", "logout", XDG_SESSION_ID="7")
        wait_for(lambda: prog.poll() is not None, 10, what="the program closed")
        self.assertEqual(xm.proc.wait(5), 0, "xmonad didn't exit by itself")
        self.assertFalse([c for c in self.sb.calls() if c.startswith("loginctl")])
        self.assertIsNone(p.poll(), "the goodbye screen went before X did")
        self.assertTrue(self.splash_window())

    def test_logout_touches_only_this_session(self):
        """Not another display's programs, nor another runtime folder's: the
        tests run inside your own session."""
        # an old one: doesn't know _XM_LOGOUT (its own sleep is stopped as a program is)
        xmonad = self.program("xmonad-fake", "#!/bin/bash\nwhile :; do sleep 0.2; done\n")
        mine = self.program("mine")
        display = self.program("display", DISPLAY=":4242")
        runtime = self.program("runtime", XDG_RUNTIME_DIR="/nonexistent")
        self.start("xm-splash", "goodbye", "logout", XDG_SESSION_ID="7")
        self.assertEqual(mine.wait(10), -15)
        self.assertEqual(xmonad.wait(6), -15, "not stopped when it didn't answer")
        self.assertIsNone(display.poll())
        self.assertIsNone(runtime.poll())

    def test_logout_without_an_xmonad_of_this_display_stops_nothing(self):
        other = self.program("xmonad-other", DISPLAY=":4242")
        mine = self.program("mine")
        self.start("xm-splash", "goodbye", "logout", XDG_SESSION_ID="7")
        wait_for(lambda: "loginctl terminate-session 7" in self.sb.calls(), 10, what="loginctl")
        time.sleep(0.3)
        self.assertIsNone(other.poll())
        self.assertIsNone(mine.poll())

    def test_logout_does_not_wait_for_good(self):
        """A program that ignores the request is killed after 5 s."""
        xmonad = self.program("xmonad-fake")
        stuck = self.program("stuck", "#!/bin/bash\ntrap '' TERM\nwhile :; do sleep 0.2; done\n")
        start = time.monotonic()
        self.start("xm-splash", "goodbye", "logout", XDG_SESSION_ID="7")
        self.assertEqual(stuck.wait(12), -9)
        self.assertGreater(time.monotonic() - start, 5, "no time to close")
        xmonad.wait(6)

    def test_goodbye_picture_stays_once_its_window_is_gone(self):
        """As the session ends the window goes before X: black, or the
        desktop, flashed there. The root shows the same picture."""
        self.goodbye_on_green("poweroff")
        wait_for(lambda: "systemctl poweroff" in self.sb.calls(), what="the action")
        time.sleep(1.5)
        self.procs[-1].kill()
        self.procs[-1].wait()
        wait_for(lambda: self.splash_window() is None, what="the window gone")
        self.assertEqual(self.x.pixel(100, 100), GREEN)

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


class ClosesWindows(ThroughPicom):
    """Before the goodbye screen every window closes as with Alt+Shift+C,
    puff and all, and its program gets to quit: X stops ~25 ms into a power
    off, and they all ended there and then."""
    real = ("xm-splash", "xm-loading")

    def setUp(self):
        super().setUp()
        self.sb.stub("busctl", "#!/bin/sh\necho 's \"yes\"'\n")
        self.sb.clear_calls()

    def goodbye(self, action="poweroff"):
        p = self.sb.popen("xm-splash", "goodbye", action, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.addCleanup(p.stderr.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def shown(self, cls):
        return self.x._run("xdotool", "search", "--onlyvisible", "--classname", f"^{cls}$").stdout.split()

    def happened(self, *what, timeout=15):
        """The calls in order, once the last of what is among them."""
        wait_for(lambda: what[-1] in self.sb.calls(), timeout, what=what[-1])
        calls = [c for c in self.sb.calls() if c in what]
        self.assertEqual(calls, list(what))

    def test_every_window_puffs_then_the_screen_then_the_power_off(self):
        for ws, cls in (("Right", "Hidden"), ("Left", "One"), (None, "Two")):
            self.window(cls=cls, closes_after=0)
            if ws:
                self.x.key(f"ctrl+alt+{ws}")
                time.sleep(0.3)
        wait_for(lambda: not self.shown("xm-puff"), what="no puff before")
        self.goodbye()
        puffs, end = 0, time.monotonic() + 10
        while not self.shown("xm-splash") and time.monotonic() < end:
            puffs = max(puffs, len(self.shown("xm-puff")))
        self.assertEqual(puffs, 2, "one for each window on this workspace")
        self.assertEqual(self.shown("xm-puff"), [], "the screen came over a puff")
        calls = self.sb.calls()
        for cls in ("Hidden", "One", "Two"):
            self.assertIn(f"{cls} window closed", calls)
            self.assertIn(f"{cls} quit", calls)
        self.assertIn("xm-lock-image", calls)
        wait_for(lambda: "systemctl poweroff" in self.sb.calls(), what="the power off")
        self.assertIsNone(self.xm.proc.poll(), "xmonad was closed too")

    def test_a_heavy_program_gets_its_time(self):
        """2 s for its window, 2 s more to save: both waited for, the user
        told why, and it is never cut off."""
        self.window(cls="Heavy", closes_after=2000, quits_after=2000)
        self.goodbye()
        wait_for(lambda: any(c.startswith("xm-notify") for c in self.sb.calls()), 3, what="the pop-up")
        self.assertRegex([c for c in self.sb.calls() if c.startswith("xm-notify")][0],
                         r"Shutting down Waiting for python3 to close$")
        self.assertEqual(self.shown("xm-splash"), [], "the screen hid the window still closing")
        self.happened("Heavy window closed", "Heavy quit", "systemctl poweroff")

    def test_one_that_stays_in_the_tray_is_told_to_quit(self):
        self.window(cls="Tray", closes_after=0, to_tray=True)
        start = time.monotonic()
        self.goodbye()
        self.happened("Tray window closed", "Tray told to quit", "systemctl poweroff")
        self.assertLess(time.monotonic() - start, 5, "waited for it to quit by itself")

    def test_one_that_never_closes_does_not_stop_it(self):
        """Hung, or asking about unsaved work nobody answers."""
        self.window(cls="Stuck", closes_after=-1)
        start = time.monotonic()
        self.goodbye()
        self.happened("Stuck told to quit", "systemctl poweroff", timeout=20)
        self.assertGreater(time.monotonic() - start, load_splash().WINDOWS_S, "no time to answer")

    def test_a_refused_power_off_closes_nothing(self):
        self.sb.stub("busctl", "#!/bin/sh\necho 's \"no\"'\n")
        self.sb.stub("systemctl", LOG_STUB + "echo 'Operation inhibited' >&2\nexit 1\n")
        w = self.window(cls="Kept", closes_after=0)
        self.assertEqual(self.goodbye().wait(15), 0)
        self.assertTrue(w.mapped())
        self.assertNotIn("Kept window closed", self.sb.calls())

    def test_a_place_holder_is_not_closed(self):
        """xmonad's stand-in for a window just closed: closing it ended xmonad."""
        self.window(cls="Stays", closes_after=0)
        w = self.window(cls="Goes", closes_after=0)
        w.close(hide_first=True)
        self.goodbye()   # within its puff
        wait_for(lambda: "systemctl poweroff" in self.sb.calls(), 15, what="the power off")
        self.assertIsNone(self.xm.proc.poll(), "xmonad was closed")

    def test_log_out_closes_them_too(self):
        self.window(cls="One", closes_after=0, quits_after=1000)
        self.goodbye("logout")
        self.assertEqual(self.xm.proc.wait(15), 0)
        self.happened("One window closed", "One quit")


class SplashTiming(SplashCase):
    """What counts frames: tests/run runs these alone, last (QUIET)."""

    def test_welcome_picture_comes_up_out_of_the_black(self):
        """X starts black for over a second: the picture popping on after it
        was a flash. On the root, before GTK's window; only brighter."""
        from PIL import Image
        login = self.sb.home / "login"
        login.mkdir()
        Image.new("RGB", (64, 36), GREEN).save(login / "background.png")
        self.start("xm-splash", "welcome", XM_SPLASH_MAX="3", XM_LOGIN_DIR=str(login))
        seen, end = [], time.monotonic() + 10
        while (not seen or seen[-1] != GREEN) and time.monotonic() < end:
            seen.append(self.x.pixel(100, 100))
        steps = sorted(set(seen), key=seen.index)
        self.assertEqual((steps[0], steps[-1]), ((0, 0, 0), GREEN))
        self.assertGreaterEqual(len(steps), 6, f"it popped on: {steps}")
        self.assertEqual(steps, sorted(steps), "darker again on the way")
        self.assertIsNone(self.splash_window(), "the window came before the picture was up")
        wait_for(self.splash_window, 5, what="the welcome screen")
        for _ in range(20):   # the window over it is the same picture: no step between them
            self.assertEqual(self.x.pixel(100, 100), GREEN)

    def test_a_window_shown_later_is_covered_at_once(self):
        """The bar, a pop-up and the tray showed over it for up to 0.1 s."""
        self.start("xm-splash", "welcome", XM_SPLASH_MAX="12")
        wait_for(self.splash_window, 10, what="the welcome screen")
        time.sleep(load_splash().xm_logo.DRAW_S + 0.2)   # the logo drawn: its frames can add one to a look
        # A look at the screen takes ~30 ms itself, so looks are counted, not
        # time (a limit of 40 ms failed half the runs): covered at once, the
        # second look at the latest finds it covered (7 of 8: one may be late
        # on a busy machine); looked after every 0.1 s that is luck once in 250.
        looks = []
        for n in range(8):
            w = Window(self.x, cls="Dunst", popup=True, colour="ff0000")
            self.addCleanup(w.close)
            seen = 0
            while self.x.pixel(110, 110) == (255, 0, 0):
                seen += 1
                self.assertLess(seen, 10, "never covered")
            looks.append(seen)
            time.sleep(0.013 * n)
        self.assertGreaterEqual(sum(n <= 1 for n in looks), 7, f"looks that still showed it: {looks}")


class Picture(unittest.TestCase):
    """The logo's drawing on the picture, and the fades around it."""
    PROMPT = ":quit system"

    def setUp(self):
        import cairo
        self.cairo, self.mod = cairo, load_splash()
        self.bare = self.mod.render_picture((340, 240), [], None, None, self.PROMPT)
        self.full, self.sign = self.mod.add_logo(self.bare, None, self.PROMPT)
        self.box = self.sign.box
        x, y, w, h = self.box
        self.at = (round(x + 9 * w / 17), round(y + 5 * h / 12))

    def pixel(self, surf, at):
        surf.flush()
        b, g, r, a = bytes(surf.get_data()[at[1] * surf.get_stride() + at[0] * 4:][:4])
        return r, g, b, a

    def drawn(self, alpha, logo, **kw):
        out = self.cairo.ImageSurface(self.cairo.FORMAT_ARGB32, 340, 240)
        self.mod.blend(self.cairo.Context(out), self.bare, self.full, self.sign, alpha, logo, **kw)
        return out

    def test_bare_has_no_logo(self):
        self.assertEqual(self.pixel(self.bare, self.at), self.pixel(self.bare, (5, 5)))
        self.assertEqual(self.pixel(self.full, self.at)[:3], LOGO_PURPLE)
        self.assertEqual(self.pixel(self.full, (5, 5)), self.pixel(self.bare, (5, 5)))

    def picture_bytes(self, logo):
        """The picture's bytes with the logo drawn that far."""
        out = self.drawn(1.0, logo)
        out.flush()
        return bytes(out.get_data())

    def test_logo_is_drawn_outline_first_then_filled(self):
        bg = self.pixel(self.bare, self.at)[:3]
        left, top, w, h = self.box
        edge = (round(left + 6 * w / 17), round(top + 3 * h / 12))   # on the lambda's outline, (6, 3)
        self.assertEqual(self.pixel(self.drawn(1.0, 0.5), self.at)[:3], bg, "filled before its outline")
        near = [self.pixel(self.drawn(1.0, 0.5), (edge[0] + d, edge[1]))[:3] for d in (-1, 0, 1)]
        self.assertGreater(max(sum(c) for c in near), sum(LOGO_PURPLE), "no light outline")
        got = self.pixel(self.drawn(1.0, 0.95), self.at)
        for g, w in zip(got[:3], LOGO_PURPLE):
            self.assertLessEqual(abs(g - w), 1, got)
        self.assertEqual(got[3], 255)

    def test_drawing_starts_from_nothing_and_ends_in_the_logo(self):
        """No jump at either end: the first and last frames of the drawing
        are next to the bare picture and to the logo itself."""
        for logo, end in ((0.0001, 0.0), (0.9999, 1.0)):
            with self.subTest(logo=logo):
                a, b = self.picture_bytes(logo), self.picture_bytes(end)
                self.assertLess(sum(abs(x - y) > 12 for x, y in zip(a, b)), 40)

    def letters(self, surf):
        """How many pixels of the prompt's line are drawn on."""
        surf.flush()
        x, y, w, h = map(round, (self.box[0], self.sign.baseline - self.sign.height, self.box[2], self.sign.height * 1.3))
        plain = self.pixel(self.bare, (5, 5))[:3]
        return sum(self.pixel(surf, (i, j))[:3] != plain for i in range(x, x + w) for j in range(y, y + h))

    def test_goodbye_s_prompt_stays_when_the_logo_is_undrawn(self):
        """The panel's last frame, ~6 s: it says what is happening."""
        whole = self.letters(self.full)
        self.assertGreater(whole, 100)
        for logo in (0.5, 0.0):
            self.assertEqual(self.letters(self.drawn(1.0, logo)), whole)

    def test_welcome_types_its_prompt_with_the_logo(self):
        """Not on the login screen's picture, whole with the logo."""
        self.bare = self.mod.render_picture((340, 240), [], None, None)
        self.full, self.sign = self.mod.add_logo(self.bare, None, ":load xmonad", typing=True)
        seen = [self.letters(self.drawn(1.0, logo, typing=True)) for logo in (0, 0.2, 0.4, 0.99, 1)]
        self.assertEqual(seen[0], 0)
        self.assertEqual(seen, sorted(seen))
        self.assertLess(seen[1], seen[2])
        self.assertEqual(seen[-2], seen[-1])
        self.assertGreater(self.letters(self.drawn(1.0, 1, typing=True, cursor=True)), seen[-1], "no cursor")

    def test_each_shape_has_its_times(self):
        mod = self.mod.xm_logo
        shapes = sum(len(group) for _, group in mod.LOGO)
        self.assertEqual((len(mod.LOGO_TRACE), len(mod.LOGO_WASH)), (shapes, shapes))
        for t0, t1 in mod.LOGO_TRACE + mod.LOGO_WASH:
            self.assertTrue(0 <= t0 < t1 <= 1, (t0, t1))

    def test_the_pen_goes_round_the_outline(self):
        cr = self.cairo.Context(self.bare)
        square = [(0, 0), (2, 0), (2, 2), (0, 2)]
        for part, at in ((0, (0, 0)), (0.125, (1, 0)), (0.5, (2, 2)), (0.875, (0, 1)), (1, (0, 0))):
            self.assertEqual(self.mod.xm_logo.trace(cr, square, part), at)

    def test_see_through_half_drawn_is_one_blend(self):
        """Half shown, the lambda half filled: half the mix, not the logo laid twice."""
        got = self.pixel(self.drawn(0.5, 0.75), self.at)
        mix = self.pixel(self.drawn(1.0, 0.75), self.at)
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
