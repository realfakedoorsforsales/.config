"""Small scripts, with their outside programs stubbed."""
import configparser
import fcntl
import hashlib
import importlib.machinery
import importlib.util
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from PIL import ImageGrab

from xmtest import BIN, BRIGHTNESS_SYSFS, LOG_STUB, REPO, Sandbox, Window, XkbState, Xvfb, cheat_sheet, wait_for

IP_ONLINE = LOG_STUB + 'echo "1.1.1.1 via 192.168.1.1 dev wlp3s0 src 192.168.1.23 uid 1000 \\    cache"\n'
IP_OFFLINE = LOG_STUB + 'echo "RTNETLINK answers: Network is unreachable" >&2; exit 2\n'


class ScriptCase(unittest.TestCase):
    real = ()

    def setUp(self):
        self.sb = Sandbox(real=self.real)
        self.addCleanup(self.sb.cleanup)


class Ip(ScriptCase):
    real = ("xm-ip",)

    def test_bar_shows_the_address(self):
        self.sb.stub("ip", IP_ONLINE)
        self.assertIn(" 192.168.1.23", self.sb.run("xm-ip", "bar").stdout)

    def test_bar_says_offline_instead_of_failing(self):
        self.sb.stub("ip", IP_OFFLINE)
        r = self.sb.run("xm-ip", "bar")
        self.assertEqual(r.returncode, 0)
        self.assertIn("offline", r.stdout)

    def test_click_copies_the_address(self):
        self.sb.stub("ip", IP_ONLINE)
        self.sb.stub("copyq", LOG_STUB + 'cat >"$XM_TEST_LOG.clip"\n')
        self.sb.run("xm-ip", "copy")
        self.assertEqual(Path(str(self.sb.log) + ".clip").read_text(), "192.168.1.23")
        self.assertTrue(any(c.startswith("xm-notify network") and "copied" in c for c in self.sb.calls()))

    def test_click_when_offline(self):
        self.sb.stub("ip", IP_OFFLINE)
        r = self.sb.run("xm-ip", "copy")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("copyq copy -", self.sb.calls())


class Launchers(ScriptCase):
    real = ("xm-nvrun", "xm-claude", "xm-notify")

    def test_nvrun_puts_the_program_on_nvidia(self):
        # what ~/.xsessionrc sets for everything else: AMD
        self.sb.env.update(MOZ_DRM_DEVICE="/dev/dri/renderD129", LIBVA_DRIVER_NAME="radeonsi",
                           __EGL_VENDOR_LIBRARY_FILENAMES="/usr/share/glvnd/egl_vendor.d/50_mesa.json")
        out = self.sb.run("xm-nvrun", "env").stdout
        for var in ("__NV_PRIME_RENDER_OFFLOAD=1", "__GLX_VENDOR_LIBRARY_NAME=nvidia",
                    "__VK_LAYER_NV_optimus=NVIDIA_only",
                    "__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json"):
            self.assertIn(var, out.splitlines())
        self.assertFalse([v for v in out.splitlines() if v.startswith(("MOZ_DRM_DEVICE=", "LIBVA_DRIVER_NAME="))])
        self.assertEqual(self.sb.run("xm-nvrun").returncode, 2)

    def test_claude_starts_with_the_white_tray_icon(self):
        self.sb.stub("claude-desktop", LOG_STUB + 'echo "$XDG_CURRENT_DESKTOP"\n')
        self.sb.env["XDG_CURRENT_DESKTOP"] = "xmonad"
        r = self.sb.run("xm-claude", "--some-arg")
        self.assertEqual(r.stdout.strip(), "xmonad:GNOME")
        self.assertIn("claude-desktop --some-arg", self.sb.calls())

    def test_notify_replaces_by_tag_and_draws_a_bar(self):
        self.sb.run("xm-notify", "-v", "40", "volume", "Volume", "40%")
        self.assertIn("notify-send -a xmonad -u low -h string:x-dunst-stack-tag:volume "
                      "-h int:value:40 Volume 40%", self.sb.calls())
        self.assertEqual(self.sb.run("xm-notify", "only-a-tag").returncode, 2)


