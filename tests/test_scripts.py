"""Small scripts, with their outside programs stubbed."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from xmtest import LOG_STUB, REPO, Sandbox, Window, Xvfb, wait_for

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
        out = self.sb.run("xm-nvrun", "env").stdout
        for var in ("__NV_PRIME_RENDER_OFFLOAD=1", "__GLX_VENDOR_LIBRARY_NAME=nvidia",
                    "__VK_LAYER_NV_optimus=NVIDIA_only"):
            self.assertIn(var, out.splitlines())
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
    def test_skips_ghc_when_nothing_changed(self):
        """xmonad runs the build script at every login: no 2 s rebuild then."""
        d = Path(tempfile.mkdtemp(prefix="xm-test-build-"))
        self.addCleanup(shutil.rmtree, d)
        shutil.copy2(REPO / "xmonad/build", d)
        (d / "xmonad.hs").write_text("main = pure ()\n")
        binary = d / "xmonad-x86_64-linux"
        binary.write_text("old binary")
        later = time.time() + 5
        os.utime(binary, (later, later))
        env = {"PATH": "/nonexistent", "HOME": str(d)}   # ghc would not be found
        r = subprocess.run(["/bin/sh", "./build", str(binary)], cwd=d, env=env, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(binary.read_text(), "old binary")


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

    def test_alt_b_closes_both_when_running(self):
        self.sb.env["XM_TEST_RUNNING"] = "xmobar"
        self.sb.run("xm-bar", "toggle")
        self.assertIn("pkill -x trayer", self.sb.calls())
        self.assertIn("pkill -x xmobar", self.sb.calls())


if __name__ == "__main__":
    unittest.main()
