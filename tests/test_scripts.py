"""Small scripts, with their outside programs stubbed."""
import fcntl
import importlib.machinery
import importlib.util
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from xmtest import BIN, LOG_STUB, REPO, Sandbox, Window, Xvfb, wait_for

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

    def test_do_not_disturb_bell(self):
        self.sb.stub("dunstctl", DUNSTCTL)
        out = self.widths(("xm-dnd", "bar"), {"off": {}, "on": {"XM_PAUSE": "50"}})
        self.assertNotEqual(out["off"], out["on"])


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


class VolumeCache(ScriptCase):
    """The bar reads volume and mic from a cache (wpctl is ~21 ms of CPU and
    the bar asks every second); xm-events refreshes it on every change."""
    real = ("xm-volume",)

    def setUp(self):
        super().setUp()
        self.sb.stub("wpctl", WPCTL)

    def wpctl_calls(self):
        return [c for c in self.sb.calls() if c.startswith("wpctl get-volume")]

    def test_bar_uses_the_cache_until_a_refresh(self):
        self.assertIn(" 45%", self.sb.run("xm-volume", "bar").stdout)
        self.sb.env["XM_VOL"] = "0.80"
        self.sb.clear_calls()
        self.assertIn(" 45%", self.sb.run("xm-volume", "bar").stdout)
        self.assertEqual(self.wpctl_calls(), [])
        self.sb.run("xm-volume", "refresh")          # what xm-events runs on a change
        self.assertIn(" 80%", self.sb.run("xm-volume", "bar").stdout)

    def test_keys_update_it(self):
        self.sb.run("xm-volume", "bar")
        self.sb.env["XM_MUTED"] = "1"
        self.sb.run("xm-volume", "mute")
        self.assertIn("<fc=#555555>  45%</fc>", self.sb.run("xm-volume", "bar").stdout)   # grey: muted

    def test_an_old_cache_is_read_again(self):
        """Without xm-events nothing refreshes it: after 30 s wpctl is asked."""
        (self.sb.run_dir / "xm-volume.DEFAULT_AUDIO_SINK").write_text("10 0 1000\n")
        self.assertIn(" 45%", self.sb.run("xm-volume", "bar").stdout)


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


PLAYERCTL = LOG_STUB + """case "$*" in
  play-pause|next|previous) [ -z "$XM_NO_PLAYER" ] ;;
  status) echo "${XM_STATUS:-Playing}" ;;
  "metadata artist") echo "Simon & Garfunkel" ;;
  "metadata title") echo "<Mrs Robinson>" ;;
  *playerName*) echo firefox ;;
esac
"""


class Media(ScriptCase):
    """Media keys show what they did (the rule: every change pops up)."""
    real = ("xm-media",)

    def setUp(self):
        super().setUp()
        self.sb.stub("playerctl", PLAYERCTL)

    def popup(self, *args):
        self.assertEqual(self.sb.run("xm-media", *args).returncode, 0)
        return [c for c in self.sb.calls() if c.startswith("xm-notify media")]

    def test_playing_shows_the_track_escaped_for_dunst(self):
        (line,) = self.popup("play-pause")
        self.assertIn("Simon &amp; Garfunkel – &lt;Mrs Robinson&gt;", line)
        self.assertIn("Firefox", line)

    def test_paused(self):
        self.sb.env["XM_STATUS"] = "Paused"
        (line,) = self.popup("next")
        self.assertIn("Paused", line)

    def test_no_player(self):
        self.sb.env["XM_NO_PLAYER"] = "1"
        (line,) = self.popup("previous")
        self.assertIn("No media player", line)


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


class InstallScript(ScriptCase):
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
        "config/x11/Xresources": ".Xresources",
        "config/x11/xsessionrc": ".xsessionrc",
        "config/x11/xinputrc": ".xinputrc",
        "config/x11/cursor-index.theme": ".icons/default/index.theme",
    }

    def setUp(self):
        super().setUp()
        self.repo = self.sb.root / "repo"
        shutil.copytree(REPO, self.repo, ignore=shutil.ignore_patterns(".git", "tests", "docs", "__pycache__"))
        self.sb.stub("git", LOG_STUB + "exit 1\n")   # not a repo: leaves git's hooks setting alone

    def install(self):
        r = self.sb.run("bash", self.repo / "install.sh", "--no-apt", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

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


if __name__ == "__main__":
    unittest.main()