class Build(unittest.TestCase):
    """xmonad/build, run at every login and by xmonad --recompile."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="xm-test-build-"))
        self.addCleanup(shutil.rmtree, self.d)
        shutil.copy2(REPO / "xmonad/build", self.d)
        (self.d / "xmonad.hs").write_text("main :: IO ()\nmain = pure ()\n")
        self.binary = self.d / "xmonad-x86_64-linux"
        self.binary.write_text("old binary")
        self.later = time.time() + 5
        os.utime(self.binary, (self.later, self.later))
        os.utime(self.d / "build", (self.later - 10, self.later - 10))
        self.path = self.d / "path"
        self.path.mkdir()

    def build(self):
        env = {"PATH": f"{self.path}:/usr/bin:/bin", "HOME": str(self.d)}
        return subprocess.run(["/bin/sh", "./build", str(self.binary)], cwd=self.d, env=env,
                              capture_output=True, text=True, timeout=300)

    def rebuilt(self):
        return self.binary.read_bytes() != b"old binary"

    def test_skips_ghc_when_nothing_changed(self):
        """No 2 s rebuild at every login."""
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.rebuilt())

    def test_rebuilds_after_the_build_script_changed(self):
        os.utime(self.d / "build", (self.later + 5, self.later + 5))
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.rebuilt(), "a changed ghc command line was never used")

    def test_rebuilds_a_binary_that_cannot_start(self):
        """A release upgrade replaced a library it links: every login
        failed, and xmonad --recompile said all was well."""
        ldd = self.path / "ldd"
        ldd.write_text("#!/bin/sh\necho '\tlibffi.so.7 => not found'\n")
        ldd.chmod(0o755)
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.rebuilt())


class TestRunner(unittest.TestCase):
    """tests/run itself: a test file that breaks fails the run (it said
    "OK, 0 tests" and the pre-push hook let the push through)."""

    def run_with(self, broken):
        d = Path(tempfile.mkdtemp(prefix="xm-test-run-"))
        self.addCleanup(shutil.rmtree, d)
        shutil.copy2(REPO / "tests/run", d)
        (d / "test_a_good.py").write_text("import unittest\nclass A(unittest.TestCase):\n"
                                          "    def test_ok(self):\n        pass\n")
        (d / "test_b_broken.py").write_text(broken)
        (d / "test_c_good.py").write_text((d / "test_a_good.py").read_text())
        env = {**os.environ, "XDG_CACHE_HOME": str(d / "cache")}
        env.pop("XM_TEST_CACHE", None)
        return subprocess.run([str(d / "run")], env=env, capture_output=True, text=True, timeout=120)

    def test_a_syntax_error_fails_the_run(self):
        r = self.run_with("def broken(:\n")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FAILED", r.stderr)

    def test_an_error_at_import_fails_the_run(self):
        r = self.run_with("raise RuntimeError('boom')\n")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_other_files_still_run(self):
        r = self.run_with("raise RuntimeError('boom')\n")
        self.assertIn("FAILED in test_b_broken (2 tests", r.stderr)   # both good ones ran


    def test_a_second_run_waits_for_the_first(self):
        """Two at once slowed each other until tests that watch the clock failed."""
        d = Path(tempfile.mkdtemp(prefix="xm-test-run-"))
        self.addCleanup(shutil.rmtree, d)
        shutil.copy2(REPO / "tests/run", d)
        (d / "test_a.py").write_text(
            "import time, unittest\nclass A(unittest.TestCase):\n    def test_it(self):\n"
            f"        with open({str(d / 'log')!r}, 'a') as f:\n"
            "            print('start', file=f, flush=True)\n            time.sleep(0.5)\n"
            "            print('end', file=f)\n")
        env = {**os.environ, "XDG_CACHE_HOME": str(d / "cache")}
        runs = [subprocess.Popen([str(d / "run")], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                for _ in range(2)]
        errs = [r.communicate(timeout=60)[1] for r in runs]
        self.assertEqual([r.returncode for r in runs], [0, 0], errs)
        self.assertEqual((d / "log").read_text().split(), ["start", "end"] * 2)
        self.assertEqual(sum("waiting" in e for e in errs), 1, errs)


class SandboxEnds(unittest.TestCase):
    def test_nothing_outlives_it(self):
        """xmonad's "sleep 2; copyq" ran on after the test: with the stubs
        gone it started the real CopyQ."""
        sb = Sandbox()
        try:
            sb.run("sh", "-c", "setsid sh -c 'sleep 30; copyq' >/dev/null 2>&1 &")
            wait_for(lambda: len(sb.left_running()) >= 2, what="the late command")
            pids = sb.left_running()
        finally:
            sb.cleanup()
        self.assertEqual(sb.left_running(), [])
        self.assertTrue(pids)
        self.assertFalse(sb.root.exists())


class CleanSignals(unittest.TestCase):
    def test_programs_start_with_the_signals_they_use_unblocked(self):
        """tests/run from a terminal in the Claude app: SIGUSR1 blocked there,
        so Super+Space's second press and the net panel's closing click got lost."""
        code = ("import signal, subprocess\n"
                "signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGUSR1, signal.SIGUSR2})\n"
                "import xmtest\n"
                "subprocess.run(['grep', 'SigBlk', '/proc/self/status'])\n")
        out = subprocess.run([sys.executable, "-c", code], cwd=REPO / "tests", capture_output=True,
                             text=True, check=True).stdout
        used = sum(1 << (s - 1) for s in (signal.SIGUSR1, signal.SIGUSR2))
        self.assertEqual(int(out.split()[1], 16) & used, 0, out)


class LiveRunner(unittest.TestCase):
    """tests/run --live, in a throwaway copy with made-up checks and a pop-up
    that only logs: it warns first, says when the settings are back, and says
    so again once they are (CLAUDE.md)."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="xm-test-live-"))
        self.addCleanup(shutil.rmtree, self.d)
        (self.d / "tests").mkdir()
        (self.d / "xmonad/bin").mkdir(parents=True)
        (self.d / "path").mkdir()
        shutil.copy2(REPO / "tests/run", self.d / "tests")
        self.log = self.d / "log"
        self.log.touch()
        self.script("xmonad/bin/xm-notify", f'echo "$*" >>"{self.log}"')
        # the clock, 14:32:10 here until a test moves it; the wait before each look at it, cut short
        self.clock = self.d / "clock"
        self.now = int(time.mktime((2026, 12, 24, 14, 32, 10, 0, 0, -1)))
        self.clock.write_text(str(self.now))
        self.script("path/date", f'cat "{self.clock}"')
        self.script("path/sleep", "exec /usr/bin/sleep 0.05")

    def script(self, name, body):
        (self.d / name).write_text(f"#!/bin/bash\n{body}\n")
        (self.d / name).chmod(0o755)

    def start(self, check):
        (self.d / "tests/live_x.py").write_text(
            "import time, unittest\nfrom pathlib import Path\n"
            f"def log(s):\n    with open({str(self.log)!r}, 'a') as f:\n        f.write(s + '\\n')\n"
            "class A(unittest.TestCase):\n"
            "    def test_it(self):\n        self.addCleanup(log, 'put back')\n        log('check')\n"
            f"        {check}\n")
        ours, theirs = pty.openpty()   # it asks in a terminal: Enter, below
        self.addCleanup(os.close, ours)
        env = {**os.environ, "XDG_CACHE_HOME": str(self.d / "cache"), "DISPLAY": ":none",
               "PATH": f"{self.d}/path:{os.environ['PATH']}"}
        p = subprocess.Popen([str(self.d / "tests/run"), "--live"], env=env, stdin=theirs, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, start_new_session=True,
                             # tests/run starts us in the background, where bash has Ctrl+C ignored
                             preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        os.close(theirs)
        self.addCleanup(p.stdout.close)
        self.addCleanup(lambda: p.poll() is None and os.killpg(p.pid, signal.SIGKILL))
        os.write(ours, b"\n")
        return p

    def lines(self):
        return self.log.read_text().splitlines()

    def test_warns_with_the_time_then_says_the_settings_are_back(self):
        p = self.start("pass")
        out = p.communicate(timeout=30)[0]
        self.assertEqual(p.returncode, 0, out)
        warned, check, restored, done = self.lines()
        self.assertTrue(warned.startswith("-u critical live-tests "), warned)   # stays up, do-not-disturb too
        self.assertIn("Settings back at 14:35.", warned)   # 2.5 min, up to a whole minute
        self.assertEqual((check, restored), ("check", "put back"))
        self.assertIn("live-tests Live checks done Your settings are back", done)

    def test_a_failed_check_still_ends_the_warning(self):
        p = self.start("self.fail('no')")
        p.communicate(timeout=30)
        self.assertEqual(p.returncode, 1)
        self.assertIn("some failed", self.lines()[-1])

    def test_running_late_shows_a_new_time(self):
        p = self.start(f"Path({str(self.clock)!r}).write_text('{self.now + 175}'); time.sleep(1)")   # 14:35:05
        p.communicate(timeout=30)
        warnings = [line for line in self.lines() if "Settings back at" in line]
        self.assertEqual(len(warnings), 2, warnings)
        self.assertIn("Settings back at 14:37.", warnings[1])

    def test_ctrl_c_puts_the_settings_back_first(self):
        p = self.start("time.sleep(1)")
        wait_for(lambda: "check" in self.lines(), 15, what="the check to start")
        os.killpg(p.pid, signal.SIGINT)   # as the terminal sends it: to all of them
        p.communicate(timeout=30)
        self.assertEqual(self.lines()[-2], "put back")
        self.assertIn("Your settings are back", self.lines()[-1])

    def test_killed_part_way_says_to_check(self):
        """Nothing was put back: it must not say so."""
        p = self.start("import os; os.kill(os.getpid(), 9)")
        p.communicate(timeout=30)
        self.assertNotIn("put back", self.lines())
        self.assertIn("Live checks cut short", self.lines()[-1])

    def test_no_warning_no_checks(self):
        self.script("xmonad/bin/xm-notify", "exit 1")
        p = self.start("pass")
        out = p.communicate(timeout=30)[0]
        self.assertEqual(p.returncode, 1, out)
        self.assertEqual(self.lines(), [])


class PrePush(unittest.TestCase):
    """hooks/pre-push, in a throwaway repo whose tests/run only logs."""

    def test_each_commit_is_tested_once(self):
        """A branch and two annotated tags on one commit ran the tests three
        times (a tag's sha is its own, not its commit's)."""
        d = Path(tempfile.mkdtemp(prefix="xm-test-push-"))
        self.addCleanup(shutil.rmtree, d)
        git = lambda *a: subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout
        log = d.parent / (d.name + ".log")
        self.addCleanup(log.unlink, missing_ok=True)
        (d / "tests").mkdir()
        run = d / "tests/run"
        run.write_text(f'#!/bin/sh\ngit -C "$(dirname "$0")" rev-parse HEAD >>"{log}"\n')
        run.chmod(0o755)
        git("init", "-q")
        git("add", ".")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one")
        for tag in ("v1", "review/x"):
            git("-c", "user.name=t", "-c", "user.email=t@t", "tag", "-a", tag, "-m", tag)
        head = git("rev-parse", "HEAD").strip()
        zero = "0" * 40
        stdin = "".join(f"refs/{r} {git('rev-parse', r).strip()} refs/{r} {zero}\n"
                        for r in ("heads/" + git("branch", "--show-current").strip(), "tags/v1", "tags/review/x"))
        env = {**os.environ, "XDG_CACHE_HOME": str(d / "cache")}
        r = subprocess.run([str(REPO / "hooks/pre-push"), "origin", "url"], cwd=d, input=stdin,
                           env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(log.read_text().split(), [head])


class Bar(ScriptCase):
    """Fullscreen video hides the bar and tray windows without stopping
    them; they come back after (xmonad runs these, see test_xmonad)."""
    real = ("xm-bar",)

    def setUp(self):
        super().setUp()
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        self.bar, self.tray = Window(self.x, cls="xmobar"), Window(self.x, cls="panel")
        for w in (self.bar, self.tray):
            self.addCleanup(w.close)

    def test_hidden_in_fullscreen_and_back_after(self):
        self.sb.run("xm-bar", "fullscreen")
        wait_for(lambda: not self.bar.mapped() and not self.tray.mapped(), what="bar and tray hidden")
        self.sb.run("xm-bar", "windowed")
        wait_for(lambda: self.bar.mapped() and self.tray.mapped(), what="bar and tray back")
        self.assertIn("xm-tray raise", self.sb.calls())
        time.sleep(2.3)   # the delayed second hide (after a restart) must not fire now
        self.assertTrue(self.bar.mapped())

    def test_a_late_run_applies_the_latest_state(self):
        """xmonad writes the state in order, but the xm-bar runs it starts
        may finish out of order: a hide that ran last left the bar hidden."""
        state = self.sb.run_dir / "xm-bar.state"
        state.write_text("fullscreen\n")
        self.sb.run("xm-bar", "sync")
        wait_for(lambda: not self.bar.mapped() and not self.tray.mapped(), what="hidden")
        state.write_text("windowed\n")   # the video went away...
        self.sb.run("xm-bar", "sync")
        self.sb.run("xm-bar", "sync")      # ...and the run started for the hide comes last
        wait_for(lambda: self.bar.mapped() and self.tray.mapped(), what="bar and tray back")
        time.sleep(2.3)
        self.assertTrue(self.bar.mapped())

    def test_alt_b_closes_both_when_running(self):
        self.sb.env["XM_TEST_RUNNING"] = "xmobar"
        self.sb.run("xm-bar", "toggle")
        self.assertIn("pkill -x trayer", self.sb.calls())
        self.assertIn("pkill -x xmobar", self.sb.calls())


def visible(markup):
    """What the bar shows: <raw=N:text/> as its text, other tags dropped."""
    markup = re.sub(r"<raw=\d+:(.*?)/>", r"\1", markup)
    return re.sub(r"<[^>]*>", "", markup.rstrip("\n"))


# Stubs answering from environment variables, so one test can try every state
NMCLI = LOG_STUB + """case "$*" in
  "radio wifi") echo "${XM_RADIO:-enabled}" ;;
  *"dev wifi list"*) [ -n "$XM_WIFI" ] && printf '%s\\n' "$XM_WIFI" ;;
esac
exit 0
"""
BLUETOOTHCTL = LOG_STUB + """case "$*" in
  show) echo "Powered: ${XM_BT_POWER:-yes}" ;;
  "devices Connected") [ -n "$XM_BT_DEV" ] && echo "Device AA:BB:CC:DD:EE:FF Headset" ;;
  info*) [ -n "$XM_BT_BATT" ] && echo "Battery Percentage: 0x55 ($XM_BT_BATT)" ;;
esac
exit 0
"""
WPCTL = LOG_STUB + 'case "$*" in get-volume*) echo "Volume: ${XM_VOL:-0.45}${XM_MUTED:+ [MUTED]}" ;; esac\nexit 0\n'
DUNSTCTL = LOG_STUB + 'case "$1" in get-pause-level) echo "${XM_PAUSE:-0}" ;; count) echo 3 ;; esac\nexit 0\n'


class FixedWidth(ScriptCase):
    """Bar fields keep their width whatever they show: nothing to their left
    shifts (the IP, the Wi-Fi name and the headset battery used to)."""
    real = ("xm-ip", "xm-wifi", "xm-bt", "xm-volume", "xm-dnd")

    def widths(self, cmd, states):
        out = {}
        for name, env in states.items():
            for pattern in ("xm-volume.*", "xm-*.bar"):   # nothing cached
                for f in self.sb.run_dir.glob(pattern):
                    f.unlink()
            self.sb.env.update(env)
            r = self.sb.run(*cmd)
            self.assertEqual(r.returncode, 0, r.stderr)
            out[name] = visible(r.stdout)
            for k in env:
                self.sb.env.pop(k)
        self.assertEqual(len({len(v) for v in out.values()}), 1, out)
        return out

    def test_ip(self):
        self.sb.stub("ip", IP_ONLINE)
        short = self.sb.run("xm-ip", "bar").stdout
        self.sb.stub("ip", IP_ONLINE.replace("192.168.1.23", "192.168.100.123"))
        longest = self.sb.run("xm-ip", "bar").stdout
        self.sb.stub("ip", IP_OFFLINE)
        offline = self.sb.run("xm-ip", "bar").stdout
        self.assertEqual(len({len(visible(v)) for v in (short, longest, offline)}), 1,
                         [short, longest, offline])

    def test_wifi(self):
        self.sb.stub("nmcli", NMCLI)
        out = self.widths(("xm-wifi", "bar"), {
            "short": {"XM_WIFI": "yes:80:Home"},
            "long": {"XM_WIFI": "yes:40:A very long network name"},
            "not connected": {},
            "off": {"XM_RADIO": "disabled"},
        })
        self.assertIn("Home", out["short"])
        self.assertIn("A very long…", out["long"])

    def test_bluetooth(self):
        self.sb.stub("bluetoothctl", BLUETOOTHCTL)
        out = self.widths(("xm-bt", "bar"), {
            "headset with battery": {"XM_BT_DEV": "1", "XM_BT_BATT": "85"},
            "headset at 100%": {"XM_BT_DEV": "1", "XM_BT_BATT": "100"},
            "device without battery": {"XM_BT_DEV": "1"},
            "nothing connected": {},
            "off": {"XM_BT_POWER": "no"},
        })
        self.assertIn("85%", out["headset with battery"])

    def test_volume_and_microphone(self):
        self.sb.stub("wpctl", WPCTL)
        self.widths(("xm-volume", "bar"), {"45%": {}, "5%": {"XM_VOL": "0.05"},
                                           "100%": {"XM_VOL": "1.00"}, "muted": {"XM_MUTED": "1"}})
        on = self.sb.run("xm-volume", "micbar").stdout
        self.sb.env["XM_MUTED"] = "1"
        self.sb.run("xm-volume", "refresh")
        muted = self.sb.run("xm-volume", "micbar").stdout
        self.assertEqual(len(visible(on)), len(visible(muted)))
        self.assertIn("#555555", on)    # grey while on
        self.assertIn("#ff7b72", muted)  # red while muted

    def test_net_speeds_fit_their_slot(self):
        """8 characters at any speed: "100.0MB/s" (gigabit) was 9 and moved
        everything to its left."""
        human = re.search(r"^human\(\).*?^\}", (BIN / "xm-net").read_text(), re.M | re.S).group(0)
        speeds = [0, 999, 1023, 1024, 500_000, 1048575, 1048576, 99 * 1048576 + 999_999,
                  100 * 1048576, 999 * 1048576 + 999_999, 1023 * 1048576, 1024 * 1048576, 9 * 1024 ** 3]
        script = human + "\nfor b in " + " ".join(map(str, speeds)) + '; do human v "$b"; echo "$v"; done'
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(len(out), len(speeds))
        for v in out:
            self.assertLessEqual(len(v), 8, out)
        self.assertIn("100MB/s", out)
        self.assertIn("1.0GB/s", out)

    def test_do_not_disturb_bell(self):
        self.sb.stub("dunstctl", DUNSTCTL)
        out = self.widths(("xm-dnd", "bar"), {"off": {}, "on": {"XM_PAUSE": "50"}})
        self.assertNotEqual(out["off"], out["on"])


POWERPROFILESCTL = LOG_STUB + """case "$1" in
  list) printf '  performance:\\n* balanced:\\n  power-saver:\\n' ;;
  get) echo "${XM_PROFILE:-balanced}" ;;
esac
exit 0
"""


class Popups(ScriptCase):
    """Every change shows a pop-up (CLAUDE.md): one test per key or click
    that changes something. Removing any of these pop-ups passed before."""
    real = ("xm-nightlight", "xm-volume", "xm-power", "xm-wifi", "xm-bt", "xm-dnd")

    def setUp(self):
        super().setUp()
        self.sb.stub("wpctl", WPCTL)
        self.sb.stub("nmcli", NMCLI)
        self.sb.stub("bluetoothctl", BLUETOOTHCTL)
        self.sb.stub("powerprofilesctl", POWERPROFILESCTL)
        self.sb.stub("dunstctl", DUNSTCTL)

    def popup(self, *cmd, **env):
        self.sb.env.update(env)
        self.sb.clear_calls()
        r = self.sb.run(*cmd)
        self.assertEqual(r.returncode, 0, r.stderr)
        notes = [c for c in self.sb.calls() if c.startswith("xm-notify")]
        self.assertEqual(len(notes), 1, f"{cmd}: {notes}")
        for k in env:
            self.sb.env.pop(k)
        return notes[0]

    def test_night_light(self):
        self.assertIn("Night light on", self.popup("xm-nightlight", "on"))
        self.assertIn("Night light off", self.popup("xm-nightlight", "off"))
        self.assertIn("Night light on", self.popup("xm-nightlight", "toggle"))

    def test_volume_keys(self):
        self.assertIn("Volume 45%", self.popup("xm-volume", "up"))
        self.assertIn("Volume 45%", self.popup("xm-volume", "down"))
        self.assertIn("Muted", self.popup("xm-volume", "mute", XM_MUTED="1"))
        self.assertIn("Microphone muted", self.popup("xm-volume", "mic", XM_MUTED="1"))
        self.assertIn("Microphone on", self.popup("xm-volume", "micnotify"))

    def test_power_profile(self):
        self.assertIn("Performance", self.popup("xm-power", "cycle"))
        self.assertIn("Power saver", self.popup("xm-power", "notify", XM_PROFILE="power-saver"))

    def test_wifi_and_bluetooth_switches(self):
        self.assertIn("Wi-Fi off", self.popup("xm-wifi", "toggle"))
        self.assertIn("Wi-Fi on", self.popup("xm-wifi", "toggle", XM_RADIO="disabled"))
        self.assertIn("Bluetooth off", self.popup("xm-bt", "toggle"))
        self.assertIn("Bluetooth on", self.popup("xm-bt", "toggle", XM_BT_POWER="no"))
        self.assertIn("Bluetooth off", self.popup("xm-bt", "notify", "off"))
        self.assertIn("Bluetooth on", self.popup("xm-bt", "notify", "on"))


# -p (what would it show now): a warm, dimmed night, on stderr as the real one
GAMMASTEP = LOG_STUB + """for a; do [ "$a" = -p ] && printf 'Notice: Color temperature: 2700K\\nNotice: Brightness: 0.80\\n' >&2; done
exit 0
"""


class NightLight(ScriptCase):
    """xm-nightlight's profiles: what the panel keeps is what gammastep gets
    (the real one reads each file, only printing: -p)."""
    real = ("xm-nightlight",)

    def setUp(self):
        super().setUp()
        self.state = self.sb.home / ".local/state/xm-nightlight"
        self.state.parent.mkdir(parents=True)
        self.ini = Path(f"{self.state}.ini")
        base = self.sb.home / ".config/gammastep"
        base.mkdir(parents=True)
        shutil.copy(REPO / "config/gammastep/config.ini", base)

    def nl(self, *args, code=0):
        self.sb.clear_calls()
        r = self.sb.run("xm-nightlight", *args)
        self.assertEqual(r.returncode, code, r.stderr)
        time.sleep(0.1)   # gammastep starts in the background
        return self.sb.calls()

    def started(self, calls):
        return [c for c in calls if c.startswith("gammastep") and " -O " not in c and not c.endswith((" -p", " -x"))]

    def settings(self):
        """The [general] keys gammastep reads."""
        c = configparser.ConfigParser()
        c.read(self.ini)
        self.assertEqual(c["manual"]["lat"], "51.5", "the place is gone")
        return dict(c["general"])

    def test_nothing_kept_yet_runs_the_config_as_it_is(self):
        self.assertEqual(self.started(self.nl("on")), ["gammastep -P"])

    def test_a_kept_profile_is_what_runs_now_and_after_a_login(self):
        self.state.write_text("off\n")
        calls = self.nl("keep", "profile=warm", "temp=3400", "brightness=80")
        self.assertEqual(self.started(calls), [f"gammastep -c {self.ini} -P -r"], "faded in from daylight")
        self.assertEqual(self.state.read_text(), "on\n")
        (note,) = [c for c in calls if c.startswith("xm-notify")]
        self.assertIn("Night light: Warm 3400 K, 80% bright, sunset to sunrise", note)
        s = self.settings()
        self.assertEqual((s["temp-day"], s["temp-night"], s["brightness-day"], s["brightness-night"]),
                         ("6500", "3400", "1", "0.80"))
        self.assertNotIn("dusk-time", s)
        self.ini.unlink()
        self.assertEqual(self.started(self.nl("restore")), [f"gammastep -c {self.ini} -P"])
        self.assertEqual(self.settings()["temp-night"], "3400")

    def test_all_day_is_warm_by_day_too(self):
        self.nl("keep", "temp=2000", "brightness=90", "hours=always")
        s = self.settings()
        self.assertEqual((s["temp-day"], s["temp-night"], s["brightness-day"]), ("2000", "2000", "0.90"))

    def test_set_times_across_midnight_and_within_a_day(self):
        self.nl("keep", "temp=3000", "hours=set", "times=21:00-07:00")
        s = self.settings()
        self.assertEqual((s["temp-day"], s["temp-night"], s["dawn-time"], s["dusk-time"]),
                         ("6500", "3000", "07:00-07:15", "21:00-21:15"))
        # gammastep refuses dusk before dawn: its day is the warm part then
        self.nl("keep", "temp=3000", "brightness=70", "hours=set", "times=00:30-08:00")
        s = self.settings()
        self.assertEqual((s["temp-day"], s["temp-night"], s["dawn-time"], s["dusk-time"]),
                         ("3000", "6500", "00:30-00:45", "08:00-08:15"))
        self.assertEqual((s["brightness-day"], s["brightness-night"]), ("0.70", "1"))

    @unittest.skipUnless(os.path.exists("/usr/bin/gammastep"), "no gammastep")
    def test_the_real_gammastep_takes_every_time(self):
        for times in ("21:00-07:00", "00:30-08:00", "23:45-00:00", "00:00-23:45", "21:00-21:15", "21:15-21:00"):
            with self.subTest(times=times):
                self.nl("keep", "temp=3000", "hours=set", f"times={times}")
                r = self.sb.run("/usr/bin/gammastep", "-c", self.ini, "-p")
                self.assertRegex(r.stdout + r.stderr, r"olou?r temperature: \d+K")
                self.assertNotIn("rror", r.stdout + r.stderr)

    def test_a_preview_shows_at_once_and_revert_goes_back(self):
        calls = self.nl("preview", "2000", "85")
        self.assertEqual(calls, ["pkill -KILL -x gammastep", "gammastep -m randr -P -O 2000 -b 0.85:0.85"])
        self.assertEqual(self.started(self.nl("revert")), ["gammastep -P -r"])
        self.assertFalse(Path(f"{self.state}.profile").exists(), "a preview was kept")
        self.state.write_text("off\n")
        calls = self.nl("revert")
        self.assertEqual(self.started(calls), [])
        self.assertIn("gammastep -m randr -x", calls)

    def test_anything_else_is_refused_and_a_damaged_file_ignored(self):
        for bad in (["temp=900"], ["temp=2700;id"], ["brightness=5"], ["hours=never"], ["times=25:00-07:00"],
                    ["times=07:00-07:00"], ["profile=x"], ["colour=red"]):
            with self.subTest(bad=bad):
                self.assertEqual(self.nl("keep", *bad, code=2), [])
        self.nl("preview", "hot", "100", code=2)
        self.assertFalse(Path(f"{self.state}.profile").exists())
        Path(f"{self.state}.profile").write_text("temp=$(touch /tmp/x)\nhours=\nbrightness=80\nrubbish\n")
        self.nl("on")
        self.assertEqual((self.settings()["temp-night"], self.settings()["brightness-night"]), ("2700", "0.80"))

    def colours(self):
        return [int(m[1]) for c in self.sb.calls() if (m := re.search(r" -O (\d+)", c))]

    def test_off_fades_to_daylight(self):
        self.sb.stub("gammastep", GAMMASTEP)
        calls = self.nl("off")
        seen = self.colours()
        self.assertGreater(len(seen), 20, "no fade")
        self.assertEqual(seen, sorted(seen))
        self.assertLess(seen[0], 2900, "it jumped at the start")
        self.assertGreater(seen[-1], 6300, "it jumped at the end")
        self.assertEqual(calls[-1], "gammastep -m randr -x")

    def test_turned_on_again_the_fade_gives_up(self):
        self.sb.stub("gammastep", GAMMASTEP)
        off = self.sb.popen("xm-nightlight", "off")
        self.addCleanup(off.wait, 5)
        wait_for(lambda: len(self.colours()) > 3, 3, what="the fade")
        self.sb.run("xm-nightlight", "on")
        off.wait(1)
        self.assertLess(len(self.colours()), 30, "it went on over the night light")
        self.assertNotIn("gammastep -m randr -x", self.sb.calls())


class NightLightPanel(ScriptCase):
    """The panel (Alt+Ctrl+Z), the real one, with xm-nightlight a stub."""
    real = ("xm-nightlight-panel",)
    CLS = "^xm-nightlight-panel$"

    def setUp(self):
        super().setUp()
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        self.profile = self.sb.home / ".local/state/xm-nightlight.profile"
        self.profile.parent.mkdir(parents=True)

    def windows(self):
        return self.x._run("xdotool", "search", "--onlyvisible", "--classname", self.CLS).stdout.split()

    def open(self):
        self.sb.clear_calls()
        proc = self.sb.popen("xm-nightlight-panel", start_new_session=True)
        self.addCleanup(lambda: (proc.poll() is None and proc.kill(), proc.wait()))
        self.w = wait_for(self.windows, 10, what="the panel")[0]
        time.sleep(0.3)
        self.x._run("xdotool", "windowfocus", "--sync", self.w)
        return proc

    def keys(self, *names):
        for n in names:
            self.x._run("xdotool", "key", n)
            time.sleep(0.08)   # past PREVIEW_MS

    def test_it_starts_as_config_ini_and_a_look_changes_nothing(self):
        proc = self.open()
        self.keys("Tab", "Tab", "Escape")
        proc.wait(3)
        self.assertEqual(self.sb.calls(), [])
        proc = self.open()
        self.keys("Return")
        proc.wait(3)
        (keep,) = self.sb.calls()
        temp = re.search(r"^temp-night=(\d+)", (REPO / "config/gammastep/config.ini").read_text(), re.M)[1]
        self.assertEqual(keep, f"xm-nightlight keep profile=gnome temp={temp} brightness=100 hours=sun "
                               f"times=21:00-07:00 custom={temp},100")

    def test_a_profile_previews_and_escape_puts_it_back(self):
        proc = self.open()
        self.keys("4", "Up", "Escape")
        proc.wait(3)
        self.assertEqual(self.sb.calls(), ["xm-nightlight preview 2000 100", "xm-nightlight preview 2700 100",
                                           "xm-nightlight revert"])

    def test_every_other_way_it_closes_puts_it_back_too(self):
        ways = {"Alt+Ctrl+Z": lambda p: self.x._run("xprop", "-id", self.w, "-f", "_XM_TOGGLE", "32c",
                                                    "-set", "_XM_TOGGLE", "1"),
                "a second start": lambda p: self.sb.run("xm-nightlight-panel"),
                "logout": lambda p: p.terminate()}
        for name, close in ways.items():
            with self.subTest(way=name):
                proc = self.open()
                self.keys("1")
                close(proc)
                proc.wait(3)
                self.assertEqual(self.sb.calls(), ["xm-nightlight preview 4000 100", "xm-nightlight revert"])

    def test_own_warmth_brightness_and_times_by_keyboard(self):
        self.profile.write_text("profile=warm\ntemp=3400\nbrightness=100\nhours=sun\n"
                                "times=21:00-07:00\ncustom=3000,90\n")
        proc = self.open()
        self.keys("Tab", "Right", "Tab", "Left", "Tab", "Right", "Right", "Tab", "Left", "Tab", "Right", "Return")
        proc.wait(3)
        self.assertEqual(self.sb.calls(), [
            "xm-nightlight preview 3300 100", "xm-nightlight preview 3300 95",
            "xm-nightlight keep profile=custom temp=3300 brightness=95 hours=set times=20:45-07:15 custom=3300,95"])

    def test_custom_is_remembered_beside_a_ready_made_one(self):
        self.profile.write_text("profile=warm\ntemp=3400\ncustom=3000,90\n")
        proc = self.open()
        self.keys("5", "1", "Return")
        proc.wait(3)
        self.assertEqual(self.sb.calls()[0], "xm-nightlight preview 3000 90")
        self.assertIn("profile=soft temp=4000 brightness=100", self.sb.calls()[-1])
        self.assertIn("custom=3000,90", self.sb.calls()[-1])

    def test_a_damaged_file_opens_with_the_defaults(self):
        for text in ("temp=hot\n", "profile=x\n", "times=7\n", "custom=\n", "hours=never\n"):
            with self.subTest(text=text):
                self.profile.write_text(text)
                proc = self.open()
                self.keys("Return")
                proc.wait(3)
                self.assertIn("profile=gnome temp=2700", self.sb.calls()[-1])

    def test_the_mouse_picks_drags_and_keeps(self):
        proc = self.open()
        g = self.x.info(int(self.w))

        def at(x, y, *then):
            self.x._run("xdotool", "mousemove", str(g["x"] + x), str(g["y"] + y), *then)
            time.sleep(0.1)
        at(120, 72, "click", "1")                      # Soft's row
        self.assertEqual(self.sb.calls(), ["xm-nightlight preview 4000 100"])
        slider = self.warmth_y()
        at(250, slider, "mousedown", "1")
        for x in range(260, 380, 10):
            at(x, slider)
        self.x._run("xdotool", "mouseup", "1")
        time.sleep(0.1)
        temps = [int(c.split()[2]) for c in self.sb.calls()[1:]]
        self.assertGreater(len(temps), 3, "the drag showed nothing on its way")
        self.assertEqual(temps[1:], sorted(temps[1:], reverse=True), "to the right isn't warmer")
        self.assertEqual([t % 100 for t in temps], [0] * len(temps))
        at(70, g["height"] - 40, "click", "1")         # Enter, keep it
        proc.wait(3)
        self.assertIn("xm-nightlight keep profile=custom", self.sb.calls()[-1])

    def warmth_y(self):
        """The warmth slider's height in the window: its white knob."""
        g = self.x.info(int(self.w))
        img = ImageGrab.grab(bbox=(g["x"], g["y"], g["x"] + g["width"], g["y"] + g["height"]),
                             xdisplay=self.x.display).convert("RGB")
        px = img.load()
        for y in range(200, img.height):
            for x in range(140, img.width - 100):
                if all(px[x + i, y] == (255, 255, 255) for i in range(10)):
                    return y + 2
        self.fail("no slider knob")


PACTL_SINKS = LOG_STUB + r"""case "$*" in
  get-default-sink) echo alsa.speakers ;;
  "list sinks") [ -n "$XM_NO_SINKS" ] || printf 'Sink #%s\n\tState: IDLE\n\tName: %s\n\tDescription: %s\n' \
      1 alsa.speakers 'Laptop speakers' 2 bluez.1 'My Headset' 3 bluez.2 'My Headset' ;;
  "set-default-sink bluez.2") exit "${XM_FAIL:-0}" ;;
esac
"""


class SoundOutput(ScriptCase):
    """xm-volume output (right click on the bar's volume)."""
    real = ("xm-volume",)

    def pick(self, choice, **env):
        self.sb.env.update(env)
        self.sb.stub("wpctl", WPCTL)
        self.sb.stub("pactl", PACTL_SINKS)
        self.sb.stub("xm-dmenu", LOG_STUB + f'cat >"$XM_TEST_LOG.menu"\ngrep -m1 -F "{choice}" "$XM_TEST_LOG.menu"\n')
        self.sb.clear_calls()
        r = self.sb.run("xm-volume", "output")
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.sb.calls()

    def test_lists_them_and_switches(self):
        calls = self.pick("(2)")
        self.assertEqual(Path(f"{self.sb.log}.menu").read_text().splitlines(),
                         ["● Laptop speakers", "○ My Headset", "○ My Headset (2)"])
        self.assertIn("pactl set-default-sink bluez.2", calls)
        self.assertTrue(calls[-1].startswith("xm-notify output") and "Sound output My Headset" in calls[-1], calls)

    def test_escape_changes_nothing(self):
        calls = self.pick("no such")
        self.assertFalse([c for c in calls if "set-default-sink" in c or c.startswith("xm-notify")], calls)

    def test_failures_say_so(self):
        self.assertIn("Could not switch", self.pick("(2)", XM_FAIL="1")[-1])
        self.assertIn("No sound output", self.pick("", XM_NO_SINKS="1")[-1])

    def test_a_right_click_on_the_volume_opens_it(self):
        self.assertIn("<action=`xm-volume output` button=3>", (REPO / "xmonad/xmobar/xmobarrc").read_text())


class KeepAwake(ScriptCase):
    """Alt+Shift+A (test_xmonad.IdleDim: it really stops the dimming)."""
    real = ("xm-dim",)

    def test_on_and_off_with_pop_ups(self):
        flag = self.sb.run_dir / "xm-awake"
        for word, there in (("on", True), ("off", False)):
            self.sb.clear_calls()
            self.sb.run("xm-dim", "awake", check=True)
            self.assertEqual(flag.exists(), there)
            (note,) = [c for c in self.sb.calls() if c.startswith("xm-notify")]
            self.assertIn(f"Keep awake {word}", note)


NODES = {"renderD128": "nvidia", "renderD129": "amdgpu"}


class XSessionRc(ScriptCase):
    """~/.xsessionrc, sourced by sh as Xsession does at login."""

    def login(self, session="xmonad", providers="", nodes=NODES):
        for node, driver in nodes.items():
            (self.sb.root / "drivers" / driver).mkdir(parents=True, exist_ok=True)
            device = self.sb.root / "sys/class/drm" / node / "device"
            device.mkdir(parents=True, exist_ok=True)
            if not (device / "driver").is_symlink():
                (device / "driver").symlink_to(self.sb.root / "drivers" / driver)
        self.sb.stub("xrandr", LOG_STUB + f'[ "$1" = --listproviders ] && echo "{providers}"\nexit 0\n')
        self.sb.stub("dbus-update-activation-environment")
        self.sb.env.update(DESKTOP_SESSION=session, XDG_CURRENT_DESKTOP="GNOME")
        self.sb.clear_calls()
        r = self.sb.run("sh", "-ec", '. "$0"; env', REPO / "config/x11/xsessionrc")
        self.assertEqual(r.returncode, 0, r.stderr)
        return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)

    def test_nvidia_mode_shows_its_picture_on_the_panel(self):
        self.login(providers="Provider 0: id: 0x1b8 name:NVIDIA-0")
        calls = self.sb.calls()
        self.assertLess(calls.index("xrandr --setprovideroutputsource modesetting NVIDIA-0"),
                        calls.index("xrandr --auto"))

    def test_on_demand_leaves_the_outputs_alone(self):
        self.login(providers="Provider 0: id: 0x54 name:AMD Radeon Graphics @ pci:0000:04:00.0")
        self.assertEqual([c for c in self.sb.calls() if c.startswith("xrandr")], ["xrandr --listproviders"])

    def test_video_goes_to_the_amd_card_whatever_its_number(self):
        env = self.login()
        self.assertEqual(env["MOZ_DRM_DEVICE"], "/dev/dri/renderD129")
        self.assertEqual(env["LIBVA_DRIVER_NAME"], "radeonsi")
        self.assertTrue(env["__EGL_VENDOR_LIBRARY_FILENAMES"].endswith("50_mesa.json"))

    def test_without_an_amd_card_nothing_is_forced(self):
        env = self.login(nodes={"renderD128": "nvidia"})
        self.assertNotIn("MOZ_DRM_DEVICE", env)
        self.assertNotIn("LIBVA_DRIVER_NAME", env)

    def test_only_the_xmonad_session_is_renamed(self):
        self.assertEqual(self.login()["XDG_CURRENT_DESKTOP"], "xmonad")
        self.assertEqual(self.login(session="ubuntu-xorg")["XDG_CURRENT_DESKTOP"], "GNOME")


class MonitorPlugged(ScriptCase):
    """xm-xwatch hears of a monitor change from X and runs xm-display plugged."""
    real = ("xm-xwatch",)

    def test_x_reports_a_change(self):
        x = Xvfb(self.sb)
        self.addCleanup(x.stop)
        runs = lambda: self.sb.calls().count("xm-display plugged")
        proc = self.sb.popen("xm-xwatch")
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        wait_for(lambda: runs() == 1, what="the look at the start")
        time.sleep(0.5)
        self.assertEqual(runs(), 1)
        x._run("xrandr", "--output", "screen", "--off")
        wait_for(lambda: runs() >= 2, what="the change")
        self.assertIsNone(proc.poll())


class PowerProfile(ScriptCase):
    """Plugging the charger in or out (xm-events) picks the profile."""
    real = ("xm-power",)

    def test_charger_on_is_balanced_off_is_power_saver(self):
        for state, profile, title in (("on", "balanced", "Charging"), ("off", "power-saver", "On battery")):
            with self.subTest(charger=state):
                self.sb.clear_calls()
                self.assertEqual(self.sb.run("xm-power", "charger", state).returncode, 0)
                calls = self.sb.calls()
                self.assertIn(f"powerprofilesctl set {profile}", calls)
                self.assertTrue(any(c.startswith("xm-notify power") and title in c
                                    and profile.replace("-", " ") in c for c in calls), calls)

    def test_xm_events_calls_it_on_both_plug_changes(self):
        events = (BIN / "xm-events").read_text()
        self.assertIn("xm-power charger on", events)
        self.assertIn("xm-power charger off", events)


class BarProperties(ScriptCase):
    """Volume, microphone, do not disturb and the power profile aren't asked
    for on a timer: their scripts put the bar's segment on the root window
    (xmobar's XPropertyLog shows it) after every change, ours and, through
    xm-events, those made elsewhere."""
    real = ("xm-volume", "xm-dnd", "xm-power")

    def setUp(self):
        super().setUp()
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        for name, stub in (("wpctl", WPCTL), ("dunstctl", DUNSTCTL), ("powerprofilesctl", POWERPROFILESCTL)):
            self.sb.stub(name, stub)

    def shown(self, prop):
        """The segment as xmobar reads it (xprop shows it quoted, \\u-escaped)."""
        r = subprocess.run(["xprop", "-root", "-notype", prop], env={**self.sb.env, "LC_ALL": "C.UTF-8"},
                           capture_output=True, text=True)
        m = re.search(r'= "(.*)"$', r.stdout.strip())
        return m.group(1) if m else None

    def same_as_bar(self, script, arg, prop):
        self.assertEqual(self.shown(prop), self.sb.run(script, arg).stdout.rstrip("\n"), prop)

    def test_volume_and_mic_refresh(self):
        self.sb.run("xm-volume", "refresh")   # what xm-events runs on every change
        self.same_as_bar("xm-volume", "bar", "_XM_VOL")
        self.same_as_bar("xm-volume", "micbar", "_XM_MIC")
        self.assertIn(" 45%", self.shown("_XM_VOL"))
        self.sb.env.update(XM_VOL="0.80", XM_MUTED="1")
        self.sb.run("xm-volume", "refresh")
        self.assertIn(" 80%", self.shown("_XM_VOL"))
        self.assertIn("#ff7b72", self.shown("_XM_MIC"))   # red: muted

    def test_keys_put_it_on_the_bar(self):
        for arg, prop, want in (("up", "_XM_VOL", " 45%"), ("mute", "_XM_VOL", "#555555"),
                                ("mic", "_XM_MIC", "#ff7b72")):
            with self.subTest(key=arg):
                self.sb.env["XM_MUTED"] = "1" if arg != "up" else ""
                self.sb.run("xm-volume", arg)
                self.assertIn(want, self.shown(prop) or "")

    def test_do_not_disturb(self):
        # a dunst that keeps its pause level
        self.sb.stub("dunstctl", LOG_STUB + """f="$XM_TEST_LOG.pause"; [ -f "$f" ] || echo 0 >"$f"
case "$1" in get-pause-level) cat "$f" ;; set-pause-level) echo "$2" >"$f" ;; count) echo 0 ;; esac
exit 0
""")
        self.sb.run("xm-dnd", "refresh")
        self.assertIn("#555555", self.shown("_XM_DND"))   # grey bell: off
        Path(f"{self.sb.log}.pause").write_text("100\n")   # the lock screen
        self.sb.run("xm-dnd", "refresh")   # xm-events: dunst's pause level changed
        self.assertIn("#ff7b72", self.shown("_XM_DND"))
        Path(f"{self.sb.log}.pause").write_text("0\n")
        self.sb.run("xm-dnd", "toggle")    # off -> on: shown at once, not at dunst's signal
        self.assertIn("#ff7b72", self.shown("_XM_DND"))
        self.sb.run("xm-dnd", "toggle")
        self.assertIn("#555555", self.shown("_XM_DND"))

    def test_power_profile(self):
        self.sb.run("xm-power", "refresh")
        self.same_as_bar("xm-power", "bar", "_XM_POWER")
        self.sb.run("xm-power", "cycle")   # balanced -> performance
        self.assertIn("#ff9e64", self.shown("_XM_POWER"))
        self.sb.run("xm-power", "charger", "off")
        self.assertIn("#7ee787", self.shown("_XM_POWER"))   # power saver
        self.sb.env["XM_PROFILE"] = "balanced"
        self.sb.run("xm-power", "notify")   # xm-events: changed in Settings
        self.same_as_bar("xm-power", "bar", "_XM_POWER")

    def test_no_x_no_error(self):
        """Run with no X (the tests' other sandboxes, a text console): the
        segment goes nowhere, the change still happens."""
        self.sb.env.pop("DISPLAY")
        r = self.sb.run("xm-volume", "refresh")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        r = self.sb.run("xm-dnd", "toggle")
        self.assertEqual((r.returncode, r.stderr), (0, ""))


class WifiAndBluetoothCache(ScriptCase):
    """nmcli and bluetoothctl are ~25-30 ms of CPU a call and the bar asks
    every 5 s: it reads a cache that xm-events refreshes on every change."""
    real = ("xm-wifi", "xm-bt")

    def setUp(self):
        super().setUp()
        self.sb.stub("nmcli", NMCLI)
        self.sb.stub("bluetoothctl", BLUETOOTHCTL)

    def asked(self, prog):
        return [c for c in self.sb.calls() if c.startswith(prog)]

    def test_bar_uses_the_cache_until_a_refresh(self):
        for script, prog, env, before, after in (
                ("xm-wifi", "nmcli", {"XM_WIFI": "yes:80:Home"}, "Home", "Work"),
                ("xm-bt", "bluetoothctl", {"XM_BT_DEV": "1", "XM_BT_BATT": "85"}, "85%", "40%")):
            with self.subTest(script=script):
                self.sb.env.update(env)
                self.assertIn(before, self.sb.run(script, "bar").stdout)
                self.sb.env.update({"XM_WIFI": "yes:80:Work", "XM_BT_BATT": "40"})
                self.sb.clear_calls()
                self.assertIn(before, self.sb.run(script, "bar").stdout)
                self.assertEqual(self.asked(prog), [])
                self.sb.run(script, "refresh")            # what xm-events runs on a change
                self.assertIn(after, self.sb.run(script, "bar").stdout)

    def test_an_old_cache_is_worked_out_again(self):
        """Signal strength and headset battery send no event: 30 s at most."""
        self.sb.env["XM_WIFI"] = "yes:80:Home"
        (self.sb.run_dir / "xm-wifi.bar").write_text("1000\nold\n")
        self.assertIn("Home", self.sb.run("xm-wifi", "bar").stdout)

    def test_xm_events_refreshes_both(self):
        events = (BIN / "xm-events").read_text()
        self.assertIn("xm-wifi refresh", events)
        self.assertIn("xm-bt refresh", events)


class DoNotDisturb(ScriptCase):
    real = ("xm-dnd",)

    def setUp(self):
        super().setUp()
        self.sb.stub("dunstctl", DUNSTCTL)

    def test_on_pauses_below_the_lock_level_and_says_so(self):
        self.sb.run("xm-dnd", "toggle")
        calls = self.sb.calls()
        self.assertIn("dunstctl set-pause-level 50", calls)
        self.assertTrue(any(c.startswith("xm-notify dnd") and "on" in c for c in calls), calls)

    def test_off_resumes_and_counts_what_waited(self):
        self.sb.env["XM_PAUSE"] = "50"
        self.sb.run("xm-dnd", "toggle")
        calls = self.sb.calls()
        self.assertIn("dunstctl set-pause-level 0", calls)
        self.assertTrue(any(c.startswith("xm-notify dnd") and "3 pop-ups waited" in c for c in calls), calls)

    def test_dunst_lets_its_own_and_critical_popups_through(self):
        rc = (REPO / "config/dunst/dunstrc").read_text()
        for section in ("dnd", "critical_through_dnd"):
            body = re.search(rf"^\[{section}\]\n(.*?)(?=^\[|\Z)", rc, re.S | re.M).group(1)
            level = int(re.search(r"override_pause_level = (\d+)", body).group(1))
            self.assertTrue(50 <= level < 100, f"[{section}]: shown during do-not-disturb, not when locked")


class PopupNotes(ScriptCase):
    """dunst runs xm-popjump for every pop-up (DUNST_* set): it notes the
    pop-up's program for Alt+A, nothing else."""
    real = ("xm-popjump",)

    def popup(self, id_, app, entry=""):
        env = {"DUNST_ID": str(id_), "DUNST_APP_NAME": app, "DUNST_DESKTOP_ENTRY": entry}
        # dunst also passes appname, summary, body, icon, urgency as arguments
        r = subprocess.run([str(BIN / "xm-popjump"), app, "summary", "body", "", "LOW"],
                           env={**self.sb.env, **env}, capture_output=True, text=True, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)

    def notes(self):
        p = self.sb.run_dir / "xm-popups"
        return [l.split("\t") for l in p.read_text().splitlines()] if p.exists() else []

    def test_notes_the_program_not_our_own(self):
        self.popup(3, "Telegram Desktop", "org.telegram.desktop")
        self.popup(4, "xmonad")
        self.popup(5, "Claude")
        self.assertEqual(self.notes(), [["3", "Telegram Desktop", "org.telegram.desktop"], ["5", "Claude", ""]])
        self.assertEqual(self.sb.calls(), [], "noting runs nothing, shows nothing")

    def test_keeps_the_last_twenty_one_line_each(self):
        for i in range(25):
            self.popup(i, f"App\t{i}\nx")
        notes = self.notes()
        self.assertEqual(len(notes), 20)
        self.assertEqual(notes[-1], ["24", "App 24 x", ""])

    def test_dunst_runs_it_for_every_pop_up_and_a_click_does_the_action(self):
        rc = (REPO / "config/dunst/dunstrc").read_text()
        body = re.search(r"^\[xm_popjump\]\n(.*?)(?=^\[|\Z)", rc, re.S | re.M).group(1)
        self.assertIn('appname = "*"', body)
        self.assertIn("script = ~/.local/bin/xm-popjump", body)
        self.assertRegex(rc, r"(?m)^\s*mouse_left_click = do_action, close_current$")


PLAYERCTL =LOG_STUB + """case "$*" in
  play-pause|next|previous) [ -z "$XM_NO_PLAYER" ] ;;
  status) echo "${XM_STATUS:-Playing}" ;;
  "metadata artist") echo "Simon & Garfunkel" ;;
  "metadata title") echo "<Mrs Robinson>" ;;
  *playerName*) echo firefox ;;
esac
"""


# brightnessctl that keeps a level (percent, raw = 2 x percent) and is slow to set


class DimToggle(ScriptCase):
    """Alt+Z: fades down and back up, on a fake backlight; a second press
    during the fade (double press, held key) is ignored instead of losing the
    old brightness."""
    real = ("xm-dim",)

    def setUp(self):
        super().setUp()
        light = self.sb.root / "sys/class/backlight/amdgpu_bl1"
        light.mkdir(parents=True)
        self.level = light / "brightness"
        self.level.write_text("80000\n")
        self.sb.env["XM_SYS"] = str(self.sb.root / "sys")
        self.sb.stub("brightnessctl", BRIGHTNESS_SYSFS.replace("FILE", str(self.level)))

    def fade(self, act, seconds=1.0):
        """[(when, level)] from act() on, each level once."""
        seen, start = [], time.monotonic()
        act()
        while time.monotonic() - start < seconds:
            v = self.level.read_text().strip()   # empty: just being written
            if v and (not seen or seen[-1][1] != int(v)):
                seen.append((time.monotonic() - start, int(v)))
            time.sleep(0.001)
        return seen

    def assertSmooth(self, seen, start, end):
        levels = [v for _, v in seen]
        self.assertEqual((levels[0], levels[-1]), (start, end))
        self.assertEqual(levels, sorted(levels, reverse=start > end), "not one way")
        self.assertGreaterEqual(len(levels), 9, f"jumps: {levels}")   # 18 steps when idle
        self.assertLess(seen[-1][0] - seen[1][0], 0.6, "slow")
        self.assertNotIn("set", " ".join(c for c in self.sb.calls() if c.startswith("brightnessctl")),
                         "a program started per step")

    def test_fades_smoothly_both_ways(self):
        toggle = lambda: self.addCleanup(self.sb.popen("xm-dim", "toggle").wait, 10)
        self.assertSmooth(self.fade(toggle), 80000, 10000)
        self.assertSmooth(self.fade(toggle), 10000, 80000)

    def test_idle_fades_back_up_when_you_return(self):
        """Also from part-way down: up from where it is, no jump."""
        for wait in (1.0, 0.2):
            with self.subTest(after=wait):
                procs = []
                self.fade(lambda: procs.append(self.sb.popen("xm-dim", "idle")), wait)
                at = int(self.level.read_text())
                seen = self.fade(lambda: procs[0].send_signal(signal.SIGTERM))
                self.assertEqual(seen[-1][1], 80000)
                self.assertLess(max(b / a for (_, a), (_, b) in zip(seen, seen[1:])), 2, f"jumped from {at}: {seen}")
                procs[0].wait(10)

    def test_a_backlight_we_may_not_write_still_dims(self):
        self.level.chmod(0o444)
        self.sb.run("xm-dim", "toggle", check=True)
        self.assertIn("brightnessctl -q -c backlight set 10000", self.sb.calls())

    def test_dims_then_restores_with_popups(self):
        self.sb.run("xm-dim", "toggle", check=True)
        self.assertEqual(self.level.read_text().strip(), "10000")
        self.sb.run("xm-dim", "toggle", check=True)
        self.assertEqual(self.level.read_text().strip(), "80000")
        notes = [c for c in self.sb.calls() if c.startswith("xm-notify dim")]
        self.assertEqual(len(notes), 2, notes)

    def test_second_press_during_the_fade_is_ignored(self):
        first = self.sb.popen("xm-dim", "toggle")
        time.sleep(0.15)   # mid-fade (0.3 s)
        second = self.sb.run("xm-dim", "toggle")
        self.assertEqual(second.returncode, 0)
        first.wait(10)
        self.assertEqual(self.level.read_text().strip(), "10000")
        self.sb.run("xm-dim", "toggle", check=True)
        self.assertEqual(self.level.read_text().strip(), "80000", "the old brightness was lost")


class Media(ScriptCase):
    """Media keys show what they did (the rule: every change pops up)."""
    real = ("xm-media",)

    def setUp(self):
        super().setUp()
        self.sb.stub("playerctl", PLAYERCTL)

    def popup(self, *args):
        self.assertEqual(self.sb.run("xm-media", *args).returncode, 0)
        return [c for c in self.sb.calls() if c.startswith("xm-notify media")]

    def test_playing_shows_the_track_as_the_title_unescaped(self):
        # dunst escapes the title line itself: escaped here too, "&" showed as "&amp;"
        (line,) = self.popup("play-pause")
        self.assertIn("Simon & Garfunkel – <Mrs Robinson>", line)
        self.assertNotIn("&amp;", line)
        self.assertIn("Firefox", line)

    def test_paused_shows_the_track_in_the_body_escaped(self):
        # the body is markup to dunst: escaped there
        self.sb.env["XM_STATUS"] = "Paused"
        (line,) = self.popup("next")
        self.assertIn("Paused", line)
        self.assertIn("Simon &amp; Garfunkel – &lt;Mrs Robinson&gt;", line)

    def test_locked_it_does_not_say_what_plays(self):
        """Anyone can read the lock screen (xm-lock-keys sets XM_LOCKED)."""
        self.sb.env["XM_LOCKED"] = "1"
        for status in ("Playing", "Paused"):
            self.sb.clear_calls()
            self.sb.env["XM_STATUS"] = status
            (line,) = self.popup("next")
            self.assertIn(status, line)
            self.assertNotIn("Robinson", line)

    def test_no_player(self):
        self.sb.env["XM_NO_PLAYER"] = "1"
        (line,) = self.popup("previous")
        self.assertIn("No media player", line)


class ToggleWhileLoading(ScriptCase):
    """The help window and net panel: a second start while the first is
    still loading GTK (a key repeat on a slow start) passes its press on by
    a signal. Before the handlers were set, that signal killed the first."""
    real = ("xm-keys-hold", "xm-netwatch", "xm-nightlight-panel", "xm-theme-panel", "xm-theme")

    def test_the_loading_window_survives(self):
        x = Xvfb(self.sb)
        self.addCleanup(x.stop)
        sheet = self.sb.root / "keys.txt"
        sheet.write_text(">> Help\nAlt+/                   These shortcuts\n")
        for cmd, cls in ((["xm-keys-hold", "--key", sheet], "xm-keys"), (["xm-netwatch", "--key"], "xm-netwatch"),
                         (["xm-nightlight-panel", "--key"], "xm-nightlight-panel"),
                         (["xm-theme-panel", "--key"], "xm-theme-panel")):
            with self.subTest(cls=cls):
                first = self.sb.popen(*cmd, start_new_session=True)
                self.addCleanup(lambda p=first: (p.poll() is None and p.kill(), p.wait()))
                time.sleep(0.05)   # still importing GTK
                self.sb.run(*cmd, timeout=10)
                time.sleep(0.3)
                self.assertIsNone(first.poll(), f"{cls} killed by the second start")
                wait_for(lambda: x._run("xdotool", "search", "--onlyvisible", "--classname",
                                        f"^{cls}$").stdout.split(), 10, what=f"{cls} shown")
                first.kill()
                first.wait(5)
                time.sleep(0.3)


class CapsLockPopup(ScriptCase):
    """xm-xwatch: a pop-up each time Caps Lock turns on or off, none for
    how it already was when it started."""
    real = ("xm-xwatch",)

    def setUp(self):
        super().setUp()
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)

    def popups(self):
        return [c for c in self.sb.calls() if c.startswith("xm-notify capslock")]

    def test_on_and_off(self):
        self.sb.run("xdotool", "key", "Caps_Lock")   # on before it starts
        watch = self.sb.popen("xm-xwatch")
        self.addCleanup(watch.wait, 5)
        self.addCleanup(watch.terminate)
        time.sleep(0.6)
        self.assertEqual(self.popups(), [], "a pop-up for the state it found")
        self.sb.run("xdotool", "key", "Caps_Lock")
        wait_for(lambda: len(self.popups()) == 1, 2, what="the off pop-up")
        self.sb.run("xdotool", "key", "Caps_Lock")
        wait_for(lambda: len(self.popups()) == 2, 2, what="the on pop-up")
        self.assertEqual(self.popups(), ["xm-notify capslock \U000F0632  Caps Lock off",
                                         "xm-notify capslock \U000F0632  Caps Lock on"])
        self.sb.run("xdotool", "key", "a")   # other keys: nothing
        time.sleep(0.5)
        self.assertEqual(len(self.popups()), 2)


class ClipboardRestore(ScriptCase):
    """xm-xwatch: when the program you copied from quits, CopyQ puts the
    last item back at once (it used to look 4 times a second)."""
    real = ("xm-xwatch",)

    def setUp(self):
        super().setUp()
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)

    def owner(self):
        """A program holding the clipboard; closing its stdin quits it."""
        proc = self.sb.popen("python3", REPO / "tests" / "xclient.py", "--clipboard",
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(proc.wait, 5)
        self.addCleanup(lambda: proc.stdin.closed or proc.stdin.close())
        self.addCleanup(proc.stdout.close)
        proc.stdout.readline()   # its window id: it owns the clipboard now
        return proc

    def restores(self):
        return [c for c in self.sb.calls() if c == "copyq select 0"]

    def test_put_back_when_its_program_quits(self):
        first = self.owner()
        watch = self.sb.popen("xm-xwatch")
        self.addCleanup(watch.wait, 5)
        self.addCleanup(watch.terminate)
        time.sleep(0.5)
        second = self.owner()   # copied again elsewhere: the first one isn't left
        first.stdin.close()
        time.sleep(0.5)
        self.assertEqual(self.restores(), [], "restored while another program held it")
        quit_at = time.monotonic()
        second.stdin.close()
        wait_for(self.restores, 1, what="copyq putting the clipboard back")
        self.assertLess(time.monotonic() - quit_at, 0.5)

    def test_gives_up_until_the_clipboard_changes(self):
        """CopyQ can't help (nothing saved): a few tries, then it sleeps."""
        mod = self.sb.root / "xm-xwatch-fast"
        mod.write_text((BIN / "xm-xwatch").read_text()
                       .replace("RESTORE_PAUSE = 3.0", "RESTORE_PAUSE = 0.05")
                       .replace("RESTORE_TRIES = 10", "RESTORE_TRIES = 3"))
        watch = self.sb.popen("python3", mod)
        self.addCleanup(watch.wait, 5)
        self.addCleanup(watch.terminate)
        wait_for(lambda: len(self.restores()) == 3, 2, what="three tries")
        time.sleep(0.4)
        self.assertEqual(len(self.restores()), 3, "kept trying")
        self.owner().stdin.close()   # copied and gone again: worth trying again
        wait_for(lambda: len(self.restores()) > 3, 2, what="a try after the next loss")


def load_gestures():
    loader = importlib.machinery.SourceFileLoader("xm_gestures", str(BIN / "xm-gestures"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class SwipeDecision(unittest.TestCase):
    """xm-gestures: which finished swipes switch workspace, and which way.
    Xvfb has no touchpad: real swipes only on the laptop."""

    @classmethod
    def setUpClass(cls):
        cls.g = load_gestures()

    def test_fingers_left_next_right_previous(self):
        self.assertEqual(self.g.decide(3, -150, 10, False), "ctrl+alt+Right")
        self.assertEqual(self.g.decide(3, 150, -10, False), "ctrl+alt+Left")

    def test_the_keys_are_xmonads(self):
        src = (REPO / "xmonad" / "xmonad.hs").read_text()
        self.assertIn('("M-C-<Right>",   addName "Previous / next workspace"     (moveTo Next real))', src)
        self.assertIn('("M-C-<Left>",    addName "Previous / next workspace"     (moveTo Prev real))', src)
        self.assertIn('spawnOnce "xm-gestures"', src)

    def test_ignored(self):
        for fingers, dx, dy, cancelled, why in (
                (3, -60, 0, False, "too short"),
                (3, -150, -120, False, "too far up or down"),
                (3, 0, -300, False, "straight up"),
                (4, -300, 0, False, "four fingers"),
                (3, -300, 0, True, "cancelled")):
            with self.subTest(why):
                self.assertIsNone(self.g.decide(fingers, dx, dy, cancelled))

    def test_event_struct_has_libxis_layout(self):
        """XIGestureSwipeEvent as libXi 1.8's XInput2.h has it (x86-64):
        the finger count before the windows, the deltas after the positions."""
        e = self.g.XIGestureSwipeEvent
        self.assertEqual((e.detail.offset, e.delta_x.offset, e.delta_y.offset, e.flags.offset),
                         (56, 120, 128, 152))
        self.assertEqual(self.g.XGenericEventCookie.data.offset, 48)


class Gestures(ScriptCase):
    """xm-gestures in Xvfb: it holds the swipe grab, one copy at a time, a
    pop-up when another program holds it, and it ends with the X session."""
    real = ("xm-gestures",)

    def setUp(self):
        super().setUp()
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)

    def start(self, **env):
        proc = subprocess.Popen(["xm-gestures"], env={**self.sb.env, **env}, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: proc.poll() is None and (proc.kill(), proc.wait(5)))
        return proc

    def popups(self):
        return [c for c in self.sb.calls() if c.startswith("xm-notify")]

    def test_holds_the_swipes(self):
        first = self.start()
        time.sleep(0.8)
        self.assertIsNone(first.poll(), "xm-gestures stopped")
        self.assertEqual(self.popups(), [])
        other = Path(self.sb.root) / "other-run"   # its own lock: a second program
        other.mkdir()
        second = self.start(XDG_RUNTIME_DIR=str(other))
        self.assertEqual(second.wait(10), 1)
        self.assertEqual(self.popups(), ["xm-notify -u normal touchpad \U000F073F  Touchpad swipes off "
                                         "Another program holds the touchpad's swipes"])
        self.assertIsNone(first.poll(), "the first copy stopped")

    def test_one_copy(self):
        first = self.start()
        time.sleep(0.8)
        second = self.start()
        self.assertEqual(second.wait(10), 0)
        self.assertEqual(self.popups(), [], "the second copy took the grab for another program")
        self.assertIsNone(first.poll())

    def test_ends_with_the_x_session(self):
        proc = self.start()
        time.sleep(0.8)
        self.x.stop()
        proc.wait(5)


class FakeKeyboard:
    """Stands in for xm-kbd's libX11 calls: three layouts, Super held for a
    number of checks, and a second Super+Space press sent while it is held."""
    SUPER = 133

    def __init__(self, group=0, held=0, press_at=()):
        self.group, self.held, self.press_at, self.checks = group, held, set(press_at), 0
        self.locks = []

    def XOpenDisplay(self, _):
        return 1

    def XkbQueryExtension(self, *_):
        return 1

    def XkbGetState(self, _dpy, _dev, ref):
        ref._obj.group = self.group

    def XkbLockGroup(self, _dpy, _dev, group):
        self.group = group
        self.locks.append(group)

    def XSync(self, *_):
        pass

    def XKeysymToKeycode(self, _dpy, _sym):
        return self.SUPER

    def XQueryKeymap(self, _dpy, buf):
        self.checks += 1
        if self.checks in self.press_at:
            os.kill(os.getpid(), signal.SIGUSR1)   # what a second xm-kbd sends
        down = self.checks <= self.held
        buf[self.SUPER // 8] = bytes([1 << (self.SUPER % 8)]) if down else b"\0"


class KeyboardLayoutStack(unittest.TestCase):
    """xm-kbd (Super+Space): last used layout first. Xvfb holds only one
    layout, so the X calls are a fake keyboard here; the real switch is for
    your own keyboard to confirm."""

    def setUp(self):
        loader = importlib.machinery.SourceFileLoader("xm_kbd", str(BIN / "xm-kbd"))
        self.kbd = importlib.util.module_from_spec(importlib.util.spec_from_loader("xm_kbd", loader))
        with unittest.mock.patch.object(sys, "dont_write_bytecode", True):   # no __pycache__ in xmonad/bin
            loader.exec_module(self.kbd)
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        self.kbd.STACK, self.kbd.LOCK, self.kbd.PID = (str(d / n) for n in ("stack", "lock", "pid"))
        self.kbd.layout_count = lambda: 3
        self.kbd.POLL = 0
        self.addCleanup(signal.signal, signal.SIGUSR1, signal.SIG_DFL)

    def press(self, kb):
        self.kbd.x11 = kb
        with unittest.mock.patch.object(sys, "argv", ["xm-kbd", "next"]):
            self.kbd.main()
        return [int(g) for g in Path(self.kbd.STACK).read_text().split()]

    def test_a_tap_goes_back_to_the_last_used(self):
        kb = FakeKeyboard(group=0)                       # gb, nothing used yet
        self.assertEqual(self.press(kb), [1, 0, 2])      # -> by
        self.assertEqual(kb.group, 1)
        self.assertEqual(self.press(kb), [0, 1, 2])      # -> gb again, not ru
        self.assertEqual(kb.group, 0)

    def test_pressing_space_again_while_super_is_held_goes_further_back(self):
        kb = FakeKeyboard(group=0, held=4, press_at=[2])
        self.assertEqual(self.press(kb), [2, 0, 1])      # gb -> by -> ru, ru kept
        self.assertEqual(kb.locks, [1, 2])
        self.assertFalse(Path(self.kbd.PID).exists())

    def test_a_layout_changed_elsewhere_counts_as_last_used(self):
        Path(self.kbd.STACK).write_text("0 1 2\n")
        kb = FakeKeyboard(group=2)                       # the lock screen or a click set ru
        self.assertEqual(self.press(kb), [0, 2, 1])      # back to gb, ru next
        self.assertEqual(kb.group, 0)

    def test_a_second_press_only_tells_the_first_one(self):
        got = []
        signal.signal(signal.SIGUSR1, lambda *_: got.append(1))
        Path(self.kbd.PID).write_text(str(os.getpid()))
        lock = open(self.kbd.LOCK, "w")
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX)                 # the first press, still held
        self.kbd.x11 = FakeKeyboard()
        with unittest.mock.patch.object(sys, "argv", ["xm-kbd", "next"]):
            self.kbd.main()
        self.assertEqual(got, [1])
        self.assertFalse(Path(self.kbd.STACK).exists())


class NumLock(ScriptCase):
    """xm-kbd numlock on a real X server (Xvfb): on, and still on when run again."""
    real = ("xm-kbd",)

    def num_lock(self):
        x = subprocess.run(["/usr/bin/xset", "q"], env=self.sb.env, capture_output=True, text=True).stdout
        return re.search(r"Num Lock:\s+(\w+)", x).group(1)

    def test_turns_num_lock_on_and_never_off(self):
        x = Xvfb(self.sb)
        self.addCleanup(x.stop)
        self.assertEqual(self.num_lock(), "off")
        for _ in range(2):
            r = self.sb.run("xm-kbd", "numlock")
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            self.assertEqual(self.num_lock(), "on")

    def test_first_goes_to_the_first_layout_with_caps_lock_off(self):
        """How the lock screen starts. Applying the layouts again (setxkbmap),
        as it did, keeps the one in use: locked in ru, no password worked."""
        self.sb.unstub("setxkbmap")
        x = Xvfb(self.sb)
        self.addCleanup(x.stop)
        self.sb.run("setxkbmap", "-layout", "gb,by,ru", check=True)
        self.sb.run("xm-kbd", "numlock", check=True)
        xkb = XkbState(x.display)
        xkb.set(group=2, caps=True)
        self.sb.run("setxkbmap", "-layout", "gb,by,ru", check=True)
        self.assertEqual(xkb.get(), (2, True, True), "setxkbmap changed it after all")
        self.sb.run("xm-kbd", "first", check=True)
        self.assertEqual(xkb.get(), (0, False, True), "(layout, Caps Lock, Num Lock)")

    def test_xmonad_runs_it_once_a_login(self):
        self.assertIn('spawnOnce "xm-kbd numlock"', (REPO / "xmonad/xmonad.hs").read_text())


class SmallScreen(ScriptCase):
    """The bar's file for a screen too narrow for the whole of it, and the help
    window on one too small for it."""
    real = ("xm-bar", "xm-wifi", "xm-bt", "xm-keys-hold")

    def fields(self, *monitors):
        lines = "".join(f" {i}: +{m} {m.strip('*')}\\n" for i, m in enumerate(monitors))
        self.sb.stub("xrandr", LOG_STUB + f"printf 'Monitors: {len(monitors)}\\n{lines}'\n")
        rc = self.sb.home / ".config/xmobar/xmobarrc"
        rc.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / "xmonad/xmobar/xmobarrc", rc)
        r = self.sb.run("xm-bar", "config")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        path = Path(r.stdout.strip())
        text = path.read_text()
        self.assertEqual(rc.read_text(), (REPO / "xmonad/xmobar/xmobarrc").read_text())
        return path == rc, text, set(re.findall(r"%(\w+)%", text[text.index("template"):]))

    def test_narrower_shows_less_and_keeps_the_clock(self):
        whole, _, every = self.fields("*eDP-1 1920/344x1080/194+0+0")
        self.assertTrue(whole)
        for width, gone in ((1600, {"ip"}), (1440, {"ip", "gpu", "temp", "net"}), (1500, {"ip", "gpu", "temp"}),
                            (1280, {"ip", "gpu", "temp", "net"})):
            with self.subTest(width=width):
                whole, text, shown = self.fields(f"*eDP-1 {width}/300x800/190+0+0")
                self.assertFalse(whole)
                self.assertEqual(every - shown, gone)
                for f in gone:   # nor asked for behind the scenes
                    self.assertNotRegex(text, rf'Run Com "xm-{f}"')
                self.assertIn('"xm-wifi"   ["icon"]', text)

    def test_the_main_monitor_counts(self):
        self.assertTrue(self.fields("HDMI-1 1280/300x800/190+1920+0", "*eDP-1 1920/344x1080/194+0+0")[0])
        self.assertFalse(self.fields("HDMI-1 1920/300x1080/190+1280+0", "*eDP-1 1280/344x800/194+0+0")[0])

    def test_no_answer_from_x_is_the_whole_bar(self):
        self.assertTrue(self.fields()[0])

    def test_icons_alone(self):
        self.sb.stub("nmcli", LOG_STUB + "echo 'yes:80:My home'\n")
        (self.sb.root / "sys/class/bluetooth").rmdir()
        for prog in ("xm-wifi", "xm-bt"):
            out = self.sb.run(prog, "icon").stdout
            self.assertRegex(out, r"^<fn=1><fc=#\w+>.</fc></fn>\n$", prog)

    def test_the_help_window_fits(self):
        sheet = self.sb.root / "sheet.txt"
        sheet.write_text(cheat_sheet())
        for size in ((1280, 800), (1366, 768), (1920, 1080)):
            with self.subTest(size=size):
                x = Xvfb(self.sb, size)
                p = self.sb.popen("xm-keys-hold", sheet)
                try:
                    wid = wait_for(lambda: x._run("xdotool", "search", "--onlyvisible", "--class", "xm-keys").stdout.split(),
                                   10, what="the help window")[0]
                    i = x.info(int(wid))
                    self.assertLessEqual(i["width"], size[0])
                    self.assertLessEqual(i["height"], size[1])
                    self.assertGreater(i["width"], size[0] * 0.7, "smaller than it need be")
                finally:
                    p.terminate()
                    p.wait(5)
                    x.stop()


class InstallBase(ScriptCase):
    """install.sh on a copy of the repo, into a throwaway home."""

    def setUp(self):
        super().setUp()
        self.repo = self.sb.root / "repo"
        shutil.copytree(REPO, self.repo, ignore=shutil.ignore_patterns(".git", "tests", "docs", "__pycache__", "settings"))
        self.sb.stub("git", LOG_STUB + "exit 1\n")   # not a repo: leaves git's hooks setting alone
        # everything outside the home it reads or writes: a fake /
        self.fake = self.sb.root / "fake"
        (self.fake / "etc").mkdir(parents=True)
        (self.fake / "etc/os-release").write_text('ID=ubuntu\nVERSION_ID="26.04"\n')
        self.sb.env["XM_ROOT"] = str(self.fake)
        self.settings()

    def settings(self, **changed):
        """config/settings: what the repo's own files say, but for what is given."""
        lines = {"LAYOUTS": "gb,by,ru", "LAYOUT_VARIANTS": "", "XKB_OPTIONS": "grp_led:scroll,lv3:ralt_alt",
                 "LOCATION": "51.5:0.0", "THEME": "purple", "EXTRAS": "()",
                 "PROGRAMS": '("t | Telegram | telegram-desktop" "c | Claude | xm-claude" '
                             '"w | LibreWolf | librewolf" "f | Files | nautilus")', **changed}
        (self.repo / "config/settings").write_text("".join(f"{k}={v}\n" for k, v in lines.items()))

    def script(self, *args):
        return self.sb.run("bash", self.repo / "install.sh", *args, timeout=60)

    def install(self, *args):
        r = self.script(*(args or ("--no-apt",)))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def installed(self, path):
        return (self.sb.home / path).read_text()


class InstallScript(InstallBase):
    """install.sh --no-apt on a copy of the repo, into a throwaway home: every
    file lands where the session reads it (the folders moved once), and a
    script it installed before that the repo no longer has is removed."""

    WHERE = {   # repo file -> where it must land under $HOME
        "xmonad/xmonad.hs": ".config/xmonad/xmonad.hs",
        "xmonad/build": ".config/xmonad/build",
        "xmonad/xmobar/xmobarrc": ".config/xmobar/xmobarrc",
        "xmonad/xmobar/icons/amd.xpm": ".config/xmobar/icons/amd.xpm",
        "xmonad/bin/xm-kbd": ".local/bin/xm-kbd",
        "config/dunst/dunstrc": ".config/dunst/dunstrc",
        "config/picom/picom.conf": ".config/picom/picom.conf",
        "config/picom/frost.glsl": ".config/picom/frost.glsl",
        "config/gammastep/config.ini": ".config/gammastep/config.ini",
        "config/terminator/config": ".config/terminator/config",
        "config/gtk-3.0/settings.ini": ".config/gtk-3.0/settings.ini",
        "config/gtk-4.0/settings.ini": ".config/gtk-4.0/settings.ini",
        "config/autorandr/postswitch": ".config/autorandr/postswitch",
        "config/autostart/picom.desktop": ".config/autostart/picom.desktop",
        "config/xdg-desktop-portal/xmonad-portals.conf": ".config/xdg-desktop-portal/xmonad-portals.conf",
        "config/bash/history.bash": ".config/bash/history.bash",
        "config/x11/Xresources": ".Xresources",
        "config/x11/xsessionrc": ".xsessionrc",
        "config/x11/xinputrc": ".xinputrc",
        "config/x11/cursor-index.theme": ".icons/default/index.theme",
    }

    def test_every_file_lands_where_the_session_reads_it(self):
        self.install()
        for src, dest in self.WHERE.items():
            with self.subTest(file=src):
                self.assertEqual((self.sb.home / dest).read_bytes(), (self.repo / src).read_bytes())
        for script in (self.repo / "xmonad/bin").glob("xm-*"):
            self.assertTrue(os.access(self.sb.home / ".local/bin" / script.name, os.X_OK), script.name)
        self.assertFalse((self.sb.home / ".config/xmonad/bin").exists(), "the scripts went into xmonad's folder")
        self.assertFalse((self.sb.home / ".config/xmonad/xmobar").exists())
        self.assertIn("xmonad --recompile", self.sb.calls())

    def test_your_own_different_file_is_kept_beside_it(self):
        mine = self.sb.home / ".config/dunst"
        mine.mkdir(parents=True)
        (mine / "dunstrc").write_text("mine\n")
        (self.sb.home / ".Xresources").write_text("mine too\n")
        self.install()
        (kept,) = (self.sb.home / ".config").glob("dunst.bak-*")
        self.assertEqual((kept / "dunstrc").read_text(), "mine\n")
        (kept,) = self.sb.home.glob(".Xresources.bak-*")
        self.assertEqual(kept.read_text(), "mine too\n")
        self.install()   # its own copies are replaced without another backup
        self.assertEqual(len(list(self.sb.home.rglob("*.bak-*"))), 2)

    def test_wallpapers_come_once_and_never_over_yours(self):
        folder = self.sb.home / "Pictures/Wallpapers"
        folder.mkdir(parents=True)
        photos = sorted(p.name for p in (REPO / "config/wallpapers").glob("*.jpg"))
        (folder / photos[0]).write_text("my own copy\n")
        self.install()
        self.assertEqual(sorted(p.name for p in folder.iterdir()), photos)
        self.assertEqual((folder / photos[0]).read_text(), "my own copy\n")
        (folder / photos[1]).unlink()
        self.install()
        self.assertFalse((folder / photos[1]).exists(), "a deleted one came back")
        self.assertEqual(self.script("--uninstall", "--no-apt").returncode, 0)
        self.assertEqual([p.name for p in folder.iterdir()], photos[:1], "yours alone stays")

    def test_a_failed_build_stops_it(self):
        """It said "Done": the next login would have been a black screen."""
        self.sb.stub("xmonad", LOG_STUB + "exit 1\n")
        r = self.sb.run("bash", self.repo / "install.sh", "--no-apt", timeout=60)
        self.assertEqual(r.returncode, 1)
        self.assertIn("did not build", r.stderr)
        self.assertNotIn("Done.", r.stdout)

    def check(self):
        return self.sb.run("bash", self.repo / "install.sh", "--check", timeout=60)

    def test_check_names_what_differs_and_changes_nothing(self):
        self.install()
        gone, changed = self.sb.home / ".local/bin/xm-kbd", self.sb.home / ".config/dunst/dunstrc"
        gone.unlink()
        changed.write_text("edited in place\n")
        self.sb.env["XM_TEST_RUNNING"] = "xm-events dunst"
        self.sb.clear_calls()
        r = self.check()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn(f"missing: {gone}\n", r.stdout)
        self.assertIn(f"differs: {self.sb.home}/.config/dunst\n", r.stdout)
        self.assertNotIn("xm-volume", r.stdout)
        self.assertIn("not running: xm-loading", r.stdout)
        self.assertNotIn("not running: dunst", r.stdout)
        self.assertFalse(gone.exists())
        self.assertEqual(changed.read_text(), "edited in place\n")
        self.assertEqual({c.split()[0] for c in self.sb.calls()}, {"pgrep"}, "it ran something else")

    def test_check_knows_every_program_xmonad_keeps_running(self):
        started = set(re.findall(r'spawn(?:Once)? "(xm-(?:events|loading|overview|gestures|wifi-agent))\b',
                                 (REPO / "xmonad/xmonad.hs").read_text()))
        self.assertEqual(len(started), 5)
        self.install()
        for p in started:
            self.assertIn(f"not running: {p}\n", self.check().stdout)

    def test_an_unknown_option_installs_nothing(self):
        r = self.sb.run("bash", self.repo / "install.sh", "--chek")
        self.assertEqual(r.returncode, 2)
        self.assertFalse((self.sb.home / ".local/bin").exists())

    def test_a_script_gone_from_the_repo_is_removed(self):
        self.install()
        old = self.sb.home / ".local/bin/xm-keys"
        mine = self.sb.home / ".local/bin/xm-mine"
        for f in (old, mine):
            f.write_text("#!/bin/sh\n")
        manifest = self.sb.home / ".config/.xm-installed"
        manifest.write_text(manifest.read_text() + f"{old}\n")   # install.sh put it there once
        out = self.install()
        self.assertFalse(old.exists())
        self.assertNotIn(str(old), manifest.read_text().split())
        self.assertIn("removed", out)
        self.assertTrue(mine.exists(), "a script of your own, never installed by install.sh")


    def test_bash_history_is_hooked_into_bashrc_once(self):
        """One line at the end of your ~/.bashrc, nothing else in it touched."""
        rc = self.sb.home / ".bashrc"
        rc.write_text("alias l=ls\n")
        self.install()
        self.assertRegex(rc.read_text(), r'\Aalias l=ls\n\n\. "\$HOME/\.config/bash/history\.bash"[^\n]*\n\Z')
        self.assertNotIn(".bashrc doesn't load", self.check().stdout)
        once = rc.read_text()
        self.install()
        self.assertEqual(rc.read_text(), once)
        rc.write_text("alias l=ls\n")
        self.assertIn("~/.bashrc doesn't load", self.check().stdout)

    def test_old_bash_history_is_copied_once(self):
        old, new = self.sb.home / ".bash_history", self.sb.home / ".local/state/bash/history"
        old.write_text("ls\ngit log\n")
        self.install()
        self.assertEqual(new.read_text(), "#0\nls\n#0\ngit log\n")
        self.assertEqual(new.stat().st_mode & 0o777, 0o600, "readable by others")
        self.assertEqual(old.read_text(), "ls\ngit log\n", "the old file changed")
        new.write_text("#0\nmine\n")
        self.install()
        self.assertEqual(new.read_text(), "#0\nmine\n", "written over")


class InstallFont(InstallBase):
    def test_the_font_is_missed_only_when_it_is_missing(self):
        """Found early in a long list, it was called missing: grep -q left at
        the first match, and fc-list, cut off, failed the pipe."""
        warning = 'The font "JetBrainsMono Nerd Font" is missing'
        for there in (True, False):
            with self.subTest(there=there):
                first = "echo '/f/a.ttf: JetBrainsMono Nerd Font:style=Bold'\n" if there else ""
                self.sb.stub("fc-list", "#!/bin/bash\n" + first +
                             "for ((i = 0; i < 20000; i++)); do echo \"/f/$i.ttf: Other Font $i:style=Regular\"; done\n")
                (self.assertNotIn if there else self.assertIn)(warning, self.install())


class InstallSettings(InstallBase):
    """What is yours, from config/settings, in the installed files."""

    def test_the_first_run_makes_it_from_the_example(self):
        """Layouts from the system, the place from its time zone."""
        (self.repo / "config/settings").unlink()
        (self.fake / "etc/default").mkdir()
        (self.fake / "etc/default/keyboard").write_text('XKBLAYOUT="us,de"\nXKBVARIANT=",nodeadkeys"\n')
        (self.fake / "etc/localtime").symlink_to("/usr/share/zoneinfo/America/New_York")
        out = self.install()
        self.assertIn("config/settings made", out)
        self.assertEqual((self.repo / "config/settings").read_text(), (REPO / "config/settings.example").read_text())
        self.assertIn('Run Kbd [("us", "US"), ("de(nodeadkeys)", "DE"), ("de", "DE")]', self.installed(".config/xmobar/xmobarrc"))
        self.assertRegex(self.installed(".config/gammastep/config.ini"), r"(?m)^lat=40\.7\nlon=-74\.0$")
        hs = self.installed(".config/xmonad/xmonad.hs")
        self.assertRegex(hs, r'\[ \("M4-w", run "Browser" +"x-www-browser"\)')
        self.assertNotIn("telegram-desktop\")", hs)
        self.assertIn('"xm-wallpaper pick"', hs)

    def test_no_time_zone_is_greenwich(self):
        self.settings(LOCATION="")
        self.install()
        self.assertIn("lat=51.5\nlon=0.0\n", self.installed(".config/gammastep/config.ini"))

    def test_programs_of_your_own_build(self):
        """The real compiler reads what it wrote."""
        self.settings(PROGRAMS='("w | Web (fast) | x-www-browser --new-window" "1 | Notes | sh")')
        out = self.install()
        self.assertIn("Super+W (Web (fast)): x-www-browser isn't installed" if not shutil.which("x-www-browser")
                      else "Done.", out)
        hs = self.sb.home / ".config/xmonad/xmonad.hs"
        self.assertIn('("M4-1", run "Notes"', hs.read_text())
        if os.access("/usr/bin/ghc", os.X_OK):
            r = subprocess.run(["/usr/bin/ghc", "-fno-code", "-v0", str(hs)], capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_program_that_is_missing_is_named(self):
        self.settings(PROGRAMS='("w | Browser | no-such-browser")')
        self.assertIn("Super+W (Browser): no-such-browser isn't installed", self.install())

    def test_a_mistake_installs_nothing(self):
        for wrong in ({"LAYOUTS": "'us de'"}, {"LOCATION": "Warsaw"}, {"EXTRAS": "(amd64)"},
                      {"PROGRAMS": "()"}, {"PROGRAMS": '("s | Shop | sh")'}, {"PROGRAMS": '("w | Browser")'},
                      {"PROGRAMS": '("w | A | sh" "w | B | sh")'}, {"XKB_OPTIONS": "'a/b'"}):
            with self.subTest(wrong=wrong):
                self.settings(**wrong)
                r = self.script("--no-apt")
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn("config/settings: ", r.stderr)
                self.assertFalse((self.sb.home / ".local/bin").exists())

    def test_the_battery_goes_by_its_own_name(self):
        supply = self.sb.root / "sys/class/power_supply"
        (supply / "BAT1").mkdir(parents=True)
        self.install()
        self.assertIn('BatteryP ["BAT1"]', self.installed(".config/xmobar/xmobarrc"))
        (supply / "BAT1").rmdir()   # a desktop computer
        self.install()
        self.assertNotIn("%battery%", self.installed(".config/xmobar/xmobarrc"))

    def test_a_file_keeps_its_time_so_xmonad_is_not_rebuilt(self):
        self.install()
        hs = self.sb.home / ".config/xmonad/xmonad.hs"
        first = hs.stat().st_mtime_ns
        self.install()
        self.assertEqual(hs.stat().st_mtime_ns, first)


class SystemBase(InstallBase):
    """install.sh with sudo, on a fake / ($XM_ROOT): sudo is a stub that does
    only what touches files there, and logs the rest."""

    SUDO = LOG_STUB.rstrip("\n") + """
case $1 in
  install) shift; [ "$1 $2 $3 $4 $5" = "-D -o root -g root" ] && { shift 5; set -- -D "$@"; }; exec install "$@" ;;
  cmp|test|grep|mv|rm|ln) exec "$@" ;;
  update-initramfs) exit "${XM_TEST_INITRAMFS:-0}" ;;
esac
exit 0
"""
    EXTRA = {"amd": ["etc/dracut.conf.d/xm-amdgpu.conf"],
             "kbd-light": ["etc/udev/rules.d/89-xm-kbdlight.rules", "etc/dracut.conf.d/xm-kbdlight.conf"],
             "login-screen": ["etc/gdm3/xm-login-screen.dconf", "etc/gdm3/xm-login-logo.png",
                              "usr/share/gdm/dconf/95-xm-login-screen", "var/lib/xm-login"],
             "net-panel": ["usr/local/sbin/xm-netwatch-feed", "etc/sudoers.d/xm-netwatch"],
             "battery-off": ["etc/UPower/UPower.conf.d/70-xm-critical.conf"]}
    BASE = ["etc/X11/xorg.conf.d/00-keyboard.conf", "etc/X11/xorg.conf.d/30-touchpad.conf",
            "etc/udev/rules.d/91-kbd-backlight-video.rules", "etc/udev/rules.d/92-battery-limit-video.rules"]

    def setUp(self):
        super().setUp()
        self.sb.stub("sudo", self.SUDO)
        for d in ("etc/gdm3", "usr/share/gdm/dconf"):
            (self.fake / d).mkdir(parents=True)
        (self.sb.root / "sys/bus/pci/drivers/amdgpu").mkdir(parents=True)
        (self.sb.root / "sys/class/leds/asus::kbd_backlight").mkdir(parents=True)

    def there(self, paths):
        return [p for p in paths if os.path.lexists(self.fake / p)]


class InstallSystem(SystemBase):
    """What goes into /etc, and what only when asked for."""

    def test_a_plain_install_leaves_the_risky_parts_out(self):
        out = self.install("--force")
        self.assertEqual(self.there(self.BASE), self.BASE)
        for part, files in self.EXTRA.items():
            self.assertEqual(self.there(files), [], part)
            self.assertIn(f"left out (config/settings says what it does): --{part}", out)
        calls = "\n".join(self.sb.calls())
        self.assertIn("sudo apt-get install -y xmonad", calls)
        for never in ("update-initramfs", "generate-config", "visudo", "restart upower"):
            self.assertNotIn(never, calls)

    def test_each_option_adds_its_part_alone(self):
        for part, files in self.EXTRA.items():
            with self.subTest(part=part):
                self.install(f"--{part}")
                self.assertEqual(self.there(files), files)
                others = [f for p, fs in self.EXTRA.items() if p != part for f in fs]
                self.assertEqual(self.there(others), [])
                self.assertEqual(self.script("--uninstall").returncode, 0)
                self.assertEqual(self.there(files + self.BASE), [])

    def test_extras_in_settings_do_the_same_and_a_second_run_changes_nothing(self):
        self.settings(EXTRAS=f"({' '.join(self.EXTRA)})")
        self.install("--force")
        every = [f for fs in self.EXTRA.values() for f in fs]
        self.assertEqual(self.there(every), every)
        self.assertEqual((self.fake / "etc/sudoers.d/xm-netwatch").stat().st_mode & 0o777, 0o440)
        calls = self.sb.calls()
        self.assertIn("sudo update-initramfs -u -k all", calls)
        self.assertIn("sudo systemctl restart upower", calls)
        self.sb.clear_calls()
        self.install("--force")
        again = "\n".join(self.sb.calls())
        for never in ("sudo install", "sudo mv", "update-initramfs", "restart upower", "generate-config"):
            self.assertNotIn(never, again)

    def test_a_failed_initramfs_is_tried_again(self):
        self.sb.env["XM_TEST_INITRAMFS"] = "1"
        r = self.script("--amd")
        self.assertEqual(r.returncode, 1)
        self.assertIn("initramfs rebuild failed", r.stderr)
        self.assertEqual(self.there(self.EXTRA["amd"]), [])

    def test_amd_without_such_a_card_is_left_out(self):
        (self.sb.root / "sys/bus/pci/drivers/amdgpu").rmdir()
        self.assertIn("no card here uses the amdgpu driver", self.install("--amd"))
        self.assertEqual(self.there(self.EXTRA["amd"]), [])

    def test_the_keyboard_light_rebuilds_the_initramfs(self):
        """After its files are there, again after a failure, and once they're
        gone; a failure leaves the other part's file, already built in, alone."""
        def rebuilds():
            return self.sb.calls().count("sudo update-initramfs -u -k all")
        conf = self.EXTRA["kbd-light"][1:]
        self.install("--amd")
        self.sb.clear_calls()
        self.sb.env["XM_TEST_INITRAMFS"] = "1"
        self.assertEqual(self.script("--kbd-light").returncode, 1)
        self.assertEqual(self.there(conf + self.EXTRA["amd"]), self.EXTRA["amd"])
        self.sb.env["XM_TEST_INITRAMFS"] = "0"
        self.sb.clear_calls()
        self.install("--kbd-light")
        self.assertEqual(self.there(conf), conf)
        self.assertEqual(rebuilds(), 1)
        calls = self.sb.calls()
        self.assertGreater(calls.index("sudo update-initramfs -u -k all"),
                           max(i for i, c in enumerate(calls) if "kbdlight" in c and c.startswith("sudo install")))
        self.assertNotIn("sudo udevadm control --reload", calls)   # its rule does nothing here
        self.sb.clear_calls()
        self.assertEqual(self.script("--uninstall").returncode, 0)
        self.assertEqual(rebuilds(), 1)

    def test_the_keyboard_light_without_one_is_left_out(self):
        (self.sb.root / "sys/class/leds/asus::kbd_backlight").rmdir()
        self.assertIn("no ASUS keyboard light here", self.install("--kbd-light"))
        self.assertEqual(self.there(self.EXTRA["kbd-light"]), [])

    def test_a_system_file_of_yours_comes_back(self):
        """localectl writes a file of the very same name."""
        mine = self.fake / "etc/X11/xorg.conf.d/00-keyboard.conf"
        mine.parent.mkdir(parents=True)
        mine.write_text("# Written by systemd-localed(8)\n")
        self.install("--force")
        self.assertIn("XkbLayout", mine.read_text())
        self.settings(LAYOUTS="us")   # ours by now: replaced without a second backup
        self.install("--force")
        self.assertEqual(len(list(mine.parent.glob("*.bak-*"))), 1)
        self.assertEqual(self.script("--uninstall").returncode, 0)
        self.assertEqual(mine.read_text(), "# Written by systemd-localed(8)\n")
        self.assertEqual(list(mine.parent.glob("*.bak-*")), [])


# Firefox comes first in the list, then LibreWolf where it is really installed
REAL_LIBREWOLF = os.access("/usr/bin/librewolf", os.X_OK)


class InstallQuestions(SystemBase):
    """The first install in a terminal: the questions, answered on a pty."""

    # AccountsService: the session, in a file
    BUSCTL = LOG_STUB + """f=$XM_TEST_LOG.session
case "$*" in
  *get-property*Session) echo "s \\"$(cat "$f" 2>/dev/null || echo ubuntu)\\"" ;;
  *SetSession*) for a; do :; done; echo "$a" >"$f" ;;
esac
"""

    def setUp(self):
        super().setUp()
        (self.repo / "config/settings").unlink()
        self.sb.stub("busctl", self.BUSCTL)
        self.sb.stub("fc-list", LOG_STUB + 'ls "$HOME/.local/share/fonts" 2>/dev/null | sed "s/.*/JetBrainsMono Nerd Font/"\n')
        self.sb.stub("fc-cache")
        (self.fake / "etc/default").mkdir()
        (self.fake / "etc/default/keyboard").write_text('XKBLAYOUT="us"\nXKBVARIANT=""\n')
        (self.fake / "etc/localtime").symlink_to("/usr/share/zoneinfo/Europe/Berlin")
        # the font: an archive of four files, and a "curl" that hands it over
        font = self.sb.root / "font"
        font.mkdir()
        names = [f"JetBrainsMonoNerdFont-{k}.ttf" for k in ("Regular", "Bold", "Italic", "BoldItalic")]
        for n in [*names, "OFL.txt", "JetBrainsMonoNerdFont-Thin.ttf"]:
            (font / n).write_text(n)
        archive = self.sb.root / "font.tar.xz"
        subprocess.run(["tar", "-cJf", archive, "-C", font, *os.listdir(font)], check=True)
        self.sb.stub("curl", LOG_STUB + f'while [ "$1" != -o ]; do shift; done; cp "{archive}" "$2"\n')
        self.sb.env["XM_FONT_SUM"] = hashlib.sha256(archive.read_bytes()).hexdigest()

    def answer(self, answers=(), args=()):
        """install.sh on a terminal. answers: (words in the question, what to
        type), used up in order; Enter for any other question."""
        master, slave = pty.openpty()
        p = self.sb.popen("bash", self.repo / "install.sh", *args, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        out, left, end, self.asked = "", list(answers), time.monotonic() + 60, 0
        while time.monotonic() < end:
            if select.select([master], [], [], 0.2)[0]:
                try:
                    data = os.read(master, 65536)
                except OSError:   # it has gone
                    break
                if not data:
                    break
                out += data.decode(errors="replace")
            elif re.search(r"\] $", out) and p.poll() is None:   # waiting for us
                question = out[out.rindex("\r\n\r\n") if "\r\n\r\n" in out[-900:] else -900:]
                hit = next((a for a in left if a[0] in question), None)
                if hit:
                    left.remove(hit)
                self.asked += 1
                self.assertLess(self.asked, 40, "it goes on asking: " + question)
                out += "\r\n\r\n"
                os.write(master, ((hit[1] if hit else "") + "\n").encode())
        os.close(master)
        self.assertEqual(left, [], out[-1500:])
        return p.wait(10), out

    def test_enter_all_the_way_installs_the_plain_setup(self):
        rc, out = self.answer()
        self.assertEqual(rc, 0, out[-2000:])
        settings = (self.repo / "config/settings").read_text()
        for line in ("LAYOUTS=", "LOCATION=", "THEME=purple", "EXTRAS=()", "XKB_OPTIONS=grp_led:scroll"):
            self.assertIn(f"\n{line}\n", settings)
        self.assertRegex(self.installed(".config/gammastep/config.ini"), r"(?m)^lat=52\.5\nlon=13\.4$")
        self.assertEqual(self.there([f for fs in self.EXTRA.values() for f in fs]), [])
        self.assertTrue((self.sb.home / ".local/state/xm-first-login").exists())
        fonts = self.sb.home / ".local/share/fonts/JetBrainsMonoNerdFont"
        self.assertEqual(len(list(fonts.iterdir())), 5, "four faces and the licence")
        self.assertIn("SetSession s xmonad", "\n".join(self.sb.calls()))
        self.assertIn("Log out and in again", out)
        # and out again: the session as before, the font gone, no first login pending
        self.assertEqual(self.script("--uninstall").returncode, 0)
        self.assertFalse(fonts.exists())
        self.assertFalse((self.sb.home / ".local/state/xm-first-login").exists())
        self.assertIn("SetSession s ubuntu", self.sb.calls()[-1] + "\n".join(self.sb.calls()))

    def test_answers_go_into_the_settings_and_the_files(self):
        self.sb.stub("firefox")
        self.sb.stub("chromium")
        self.sb.unstub("librewolf")
        rc, out = self.answer([("1. Keyboard", "us,xx"), ("Keyboard", "gb,de(nodeadkeys)"), ("Right Alt", "y"),
                               ("2. Where", "somewhere"), ("Where", "48.1:11.6"), ("Chromium", "2" if not REAL_LIBREWOLF else "3"),
                               ("4. Colours", "pink"), ("  [purple]", "blue"), ("net panel", "y"),
                               ("icon font", "n"), ("Log in to this", "n")])
        self.assertEqual(rc, 0, out[-2000:])
        self.assertIn("no layout called xx", out)
        settings = (self.repo / "config/settings").read_text()
        for line in ("LAYOUTS=gb,de", "LAYOUT_VARIANTS=,nodeadkeys", "XKB_OPTIONS=grp_led:scroll,lv3:ralt_alt",
                     "LOCATION=48.1:11.6", "THEME=blue", "EXTRAS=(net-panel)", '  "w | Chromium | chromium"'):
            self.assertIn(f"\n{line}\n", settings)
        self.assertIn("# Where you are, for the night light's", settings, "its comments are gone")
        self.assertEqual(self.there(self.EXTRA["net-panel"]), self.EXTRA["net-panel"])
        self.assertIn('cPurple      = "#375c8a"', self.installed(".config/xmonad/xmonad.hs"))
        self.assertNotIn("SetSession", "\n".join(self.sb.calls()))
        # a second run asks nothing
        rc, again = self.answer()
        self.assertEqual((rc, self.asked), (0, 0), again[-2000:])

    def test_no_at_the_end_changes_nothing(self):
        rc, out = self.answer([("Go on?", "n")])
        self.assertEqual(rc, 1)
        self.assertIn("nothing was changed", out)
        self.assertFalse((self.repo / "config/settings").exists())
        self.assertEqual(list(self.sb.home.iterdir()), [])
        self.assertNotIn("sudo", "\n".join(self.sb.calls()))

    def test_another_font_file_is_refused(self):
        self.sb.env["XM_FONT_SUM"] = "0" * 64
        out = self.install("--force", "--font")
        self.assertIn("its checksum differs", out)
        self.assertFalse((self.sb.home / ".local/share/fonts/JetBrainsMonoNerdFont").exists())

    def test_nobody_to_answer_no_questions(self):
        out = self.install("--force")   # no terminal
        self.assertNotIn("1. Keyboard", out)
        self.assertIn("config/settings made", out)


class Theme(InstallBase):
    def colours(self, folder):
        return {c.lower() for f in folder.rglob("*") if f.is_file() and f.suffix not in (".xpm", ".py")
                for c in re.findall(r"#[0-9a-fA-F]{6}\b", f.read_text(errors="replace"))}

    def test_every_purple_becomes_the_theme_s(self):
        old = {"#453a62", "#5e5086", "#8f4e8b", "#c678dd", "#3d3354", "#221c31", "#2e2645"}
        for theme, mine in (("green", {"#1b4d35", "#246949", "#2a7d43", "#3cb863"}),
                            ("'#8f4e8b #112233 #445566 #778899'", {"#112233", "#445566", "#778899"})):
            with self.subTest(theme=theme):
                self.settings(THEME=theme)
                self.install()
                places = [self.sb.home / d for d in (".config/xmonad", ".config/xmobar", ".config/dunst",
                                                     ".config/terminator", ".local/bin")]
                got = set().union(*map(self.colours, places))
                self.assertLessEqual(mine, got)
                self.assertEqual((got & old) - set(re.findall("#[0-9a-f]{6}", theme)), set())
        for script in (self.sb.home / ".local/bin").glob("xm-*"):
            self.assertTrue(os.access(script, os.X_OK), script.name)

    def test_the_scripts_draw_in_hex_colours(self):
        """A colour written another way (0x8F, 0.37) would stay purple."""
        for name in ("xm-overview", "xm-lock-keys"):
            self.assertRegex((REPO / "xmonad/bin" / name).read_text(), r'PURPLE.*= .*"#(5e5086|8f4e8b)"')

    def test_a_wrong_theme_installs_nothing(self):
        for theme in ("pink", "'#123456'", "'#12345 #123456 #123456 #123456'"):
            with self.subTest(theme=theme):
                self.settings(THEME=theme)
                r = self.script("--no-apt")
                self.assertEqual(r.returncode, 1)
                self.assertIn("THEME=", r.stderr)


    def test_the_first_theme_again_is_built_again(self):
        """Its file was as old as the repo's, older than the program built with
        the other theme: the build was skipped and the old colours stayed."""
        built = self.sb.root / "built"
        hs = self.sb.home / ".config/xmonad/xmonad.hs"
        for theme in ("purple", "blue", "purple"):
            self.settings(THEME=theme)
            time.sleep(0.02)
            self.install()
            if built.exists():
                self.assertGreater(hs.stat().st_mtime_ns, built.stat().st_mtime_ns, theme)
            time.sleep(0.02)
            built.touch()

    def test_setup_keeps_your_own_colours(self):
        """The question's Enter; written without quotes they were a comment."""
        text = (REPO / "install.sh").read_text()
        save = text[text.index("save_settings() {"):]
        save = save[:save.index("\n}\n") + 3]
        mine = "#111111 #222222 #333333 #444444"
        self.settings(THEME=f'"{mine}"')
        r = self.sb.run("bash", "-c", f'cfg={self.repo}/config; . $cfg/settings; {save}\nsave_settings; '
                                      'THEME=; . $cfg/settings; echo "$THEME"')
        self.assertEqual(r.stdout.strip(), mine, r.stderr)


class ChangeTheme(InstallBase):
    """xm-theme set: the installed files repainted, xmonad built and restarted."""

    def setUp(self):
        super().setUp()
        self.install()
        self.sb.env["PATH"] = f"{self.sb.stubs}:{self.sb.home}/.local/bin:/usr/bin:/bin"
        self.sb.stub("dunstctl")
        self.sb.clear_calls()

    def theme(self, *args):
        return self.sb.run("python3", self.sb.home / ".local/bin/xm-theme", *args)

    def test_it_paints_builds_restarts_and_keeps_it(self):
        self.assertEqual(self.theme().stdout, "purple\n")
        r = self.theme("set", "blue")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual([c for c in self.sb.calls() if not c.startswith("xm-notify")],
                         ["xmonad --recompile", "dunstctl reload", "xmonad --restart"])
        self.assertRegex(self.sb.calls()[-1], "^xm-notify theme .*Theme Blue$")
        self.assertEqual(self.theme().stdout, "blue\n")
        self.assertIn("\nTHEME=blue\n", (self.repo / "config/settings").read_text())
        self.assertIn("#375c8a", self.installed(".config/dunst/dunstrc"))
        self.assertTrue(os.access(self.sb.home / ".local/bin/xm-keys-hold", os.X_OK))
        check = self.sb.run("bash", self.repo / "install.sh", "--check", timeout=60).stdout
        self.assertNotIn("differs", check, "not what install.sh makes of the same theme")

    def test_any_theme_can_follow_any_other(self):
        """Also one whose colours are white, as the text is."""
        places = [self.sb.home / d for d in (".config/xmonad", ".config/xmobar", ".config/dunst",
                                             ".config/terminator", ".local/bin")]
        files = [f for d in places for f in d.rglob("*") if f.is_file()]
        before = {f: f.read_bytes() for f in files}
        for theme in ("#ffffff #ffffff #ffffff #ffffff", "red", "purple"):
            self.assertEqual(self.theme("set", theme).returncode, 0)
        self.assertEqual([f for f in files if f.read_bytes() != before[f]], [])
        self.assertEqual((self.sb.home / ".local/state/xm-theme").read_text(), "#ffffff #ffffff #ffffff #ffffff\n")

    def test_the_same_theme_again_restarts_nothing(self):
        self.theme("set", "purple")
        self.assertEqual([c.split()[0] for c in self.sb.calls()], ["xm-notify"])

    def test_a_failed_build_leaves_the_old_colours(self):
        self.sb.stub("xmonad", LOG_STUB + "exit 1\n")
        self.assertEqual(self.theme("set", "red").returncode, 1)
        self.assertEqual(self.theme().stdout, "purple\n")
        self.assertIn("\nTHEME=purple\n", (self.repo / "config/settings").read_text())
        self.assertNotIn("xmonad --restart", self.sb.calls())
        self.assertIn("Theme not changed", self.sb.calls()[-1])

    def test_the_repo_gone_changes_it_all_the_same(self):
        shutil.rmtree(self.repo)
        r = self.theme("set", "green")
        self.assertEqual(r.returncode, 0)
        self.assertIn("not kept", r.stderr)
        self.assertEqual(self.theme().stdout, "green\n")

    def test_not_a_theme(self):
        for wrong in ("pink", "#12 #34 #56 #78", ""):
            r = self.theme("set", wrong)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("isn't purple", r.stderr)
        self.assertEqual(self.sb.calls(), [])


class ThemePanel(ScriptCase):
    """The panel (Alt+Ctrl+T), the real one; what it runs is logged."""
    real = ("xm-theme-panel", "xm-theme")

    def setUp(self):
        super().setUp()
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        self.sb.stub("xm-theme")   # what it starts; it reads the real one beside itself
        self.hs = self.sb.home / ".config/xmonad/xmonad.hs"
        self.hs.parent.mkdir(parents=True)
        shutil.copy(REPO / "xmonad/xmonad.hs", self.hs)

    def after(self, *keys):
        """What it ran, once these keys were pressed and it has closed."""
        self.sb.clear_calls()
        proc = self.sb.popen("xm-theme-panel", start_new_session=True)
        self.addCleanup(lambda: (proc.poll() is None and proc.kill(), proc.wait()))
        w = wait_for(lambda: self.x._run("xdotool", "search", "--onlyvisible", "--classname",
                                         "^xm-theme-panel$").stdout.split(), 10, what="the panel")[0]
        time.sleep(0.3)
        self.x._run("xdotool", "windowfocus", "--sync", w)
        for k in keys:
            if callable(k):
                k(self.x.info(int(w)))
            else:
                self.x._run("xdotool", "key", k)
            time.sleep(0.05)
        proc.wait(3)
        time.sleep(0.2)
        return self.sb.calls()

    def test_keys(self):
        blue, red = "#284365 #375c8a #0171a7 #0fa9e9", "#613236 #84454b #a44a46 #f16c71"
        for keys, ran in ((("2", "Return"), [blue]), (("Down", "Down", "Down", "Return"), [red]),
                          (("4", "Escape"), []), (("Return",), []), (("2", "1", "Return"), [])):
            with self.subTest(keys=keys):
                self.assertEqual(self.after(*keys), [f"xm-theme set {c}" for c in ran])

    def test_your_own_colour(self):
        """Left and right turn it; the last one is remembered beside the others."""
        (ran,) = self.after("Right", "Right", "Return")   # from purple's 318
        four = ran.split()[2:]
        self.assertEqual(len(four), 4)
        self.assertEqual(four[3], "#d473cc")   # hue 330
        own = self.sb.home / ".local/state/xm-theme"
        own.parent.mkdir(parents=True)
        own.write_text("#111111 #222222 #333333 #444444\n")
        self.assertEqual(self.after("5", "Return"), ["xm-theme set #111111 #222222 #333333 #444444"])

    def test_the_mouse(self):
        def at(x, y):
            def click(g):
                self.x._run("xdotool", "mousemove", str(g["x"] + x), str(g["y"] + (y if y > 0 else g["height"] + y)),
                            "click", "1")
            return click
        self.assertEqual(self.after(at(120, 140), at(60, -34)), ["xm-theme set #1b4d35 #246949 #2a7d43 #3cb863"])


class GetScript(InstallBase):
    """get.sh: the newest release into ~/frostmonad, then its installer."""

    def setUp(self):
        super().setUp()
        self.sb.unstub("git")
        self.origin = self.sb.root / "origin"
        self.origin.mkdir()
        (self.origin / "install.sh").write_text('#!/bin/sh\necho "installer $(cat VERSION) $*"\n')
        (self.origin / "install.sh").chmod(0o755)
        self.git("init", "-q", "-b", "main")
        for version in ("1.9.0", "1.10.0"):
            self.release(version)
        self.sb.env.update(FROSTMONAD_REPO=f"file://{self.origin}", XM_NO_TTY="1")

    def git(self, *args):
        subprocess.run(["git", "-C", self.origin, "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True,
                       capture_output=True)

    def release(self, version):
        (self.origin / "VERSION").write_text(version)
        self.git("add", "-A")
        self.git("commit", "-qm", version)
        self.git("tag", "-a", f"v{version}", "-m", version)

    def get(self, *args):
        """As the README has it: through a pipe."""
        return self.sb.run("sh", "-c", f'cat "{REPO / "get.sh"}" | sh -s -- "$@"', "sh", *args)

    def test_gets_the_newest_then_updates(self):
        r = self.get("--font")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("installer 1.10.0 --font", r.stdout)
        self.assertEqual(r.stderr, "", "a warning that would worry a newcomer")
        self.release("1.11.0")
        r = self.get()
        self.assertIn("installer 1.11.0", r.stdout, r.stderr)
        self.assertEqual(r.stderr, "")

    def test_a_download_cut_off_goes_on_the_next_time(self):
        """The folder is there already then, with nothing in it."""
        cut = self.sb.home / "frostmonad"
        subprocess.run(["git", "init", "-q", cut], check=True)
        r = self.get()
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn("installer 1.10.0", r.stdout)

    def test_work_of_yours_there_is_left_alone(self):
        self.get()
        mine = self.sb.home / "frostmonad/VERSION"
        mine.write_text("mine")
        r = self.get()
        self.assertEqual(r.returncode, 1)
        self.assertIn("changes of your own", r.stderr)
        self.assertEqual(mine.read_text(), "mine")

    def test_another_system_is_refused(self):
        (self.fake / "etc/os-release").write_text("ID=debian\nVERSION_ID=13\n")
        r = self.get()
        self.assertEqual(r.returncode, 1)
        self.assertIn("this is debian 13", r.stderr)
        self.assertFalse((self.sb.home / "frostmonad").exists())


class InstallGuards(InstallBase):
    def test_another_system_is_refused_and_nothing_changes(self):
        (self.fake / "etc/os-release").write_text("ID=ubuntu\nVERSION_ID=24.04\n")
        (self.repo / "config/settings").unlink()
        r = self.script()
        self.assertEqual(r.returncode, 1)
        self.assertIn("this is ubuntu 24.04", r.stderr)
        self.assertEqual(list(self.sb.home.iterdir()), [])
        self.assertFalse((self.repo / "config/settings").exists())
        self.assertEqual(self.sb.calls(), [])
        self.install("--no-apt", "--force")

    def test_no_apt_before_the_packages_are_there_changes_nothing(self):
        """It copied everything, then failed to build."""
        self.sb.env["PATH"] = str(self.sb.root / "few")
        (self.sb.root / "few").mkdir()
        for prog in ("bash", "dirname", "date"):   # not xmonad, real or stub
            (self.sb.root / "few" / prog).symlink_to(shutil.which(prog))
        r = self.script("--no-apt")
        self.assertEqual(r.returncode, 1)
        self.assertIn("xmonad isn't installed yet", r.stderr)
        self.assertEqual(list(self.sb.home.iterdir()), [])

    def test_a_part_that_needs_sudo_with_no_apt_is_refused(self):
        r = self.script("--no-apt", "--amd")
        self.assertEqual(r.returncode, 2)
        self.assertIn("needs sudo", r.stderr)


class Uninstall(InstallBase):
    def tree(self):
        return {str(p.relative_to(self.sb.home)): p.read_bytes() if p.is_file() else None
                for p in self.sb.home.rglob("*")}

    def uninstall(self, *args):
        r = self.script("--uninstall", "--no-apt", *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_the_home_is_as_before(self):
        """Files of yours, a link and ~/.bashrc included; folders it made for
        your pictures and the shared history stay."""
        home = self.sb.home
        (home / ".config/dunst").mkdir(parents=True)
        (home / ".config/dunst/dunstrc").write_text("mine\n")
        (home / "dotfiles").mkdir()
        (home / "dotfiles/Xresources").write_text("mine too\n")
        (home / ".Xresources").symlink_to("dotfiles/Xresources")
        (home / ".bashrc").write_text("alias l=ls\n")
        before = self.tree()
        self.install()
        self.assertNotEqual(self.tree(), before)
        self.install()
        self.uninstall()
        left = {p: t for p, t in self.tree().items() if p not in before}
        self.assertEqual({p for p in left if not p.startswith("Pictures")} - {".config/.xm-installed"},
                         {p for p in left if p in (".local", ".local/bin", ".icons")})
        self.assertEqual({p: t for p, t in self.tree().items() if p in before}, before)
        self.assertTrue((home / ".Xresources").is_symlink())

    def test_what_you_changed_in_place_is_kept(self):
        self.install()
        rc = self.sb.home / ".config/picom/picom.conf"
        rc.write_text("my own work\n")
        self.uninstall()
        (kept,) = (self.sb.home / ".config").glob("picom.changed-*")
        self.assertEqual((kept / "picom.conf").read_text(), "my own work\n")

    def test_not_from_inside_the_session(self):
        self.install()
        self.sb.env["XDG_CURRENT_DESKTOP"] = "xmonad"
        r = self.script("--uninstall", "--no-apt")
        self.assertEqual(r.returncode, 1)
        self.assertIn("log in to Ubuntu's own", r.stderr)
        self.assertTrue((self.sb.home / ".local/bin/xm-kbd").exists())

    def test_nothing_installed_nothing_removed(self):
        mine = self.sb.home / ".Xresources"
        mine.write_text("mine\n")
        r = self.script("--uninstall")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(mine.read_text(), "mine\n")


class Terminal:
    """An interactive bash on a pty of its own, as in a terminal window."""

    def __init__(self, sb):
        self.master, slave = pty.openpty()
        self.proc = subprocess.Popen(["bash", "-i"], env=sb.env | {"TERM": "xterm-256color"}, cwd=sb.home,
                                     stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        self.out, self.n = b"", 0
        self.type("")

    def read(self):
        while select.select([self.master], [], [], 0)[0]:
            try:
                got = os.read(self.master, 65536)
            except OSError:   # bash has ended
                break
            if not got:
                break
            self.out += got
        return self.out.decode(errors="replace")

    def keys(self, text):
        os.write(self.master, text.encode())

    def type(self, line):
        """Runs a line; returns once bash is back at the prompt after it."""
        if line:
            self.keys(line + "\r")
        self.n += 1
        self.keys(f" echo at-$(({self.n}+1000))\r")   # a space first: not in the history
        wait_for(lambda: f"at-{self.n + 1000}" in self.read(), timeout=15, what=f"the prompt after {line!r}")

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        os.close(self.master)


class BashHistory(ScriptCase):
    """config/bash/history.bash in real interactive shells. fzf is a stub: it
    keeps the list it was given and picks the first command with $PICK in it."""

    FZF = """#!/usr/bin/env python3
import os, sys
data = sys.stdin.buffer.read()
open(os.environ["FZF_LIST"], "wb").write(data)
open(os.environ["FZF_LIST"] + ".args", "w").write("\\n".join(sys.argv[1:]))
for item in data.decode().split("\\0"):
    if os.environ["PICK"] in item:
        print(item)
        sys.exit(0)
sys.exit(130)
"""

    def setUp(self):
        super().setUp()
        self.sb.stub("fzf", self.FZF)
        self.list = self.sb.root / "fzf-list"
        self.sb.env |= {"FZF_LIST": str(self.list), "PICK": "nothing-like-it"}
        self.file = self.sb.home / ".local/state/bash/history"
        # the history lines of the real ~/.bashrc, a prompt hook as starship's, then ours
        (self.sb.home / ".bashrc").write_text(
            "HISTCONTROL=ignoreboth\nshopt -s histappend\nHISTSIZE=1000\nHISTFILESIZE=2000\n"
            "status() { last=$?; }\nPROMPT_COMMAND=status\n"
            f". {REPO}/config/bash/history.bash\n")

    def terminal(self):
        t = Terminal(self.sb)
        self.addCleanup(t.close)
        return t

    def search(self, t):
        """Ctrl+R in this terminal: the commands fzf was given, with their times."""
        self.list.unlink(missing_ok=True)
        t.keys("\x12")
        wait_for(lambda: Path(f"{self.list}.args").exists() and self.list.exists(), what="Ctrl+R to run fzf")
        return [tuple(i.split("\t", 1)) for i in self.list.read_text().split("\0") if i]

    def test_ctrl_r_finds_what_another_open_terminal_ran(self):
        a, b = self.terminal(), self.terminal()
        a.type("echo from-a")
        b.type("echo from-b")
        found = self.search(a)
        self.assertEqual([c for _, c in found], ["echo from-b", "echo from-a"], "newest first")
        self.assertRegex(found[0][0], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")

    def test_up_keeps_to_this_terminals_commands(self):
        a, b = self.terminal(), self.terminal()
        a.type("echo from-a")
        b.type("echo from-b")
        a.keys("\x1b[A\x01: up \x05\r")   # Up, then ": up " before the command
        a.type("")
        self.assertIn(": up echo from-a", self.file.read_text())

    def test_a_killed_terminal_loses_nothing(self):
        t = self.terminal()
        t.type("echo before-the-crash")
        t.proc.kill()
        self.assertIn("echo before-the-crash", self.file.read_text())
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)

    def test_one_still_running_when_its_terminal_closes_is_kept(self):
        t = self.terminal()
        t.keys("sleep 300\r")
        wait_for(lambda: "sleep" in self.children(t), what="sleep to run")
        os.killpg(os.tcgetpgrp(t.master), signal.SIGHUP)   # as the terminal does
        t.proc.send_signal(signal.SIGHUP)
        t.proc.wait(timeout=10)
        self.assertEqual(self.file.read_text().count("\nsleep 300\n"), 1)

    def children(self, t):
        return self.sb.run("ps", "-o", "comm=", "--ppid", t.proc.pid).stdout.split()

    def test_the_pick_lands_on_the_prompt_and_waits(self):
        self.sb.env["PICK"] = "выбор"
        t = self.terminal()
        t.type("echo выбор")
        t.type("echo other")
        t.keys("oth")
        self.search(t)
        self.assertIn("--query=oth", Path(f"{self.list}.args").read_text().split("\n"))
        self.assertEqual(self.file.read_text().count("выбор"), 1, "it ran by itself")
        t.keys("-edited\r")   # typed at its end
        t.type("")
        self.assertIn("\necho выбор-edited\n", self.file.read_text())

    def test_escape_leaves_the_prompt_as_it_was(self):
        t = self.terminal()
        t.keys("echo half")
        self.search(t)
        t.keys("-typed\r")
        t.type("")
        self.assertIn("\necho half-typed\n", self.file.read_text())

    def test_a_command_of_several_lines_stays_one(self):
        t = self.terminal()
        t.keys("cat <<E\rone\rtwo\rE\r")
        t.type("")
        self.assertEqual([c for _, c in self.search(t)], ["cat <<E\none\ntwo\nE"])

    def test_repeats_and_old_commands(self):
        """Each command once; the ones from before times were kept have none."""
        self.file.parent.mkdir(parents=True)
        self.file.write_text("#0\nls\n#0\ngit log\n#1750000000\nls\n#0\nold\n")
        found = self.search(self.terminal())
        self.assertEqual([c for _, c in found], ["old", "ls", "git log"])
        self.assertEqual([bool(w.strip()) for w, _ in found], [False, True, False])

    def test_a_space_first_keeps_it_out(self):
        t = self.terminal()
        t.type(" echo secret")
        t.type("echo public")
        self.assertNotIn("secret", self.file.read_text())

    def test_nothing_is_cut_however_long(self):
        """~/.bashrc's HISTFILESIZE=2000 cut the file in every new shell."""
        self.file.parent.mkdir(parents=True)
        self.file.write_text("".join(f"#0\necho {i}\n" for i in range(5000)))
        t = self.terminal()
        t.type("echo new")
        t.keys("exit\r")
        t.proc.wait(timeout=10)
        self.assertEqual(self.file.read_text().count("\necho "), 5001)

    def test_loading_bashrc_again_cuts_nothing(self):
        """The second time, its HISTFILESIZE=2000 came with HISTFILE already
        on the shared file: that cut it to 2000."""
        self.file.parent.mkdir(parents=True)
        self.file.write_text("".join(f"#0\necho {i}\n" for i in range(5000)))
        t = self.terminal()
        t.type("echo new")
        t.type(" . ~/.bashrc")
        t.type(" . ~/.bashrc")
        t.type("echo newer")
        self.assertEqual(self.file.read_text().count("\necho "), 5002)
        self.assertFalse((self.sb.home / ".history").exists(), "bash's own name when HISTFILE is empty")
        t.type(" echo known:$(history | grep -c 'echo 4999$')")   # not read in again
        self.assertIn("known:1\r", t.read())

    def test_a_terminal_open_since_before_brings_its_commands(self):
        """Its history was ~/.bash_history until it loads ~/.bashrc again."""
        rc = self.sb.home / ".bashrc"
        now = rc.read_text()
        rc.write_text(now.replace(f". {REPO}/config/bash/history.bash\n", ""))
        t = self.terminal()
        t.type("echo earlier")
        rc.write_text(now)
        t.type(" . ~/.bashrc")
        t.type("echo later")
        self.assertEqual([c for _, c in self.search(t)], ["echo later", "echo earlier"])

    def test_the_rest_of_bashrc_still_works(self):
        """$? reaches the prompt's hooks, loading twice adds nothing, and
        `history` prints no times (the "alert" alias reads the command there)."""
        t = self.terminal()
        t.type(". ~/.bashrc; . ~/.config-none 2>/dev/null; . ~/.bashrc")
        t.keys("(exit 7)\r echo status-$last-$?\r")
        wait_for(lambda: "status-7-7" in t.read(), what="the exit status")
        t.type(' echo "hooks:${#PROMPT_COMMAND[@]}"')
        self.assertIn("hooks:2", t.read())
        t.type("echo last-one")
        t.type(" history | tail -n1 | sed 's/^ *[0-9]* */<&/; s/^<[ 0-9]*/</; s/$/>/'")
        self.assertIn("<echo last-one>", t.read())

    def test_without_fzf_ctrl_r_stays_bashs_own(self):
        (self.sb.home / ".bashrc").write_text(
            f"command() {{ return 1; }}\n. {REPO}/config/bash/history.bash\nunset -f command\n")
        t = self.terminal()
        t.type(" bind -q reverse-search-history")
        self.assertIn('invoked via "\\C-r"', t.read())
