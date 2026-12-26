"""The scripts that read the hardware: battery, brightness, keyboard light,
GPU, CPU temperature, charge limit, displays, screenshots, USB drives, and
the clock's calendar. Their programs are stubs, and /sys is a fake tree
(XM_SYS): nothing here changes your screen, backlight or drives."""
import calendar
import datetime
import json
import os
import re
import signal
import subprocess
import time
import unittest
from pathlib import Path

from xmtest import LOG_STUB, REPO, Sandbox, wait_for


def visible(markup):
    """What the bar shows: tags dropped."""
    return re.sub(r"<[^>]*>", "", markup.rstrip("\n"))


# xm-dmenu: picks the first line containing $XM_PICK (none: Esc); the
# profile-name prompt answers $XM_NAME
DMENU = LOG_STUB + """menu=$(cat)
case "$*" in *"Profile name"*) [ -n "$XM_NAME" ] && echo "$XM_NAME"; exit $? ;; esac
printf '%s\\n' "$menu" >"$XM_TEST_LOG.menu"
[ -n "$XM_PICK" ] || exit 1
printf '%s\\n' "$menu" | grep -m1 -F -- "$XM_PICK"
"""


class Case(unittest.TestCase):
    real = ()

    def setUp(self):
        self.sb = Sandbox(real=self.real)
        self.addCleanup(self.sb.cleanup)
        self.sys = self.sb.root / "sys"
        self.sb.env["XM_SYS"] = str(self.sys)

    def write(self, rel, text):
        p = self.sys / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{text}\n")
        return p

    def log(self):
        """Every call, as one text (a pop-up's body may span lines)."""
        return self.sb.log.read_text()

    def popups(self):
        return [c for c in self.sb.calls() if c.startswith("xm-notify")]

    def menu(self):
        return Path(f"{self.sb.log}.menu").read_text().splitlines()


UPOWER = LOG_STUB + """case "$1" in
  -e) [ -n "$XM_NOBAT" ] || echo /org/freedesktop/UPower/devices/battery_BAT0
      echo /org/freedesktop/UPower/devices/line_power_ACAD ;;
  -i) echo "  native-path:          BAT0"
      echo "    state:               $XM_STATE"
      echo "    energy-rate:         ${XM_RATE:-0 W}"
      echo "    percentage:          $XM_PCT%"
      echo "    capacity:            ${XM_CAP:-91.2345}%"
      [ -n "$XM_LEFT" ] && echo "    time to empty:       $XM_LEFT"
      [ -n "$XM_FULL" ] && echo "    time to full:        $XM_FULL"
      echo "  History (rate):" ;;
esac
exit 0
"""


class Battery(Case):
    """A click on the battery: a pop-up with its details."""
    real = ("xm-battery",)

    def setUp(self):
        super().setUp()
        self.sb.stub("upower", UPOWER)

    def battery(self, **env):
        self.sb.env.update({f"XM_{k}": v for k, v in env.items()})
        r = self.sb.run("xm-battery")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.popups()), 1, self.log())
        return self.log()

    def test_on_battery(self):
        log = self.battery(STATE="discharging", PCT="64", RATE="7.5 W", LEFT="2.5 hours")
        self.assertIn("xm-notify -u normal -v 64 battery", log)
        for line in ("Battery 64%", "On battery", "2.5 hours until empty",
                     "Power draw: 7.5 W", "Health: 91% of original capacity"):
            self.assertIn(line, log)

    def test_charging(self):
        log = self.battery(STATE="charging", PCT="41.5", RATE="30 W", FULL="1.2 hours")
        self.assertIn("Battery 41%", log)
        self.assertIn("Charging", log)
        self.assertIn("1.2 hours until full", log)

    def test_held_at_the_charge_limit(self):
        log = self.battery(STATE="pending-charge", PCT="80")
        self.assertIn("Plugged in, not charging (charge limit)", log)
        self.assertNotIn("until", log)
        self.assertNotIn("Power draw", log)   # 0 W says nothing

    def test_no_battery(self):
        log = self.battery(NOBAT="1")
        self.assertIn("No battery found", log)

    def test_a_new_battery_at_full_health(self):
        # upower prints a whole capacity with no decimals: "100%" became "100%%"
        log = self.battery(STATE="discharging", PCT="90", CAP="100")
        self.assertIn("Health: 100% of original capacity", log)


BRIGHTNESSCTL = LOG_STUB + """case "$*" in
  "-c backlight -m") echo "amdgpu_bl1,backlight,77,$XM_PCT%,255" ;;
  *" max") echo 255 ;;
  *" get") echo "$XM_KBD" ;;
esac
exit 0
"""


class LastMinute(Case):
    """xm-battery last-minute, at 2%: counts down, then shuts down cleanly;
    the charger calls it off. XM_LAST_MINUTE shortens the minute."""
    real = ("xm-battery",)

    def setUp(self):
        super().setUp()
        self.ac = self.write("class/power_supply/AC0/online", 0)
        self.sb.env["XM_LAST_MINUTE"] = "2"

    def ended(self):
        return [c for c in self.sb.calls() if "poweroff" in c]

    def test_counts_down_then_shuts_down(self):
        self.assertEqual(self.sb.run("xm-battery", "last-minute").returncode, 0)
        first, second = self.popups()
        self.assertIn("-u critical -v 100 shutdown", first)   # shows during do not disturb too
        self.assertIn("shutting down in 2 s", first)
        self.assertIn("-v 50", second)
        self.assertIn("shutting down in 1 s", second)
        self.assertEqual(self.ended(), ["xm-splash goodbye poweroff"])

    def test_a_minute_by_default(self):
        self.sb.env.pop("XM_LAST_MINUTE")
        proc = self.sb.popen("xm-battery", "last-minute")
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        wait_for(self.popups, what="the countdown")
        self.assertIn("shutting down in 60 s", self.popups()[0])

    def test_the_charger_calls_it_off(self):
        self.sb.env["XM_LAST_MINUTE"] = "30"
        proc = self.sb.popen("xm-battery", "last-minute")
        wait_for(self.popups, what="the countdown")
        self.ac.write_text("1\n")
        self.assertEqual(proc.wait(5), 0)
        self.assertIn("Shutdown called off", self.popups()[-1])
        self.assertEqual(self.ended(), [])

    def test_one_countdown_at_a_time(self):
        self.sb.env["XM_LAST_MINUTE"] = "30"
        proc = self.sb.popen("xm-battery", "last-minute")
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        wait_for(self.popups, what="the countdown")
        self.assertEqual(self.sb.run("xm-battery", "last-minute", timeout=5).returncode, 0)
        self.assertEqual(self.ended(), [])

    def test_locked_it_shuts_down_without_the_goodbye_screen(self):
        self.sb.env["XM_TEST_RUNNING"] = "i3lock"
        self.sb.run("xm-battery", "last-minute")
        self.assertEqual(self.ended(), ["systemctl poweroff"])

    def test_upower_only_steps_in_below_it(self):
        """At 2% too it cut in after 20 s of ours."""
        conf = (REPO / "config/system/upower/70-xm-critical.conf").read_text()
        self.assertRegex(conf, r"(?m)^PercentageAction=1\.0$")
        self.assertRegex(conf, r"(?m)^CriticalPowerAction=PowerOff$")


class Brightness(Case):
    """The Fn brightness keys: 5% a step, never fully black, a pop-up each."""
    real = ("xm-brightness",)

    def setUp(self):
        super().setUp()
        self.sb.stub("brightnessctl", BRIGHTNESSCTL)

    def press(self, arg, pct):
        self.sb.clear_calls()
        self.sb.env["XM_PCT"] = str(pct)
        return self.sb.run("xm-brightness", arg)

    def test_steps_and_pop_up(self):
        for arg, pct, step in (("up", 50, "5%+"), ("down", 50, "5%-"), ("down", 7, "5%-")):
            with self.subTest(arg=arg, pct=pct):
                self.assertEqual(self.press(arg, pct).returncode, 0)
                self.assertIn(f"brightnessctl -q -c backlight set {step}", self.sb.calls())
                self.assertEqual(self.popups(), [f"xm-notify -v {pct} brightness \U000F00DF  Brightness {pct}%"])

    def test_down_stops_at_one_percent(self):
        for pct in (6, 3, 1):
            with self.subTest(pct=pct):
                self.press("down", pct)
                self.assertIn("brightnessctl -q -c backlight set 1%", self.sb.calls())
                self.assertNotIn("brightnessctl -q -c backlight set 5%-", self.sb.calls())

    def test_notify_only_shows(self):
        self.press("notify", 30)
        self.assertFalse([c for c in self.sb.calls() if " set " in c])
        self.assertEqual(len(self.popups()), 1)

    def test_unknown_argument(self):
        r = self.press("sideways", 30)
        self.assertEqual(r.returncode, 2)
        self.assertFalse(self.popups())


class KeyboardLight(Case):
    """Four positions, 0% -> 33% -> 66% -> 100% -> 0%, a pop-up each."""
    real = ("xm-kbdlight",)

    def setUp(self):
        super().setUp()
        self.sb.stub("brightnessctl", BRIGHTNESSCTL)
        (self.sys / "class/leds/asus::kbd_backlight").mkdir(parents=True)

    def test_cycle_back_and_notify(self):
        # (argument, level now, level set, percent shown); max is 255
        for arg, cur, new, pct in (("cycle", 0, 85, 33), ("cycle", 170, 255, 100), ("cycle", 255, 0, 0),
                                   ("back", 0, 255, 100), ("back", 85, 0, 0), ("notify", 170, None, 66)):
            with self.subTest(arg=arg, cur=cur):
                self.sb.clear_calls()
                self.sb.env["XM_KBD"] = str(cur)
                r = self.sb.run("xm-kbdlight", arg)
                self.assertEqual(r.returncode, 0, r.stderr)
                sets = [c for c in self.sb.calls() if " set " in c]
                self.assertEqual(sets, [] if new is None else [f"brightnessctl -q -d asus::kbd_backlight set {new}"])
                self.assertEqual(self.popups(), [f"xm-notify -v {pct} kbdlight \U000F030C  Keyboard light {pct}%"])

    def test_no_keyboard_light(self):
        (self.sys / "class/leds/asus::kbd_backlight").rmdir()
        r = self.sb.run("xm-kbdlight", "cycle")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no keyboard backlight", r.stderr)


AMD, NVIDIA = "0000:05:00.0", "0000:01:00.0"


class Gpu(Case):
    """The bar's GPU field: AMD's load and NVIDIA's state, in a fixed width."""
    real = ("xm-gpu",)

    def gpu(self, amd=None, nv=None, nv_status="suspended"):
        """amd: its load (None: no driver); nv: its driver (None: no card)."""
        for p in sorted(self.sys.rglob("*"), reverse=True) if self.sys.exists() else ():
            p.unlink() if p.is_file() or p.is_symlink() else p.rmdir()
        devs = "bus/pci/devices"
        # the AMD card's sound part, sorted first: not a display device
        self.write(f"{devs}/0000:04:00.1/class", "0x040300")
        self.write(f"{devs}/0000:04:00.1/vendor", "0x1002")
        self.write(f"{devs}/{AMD}/class", "0x030000")
        self.write(f"{devs}/{AMD}/vendor", "0x1002")
        if amd is not None:
            self.write(f"{devs}/{AMD}/gpu_busy_percent", amd)
            self.write(f"bus/pci/drivers/amdgpu/{AMD}", "")
        if nv:
            self.write(f"{devs}/{NVIDIA}/class", "0x030200")
            self.write(f"{devs}/{NVIDIA}/vendor", "0x10de")
            self.write(f"{devs}/{NVIDIA}/power/runtime_status", nv_status)
            if nv in ("nvidia", "nouveau"):
                self.write(f"bus/pci/drivers/{nv}/{NVIDIA}", "")
            elif nv != "none":
                (self.sys / devs / NVIDIA / "driver").symlink_to(f"../../../bus/pci/drivers/{nv}")
        r = self.sb.run("xm-gpu")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")
        return r.stdout

    def test_every_state_in_one_width(self):
        out = {
            "amd 7%, nvidia asleep": self.gpu("7", "nvidia"),
            "amd 100%, nvidia awake": self.gpu("100", "nvidia", "active"),
            "no amd driver, nouveau": self.gpu(None, "nouveau"),
            "vfio": self.gpu("12", "vfio-pci"),
            "nvidia with no driver": self.gpu("0", "none"),
            "no nvidia card": self.gpu("0"),
        }
        shown = {k: visible(v) for k, v in out.items()}
        self.assertEqual(len({len(v) for v in shown.values()}), 1, shown)
        for v in out.values():   # the space before the next field: the bar has none
            self.assertTrue(v.endswith("  \n"), v)
        shown = {k: v.rstrip() for k, v in shown.items()}
        self.assertEqual(shown["amd 7%, nvidia asleep"], "AMD   7%  NV  zzz")
        self.assertEqual(shown["amd 100%, nvidia awake"], "AMD 100%  NV   on")
        self.assertIn("#76b900", out["amd 100%, nvidia awake"])   # green while awake
        self.assertEqual(shown["no amd driver, nouveau"], "AMD  off  NV nouv")
        self.assertTrue(shown["vfio"].endswith("NV vfio"))
        self.assertTrue(shown["nvidia with no driver"].endswith("NV  off"))
        self.assertTrue(shown["no nvidia card"].endswith("NV  off"), "switched off, prime-select is installed")

    def test_a_make_this_machine_lacks_is_not_shown(self):
        self.sb.env["PATH"] = str(self.sb.realbin)   # no prime-select, stub or real
        self.assertEqual(visible(self.gpu("7")).rstrip(), "AMD   7%")
        (self.sys / "bus/pci/devices" / AMD / "vendor").write_text("0x8086\n")   # Intel
        r = self.sb.run("xm-gpu")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "\n", ""))


class Temperature(Case):
    """The bar's CPU temperature: AMD's sensor or Intel's, yellow from 70 °C, red from 85 °C."""
    real = ("xm-temp",)

    def temp(self, millidegrees, sensor="k10temp"):
        self.write("class/hwmon/hwmon0/name", "acpitz")         # another sensor, first
        self.write("class/hwmon/hwmon0/temp1_input", "99000")
        self.write("class/hwmon/hwmon3/name", sensor)
        self.write("class/hwmon/hwmon3/temp1_input", millidegrees)
        return self.sb.run("xm-temp").stdout

    def test_colours_and_fixed_width(self):
        cases = {9000: ("  9°", "#bbbbbb"), 69999: (" 69°", "#bbbbbb"), 70000: (" 70°", "#f2cc60"),
                 84900: (" 84°", "#f2cc60"), 85000: (" 85°", "#ff7b72"), 100500: ("100°", "#ff7b72")}
        for t, (shown, colour) in cases.items():
            with self.subTest(t=t):
                out = self.temp(t)
                self.assertEqual(visible(out), shown)
                self.assertIn(colour, out)

    def test_intel(self):
        self.assertEqual(visible(self.temp(51000, "coretemp")), " 51°")

    def test_no_sensor(self):
        r = self.sb.run("xm-temp")
        self.assertEqual((r.returncode, r.stdout), (0, "\n"))


class ChargeLimit(Case):
    """Right click on the battery: stop at 80% or charge to 100%, saved for
    the next login."""
    real = ("xm-charge",)

    def setUp(self):
        super().setUp()
        self.file = self.write("class/power_supply/BAT0/charge_control_end_threshold", "100")
        self.saved = self.sb.home / ".local/state/xm-charge"

    def test_bar_keeps_its_width(self):
        full = self.sb.run("xm-charge", "bar").stdout
        self.file.write_text("80\n")
        limited = self.sb.run("xm-charge", "bar").stdout
        self.assertEqual(visible(limited), "/80")
        self.assertEqual(len(visible(full)), len(visible(limited)))

    def test_toggle_both_ways_and_saved(self):
        self.sb.run("xm-charge", "toggle")
        self.assertEqual(self.file.read_text().strip(), "80")
        self.assertEqual(self.saved.read_text().strip(), "80")
        self.assertIn("Charge limit 80%", self.popups()[-1])
        self.sb.run("xm-charge", "toggle")
        self.assertEqual(self.file.read_text().strip(), "100")
        self.assertEqual(self.saved.read_text().strip(), "100")
        self.assertIn("Charge to 100%", self.popups()[-1])

    def test_no_permission_says_so(self):
        self.file.chmod(0o444)
        r = self.sb.run("xm-charge", "toggle")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.file.read_text().strip(), "100")
        self.assertFalse(self.saved.exists())
        self.assertIn("Can't change the charge limit", self.popups()[-1])

    def test_login_sets_the_saved_limit(self):
        self.saved.parent.mkdir(parents=True)
        self.saved.write_text("80\n")
        self.sb.run("xm-charge", "restore")
        self.assertEqual(self.file.read_text().strip(), "80")
        self.assertFalse(self.popups())

    def test_no_battery(self):
        self.file.unlink()
        for arg, out in (("bar", "\n"), ("toggle", "")):
            r = self.sb.run("xm-charge", arg)
            self.assertEqual((r.returncode, r.stdout), (0, out))
        self.assertFalse(self.popups())


XRANDR = LOG_STUB + """case "$1" in --query)
  echo "Screen 0: minimum 320 x 200, current 2880 x 1620, maximum 16384 x 16384"
  echo "eDP-1 connected primary 2880x1620+0+0 (normal left inverted right) 309mm x 174mm"
  if [ -n "$XM_EXTERNAL" ]; then echo "HDMI-1 connected (normal left inverted right x axis y axis)"
  else echo "HDMI-1 disconnected (normal left inverted right x axis y axis)"; fi
  echo "DP-1 disconnected (normal left inverted right x axis y axis)" ;;
esac
exit 0
"""


class Display(Case):
    """Alt+Shift+D: the monitor layout menu."""
    real = ("xm-display",)

    def setUp(self):
        super().setUp()
        self.sb.stub("xrandr", XRANDR)
        self.sb.stub("xm-dmenu", DMENU)
        self.sb.stub("autorandr", LOG_STUB + '[ "$1" = --list ] && echo home\nexit 0\n')
        hook = self.sb.home / ".config/autorandr/postswitch"
        hook.parent.mkdir(parents=True)
        hook.write_text(LOG_STUB.replace('"$(basename "$0")', '"postswitch'))
        hook.chmod(0o755)
        self.sb.env["XM_EXTERNAL"] = "1"

    def pick(self, choice, **env):
        self.sb.env.update(XM_PICK=choice, **env)
        return self.sb.run("xm-display")

    def changes(self):
        return [c for c in self.sb.calls() if c.startswith(("xrandr --output", "autorandr --load", "autorandr --save"))]

    def test_menu(self):
        self.pick("")
        menu = self.menu()
        self.assertEqual(menu[0], "Laptop screen only")
        self.assertIn("External only (HDMI-1)", menu)
        self.assertIn("Extend: HDMI-1 right of laptop", menu)
        self.assertIn("Profile: home", menu)
        self.assertEqual(menu[-1], "Save current layout as a profile…")
        self.sb.env.pop("XM_EXTERNAL")
        self.pick("")
        self.assertFalse([m for m in self.menu() if "HDMI" in m])

    def test_escape_changes_nothing(self):
        self.assertEqual(self.pick("").returncode, 0)
        self.assertEqual(self.changes(), [])

    def test_layouts(self):
        for choice, cmd in (
                ("Laptop screen only", "xrandr --output eDP-1 --auto --primary --output HDMI-1 --off --output DP-1 --off"),
                ("External only", "xrandr --output HDMI-1 --auto --primary --output eDP-1 --off --output DP-1 --off"),
                ("right of", "xrandr --output eDP-1 --auto --primary --output HDMI-1 --auto --right-of eDP-1"),
                ("left of", "xrandr --output eDP-1 --auto --primary --output HDMI-1 --auto --left-of eDP-1"),
                ("above", "xrandr --output eDP-1 --auto --primary --output HDMI-1 --auto --above eDP-1")):
            with self.subTest(choice=choice):
                self.sb.clear_calls()
                self.assertEqual(self.pick(choice).returncode, 0)
                self.assertEqual(self.changes(), [cmd])
                # with the entry, for its pop-up
                hook = wait_for(lambda: [c for c in self.sb.calls() if c.startswith("postswitch")],
                                what="the postswitch hook")
                self.assertIn(choice, hook[0])

    def test_mirror_and_profiles_leave_postswitch_to_autorandr(self):
        # it ran twice for Mirror: two bar restarts racing
        for choice, cmd in (("Mirror", "autorandr --load common"), ("Profile: home", "autorandr --load home")):
            with self.subTest(choice=choice):
                self.sb.clear_calls()
                self.pick(choice)
                self.assertEqual(self.changes(), [cmd])
                time.sleep(0.3)
                self.assertNotIn("postswitch", " ".join(self.sb.calls()))


    def test_save_a_profile(self):
        self.pick("Save current", XM_NAME="desk")
        self.assertEqual(self.changes(), ["autorandr --save desk --force"])
        self.assertIn("Saved display profile", self.popups()[-1])

    def test_a_name_with_spaces_is_refused(self):
        r = self.pick("Save current", XM_NAME="my desk")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.changes(), [])
        self.assertIn("Use letters, digits", self.popups()[-1])


PLUGGED = LOG_STUB + """case "$1" in --query)
  echo "Screen 0: minimum 320 x 200, current 2880 x 1620, maximum 16384 x 16384"
  for o in DP-1 HDMI-1 eDP-1; do
    case " $(cat "$XM_TEST_LOG.monitors") " in
      *" $o "*) echo "$o connected 1920x1080+0+0 (normal left inverted right) 309mm x 174mm" ;;
      *) echo "$o disconnected 1920x1080+1920+0 (normal left inverted right x axis y axis)" ;;
    esac
  done ;;
esac
exit 0
"""


class Plugged(Case):
    """xm-display plugged (xm-xwatch, when X says a monitor came or went):
    without a saved profile autorandr does nothing. Pulled out after
    "External only", the laptop's own screen stayed dark."""
    real = ("xm-display",)

    def setUp(self):
        super().setUp()
        self.sb.stub("xrandr", PLUGGED)
        self.sb.stub("autorandr", LOG_STUB + '[ "$1" = --detected ] && printf "%s" "$XM_PROFILE"\nexit 0\n')
        hook = self.sb.home / ".config/autorandr/postswitch"
        hook.parent.mkdir(parents=True)
        hook.write_text(LOG_STUB.replace('"$(basename "$0")', '"postswitch'))
        hook.chmod(0o755)
        self.sb.env["XM_DISPLAY_SETTLE"] = "0"

    def connected(self, monitors):
        """The layout changes made once these are what is connected."""
        Path(f"{self.sb.log}.monitors").write_text(monitors)
        self.sb.clear_calls()
        r = self.sb.run("xm-display", "plugged")
        self.assertEqual(r.returncode, 0, r.stderr)
        changes = [c for c in self.sb.calls() if c.startswith("xrandr --output")]
        if changes:   # the wallpaper, the bar and the pop-up follow
            wait_for(lambda: any(c.startswith("postswitch") for c in self.sb.calls()), what="postswitch")
        return changes

    def test_in_it_extends_out_the_laptop_is_back(self):
        self.assertEqual(self.connected("eDP-1"), [], "at login nothing was plugged")
        self.assertEqual(self.connected("eDP-1 HDMI-1"),
                         ["xrandr --output eDP-1 --auto --primary --output HDMI-1 --auto --right-of eDP-1 "
                          "--output DP-1 --off"])
        self.assertIn("postswitch Extended: HDMI-1 + eDP-1", self.sb.calls())
        self.assertEqual(self.connected("eDP-1"),
                         ["xrandr --output eDP-1 --auto --primary --output DP-1 --off --output HDMI-1 --off"])
        self.assertIn("postswitch Only eDP-1", self.sb.calls())

    def test_the_same_monitors_change_nothing(self):
        """Waking up, or a layout just picked in the menu (X reports that
        too): "External only" must stay."""
        self.connected("eDP-1 HDMI-1")
        self.assertEqual(self.connected("eDP-1 HDMI-1"), [])

    def test_a_saved_profile_is_autorandrs(self):
        self.connected("eDP-1")
        self.sb.env["XM_PROFILE"] = "desk"
        self.assertEqual(self.connected("eDP-1 HDMI-1"), [])
        self.sb.env["XM_PROFILE"] = ""
        self.assertEqual(len(self.connected("eDP-1")), 1, "it missed the profile's monitors going")

    def test_nothing_connected_leaves_the_screen_alone(self):
        self.connected("eDP-1")
        self.assertEqual(self.connected(""), [])


class Postswitch(Case):
    """After every layout change: a pop-up saying which (the rule: every
    change pops up), then the wallpaper, night light, tray and bar."""

    def switch(self, *args, profile=None):
        if profile:
            self.sb.env["AUTORANDR_CURRENT_PROFILE"] = profile
        self.sb.run(Path(__file__).resolve().parent.parent / "config/autorandr/postswitch", *args)
        return self.popups()

    def test_from_the_menu(self):
        (p,) = self.switch("Laptop screen only")
        self.assertIn("Display layout Laptop screen only", p)
        self.assertIn("xm-wallpaper restore", self.sb.calls())
        self.assertIn("xmonad --restart", self.sb.calls())

    def test_autorandr_on_plug_in(self):
        (p,) = self.switch(profile="home")
        self.assertIn("Profile: home", p)

    def test_mirror(self):
        (p,) = self.switch(profile="common")
        self.assertIn("Mirror", p)


class Screenshot(Case):
    """Print, Shift+Print, Ctrl+Print: saved in ~/Pictures/Screenshots and copied."""
    real = ("xm-screenshot",)

    def test_modes(self):
        folder = self.sb.home / "Pictures/Screenshots"
        for mode in ("gui", "full", "screen"):
            with self.subTest(mode=mode):
                self.sb.clear_calls()
                self.assertEqual(self.sb.run("xm-screenshot", mode).returncode, 0)
                self.assertEqual(self.sb.calls(), [f"flameshot {mode} -c -p {folder}"])
        self.assertTrue(folder.is_dir())

    def test_unknown_mode(self):
        self.assertEqual(self.sb.run("xm-screenshot", "window").returncode, 2)
        self.assertEqual(self.sb.calls(), [])


def disk(name, tran, model, parts):
    return {"name": name, "tran": tran, "fstype": None, "label": None, "mountpoint": None,
            "size": "58.6G", "model": model, "children": parts}


def part(name, fstype="exfat", label=None, mountpoint=None, size="58.6G"):
    return {"name": name, "tran": None, "fstype": fstype, "label": label,
            "mountpoint": mountpoint, "size": size, "model": None}


NVME = disk("/dev/nvme0n1", "nvme", "SAMSUNG", [part("/dev/nvme0n1p2", "ext4", mountpoint="/")])
STICK = disk("/dev/sda", "usb", "SanDisk 3.2Gen1  ",
             [part("/dev/sda1", label="STICK", mountpoint="/media/l/STICK")])
CARD = disk("/dev/sdb", "usb", "Card Reader", [part("/dev/sdb1", "vfat", size="29.7G")])

UDISKSCTL = LOG_STUB + """if [ "$1" = unmount ] && [ -n "$XM_BUSY" ]; then
  echo "Error unmounting /dev/sda1: target is busy" >&2; exit 1
fi
exit 0
"""


class UsbDrives(Case):
    """The bar's USB icon (only while a drive is in) and its click menu."""
    real = ("xm-usb", "xm-usb-menu")

    def setUp(self):
        super().setUp()
        self.json = self.sb.root / "lsblk.json"
        self.sb.stub("lsblk", LOG_STUB + f'cat "{self.json}"\n')
        self.sb.stub("xm-dmenu", DMENU)
        self.sb.stub("udisksctl", UDISKSCTL)

    def drives(self, *disks):
        self.json.write_text(json.dumps({"blockdevices": [NVME, *disks]}))

    def test_an_empty_card_reader_shows_nothing(self):
        # a USB disk with no filesystem (no card in, a blank disk): the icon
        # stayed, and its menu had nothing to act on
        empty = {"name": "/dev/sdc", "tran": "usb", "fstype": None, "size": "0B", "model": "Reader"}
        self.drives(empty)
        self.assertEqual(visible(self.sb.run("xm-usb-menu", "bar").stdout), "")
        self.drives(STICK, empty)
        self.assertEqual(visible(self.sb.run("xm-usb-menu", "bar").stdout), "\U000F129E  ")

    def test_bar(self):
        for disks, shown in (((), ""), ((STICK,), "\U000F129E  "), ((STICK, CARD), "\U000F129E 2  ")):
            with self.subTest(drives=len(disks)):
                self.drives(*disks)
                self.assertEqual(visible(self.sb.run("xm-usb-menu", "bar").stdout), shown)

    def test_menu_lists_only_usb_drives(self):
        self.drives(STICK, CARD)
        self.sb.run("xm-usb", "menu")
        self.assertEqual(self.menu(), ["\U000F0770  Open STICK (58.6G)", "\U000F01EA  Eject SanDisk 3.2Gen1",
                                       "\U000F0553  Mount Card Reader (29.7G)", "\U000F01EA  Eject Card Reader"])
        self.assertFalse([c for c in self.sb.calls() if c.startswith(("udisksctl", "nautilus"))])

    def test_open(self):
        self.drives(STICK)
        self.sb.env["XM_PICK"] = "Open STICK"
        self.sb.run("xm-usb", "menu")
        wait_for(lambda: "nautilus /media/l/STICK" in self.sb.calls(), what="nautilus")

    def test_mount(self):
        self.drives(CARD)
        self.sb.env["XM_PICK"] = "Mount"
        self.sb.run("xm-usb", "menu")
        self.assertIn("udisksctl mount --no-user-interaction -b /dev/sdb1", self.sb.calls())

    def test_eject_unmounts_then_powers_off(self):
        self.drives(STICK)
        self.sb.env["XM_PICK"] = "Eject"
        self.sb.run("xm-usb", "menu")
        calls = [c for c in self.sb.calls() if c.startswith("udisksctl")]
        self.assertEqual(calls, ["udisksctl unmount --no-user-interaction -b /dev/sda1",
                                 "udisksctl power-off --no-user-interaction -b /dev/sda"])
        self.assertIn("Safe to unplug", self.popups()[-1])

    def test_eject_while_in_use(self):
        self.drives(STICK)
        self.sb.env.update(XM_PICK="Eject", XM_BUSY="1")
        self.sb.run("xm-usb", "menu")
        self.assertFalse([c for c in self.sb.calls() if "power-off" in c])
        self.assertIn("still in use", self.log())

    def test_no_drive(self):
        self.drives()
        self.sb.run("xm-usb", "menu")
        self.assertIn("No USB drive", self.popups()[-1])
        self.assertFalse([c for c in self.sb.calls() if c.startswith("xm-dmenu")])


class Calendar(Case):
    """A click on the clock: this month; scrolling: the months around it."""
    real = ("xm-calendar",)

    def show(self, *args):
        self.sb.clear_calls()
        r = self.sb.run("xm-calendar", *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.popups()), 1)
        return self.log()

    def title(self, offset):
        today = datetime.date.today()
        year, month = divmod(today.year * 12 + today.month - 1 + offset, 12)
        return datetime.date(year, month + 1, 1).strftime("%B %Y")

    def test_click_and_scroll(self):
        today = datetime.date.today()
        log = self.show()
        self.assertIn(f"calendar \U000F00ED  {self.title(0)}", log)
        self.assertIn(f"<b>{today.day:2d}</b>", log)            # today highlighted
        self.assertIn("Mo Tu We Th Fr", log)
        # forward past December, back past January
        for args, offset in ((["next"], 1), (["next"], 2), (["prev"], 1), (["prev"], 0),
                             (["prev"], -1), *[(["prev"], -k) for k in range(2, 13)]):
            with self.subTest(offset=offset):
                log = self.show(*args)
                self.assertIn(self.title(offset), log)
                self.assertEqual("<b>" in log, offset == 0)
        self.assertIn(self.title(0), self.show())               # a click: this month again

    def test_weeks_start_on_monday_weekends_in_red(self):
        today = datetime.date.today()
        log = self.show()
        weeks = calendar.Calendar(calendar.MONDAY).monthdayscalendar(today.year, today.month)
        weekend = {d for w in weeks for d in w[5:] if d and d != today.day}
        red = {int(d) for d in re.findall(r'<span foreground="#ff7b72">([ \d]\d)</span>', log)}
        self.assertEqual(red, weekend)
        shown = [visible(line) for line in log.splitlines()[1:] if not line.startswith("xm-")]
        self.assertEqual(shown, [" ".join(f"{d:2d}" if d else "  " for d in w) for w in weeks])


# xm-events' listeners: pactl follows a file the test appends events to,
# wpctl answers from files, bluetoothctl lists connected devices from a file
EV_PACTL = LOG_STUB + '[ "$1" = subscribe ] && exec tail -n +1 -f "$XM_TEST_LOG.pactl"\nexit 0\n'
EV_WPCTL = LOG_STUB + """case "$*" in
  *SOURCE*) cat "$XM_TEST_LOG.mic" ;;
  *) cat "$XM_TEST_LOG.sink" ;;
esac
"""
EV_NMCLI = LOG_STUB + 'case "$*" in monitor) exec sleep 1000 ;; esac\nexit 0\n'
EV_BLUETOOTHCTL = LOG_STUB + 'case "$*" in "devices Connected") cat "$XM_TEST_LOG.bt" 2>/dev/null ;; esac\nexit 0\n'
# gdbus monitor: BlueZ's and dunst's signals, one line each, from files
EV_GDBUS = LOG_STUB + """case "$*" in
  *org.bluez*) exec tail -n +1 -f "$XM_TEST_LOG.bluez" ;;
  *Notifications*) exec tail -n +1 -f "$XM_TEST_LOG.dunst" ;;
esac
exit 0
"""
BT_SIGNAL = ("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF: org.freedesktop.DBus.Properties.PropertiesChanged "
             "('org.bluez.Device1', {'Connected': <%s>}, @as [])")


class Events(Case):
    """xm-events, the listener for changes made elsewhere, on a fake /sys
    with quick ticks: what it shows for each change, and when it stays quiet."""
    real = ("xm-events",)

    def setUp(self):
        super().setUp()
        self.write("class/backlight/amdgpu_bl1/brightness", 100)
        self.write("class/leds/asus::kbd_backlight/brightness", 1)
        self.write("class/power_supply/BAT0/capacity", 80)
        self.ac = self.write("class/power_supply/AC0/online", 1)
        self.write("class/hwmon/hwmon3/name", "k10temp")
        self.write("class/hwmon/hwmon3/temp1_input", 50000)
        self.write("class/rfkill/rfkill0/type", "bluetooth")
        self.write("class/rfkill/rfkill0/soft", 0)
        self.write("class/rfkill/rfkill0/hard", 0)
        self.write("firmware/acpi/platform_profile", "balanced")
        self.sb.env["XM_EVENTS_TICK"] = "0.04"
        self.sb.env["XM_EVENTS_SETTLE"] = "0"
        self.sb.stub("pactl", EV_PACTL)
        self.sb.stub("wpctl", EV_WPCTL)
        self.sb.stub("nmcli", EV_NMCLI)
        self.sb.stub("bluetoothctl", EV_BLUETOOTHCTL)
        self.sb.stub("gdbus", EV_GDBUS)
        self.file("pactl", "")
        self.file("bluez", "")
        self.file("dunst", "")
        self.file("sink", "Volume: 0.40")
        self.file("mic", "Volume: 1.00")

    def file(self, name, text):
        Path(f"{self.sb.log}.{name}").write_text(text + "\n" if text else "")

    def signal(self, name, line):
        with open(f"{self.sb.log}.{name}", "a") as f:
            f.write(line + "\n")

    def nvidia(self, status):
        self.write("bus/pci/devices/0000:01:00.0/vendor", "0x10de")
        self.write("bus/pci/devices/0000:01:00.0/class", "0x030200")
        return self.write("bus/pci/devices/0000:01:00.0/power/runtime_status", status)

    def start(self):
        proc = self.sb.popen("xm-events", start_new_session=True)

        def stop():
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            proc.wait(5)
        self.addCleanup(stop)
        time.sleep(0.6)   # past reading the first values
        self.assertIsNone(proc.poll(), "xm-events stopped")
        return proc

    def wait_call(self, text, what=None):
        return wait_for(lambda: any(text in c for c in self.sb.calls()), what=what or text)

    def calls_with(self, text):
        return [c for c in self.sb.calls() if text in c]

    def test_quiet_while_the_login_settles(self):
        """PipeWire put the volume back 3 s after login, and that blinked a
        pop-up, twice. Quiet at first, the bar still told; then as always."""
        self.sb.env["XM_EVENTS_SETTLE"] = "3"
        self.start()
        change = "Event 'change' on sink #1"
        self.file("sink", "Volume: 0.33")
        self.signal("pactl", change)
        self.file("mic", "Volume: 1.00 [MUTED]")
        self.signal("pactl", "Event 'change' on source #2")
        self.file("bt", "Device AA:BB:CC:DD:EE:FF Headset")
        self.signal("bluez", BT_SIGNAL % "true")
        self.write("class/backlight/amdgpu_bl1/brightness", 120)
        self.wait_call("xm-bt refresh")
        time.sleep(0.5)
        self.assertGreaterEqual(len(self.calls_with("xm-volume refresh")), 3, "the bar wasn't told")
        shown = [c for c in self.sb.calls() if "notify" in c]
        self.assertEqual(shown, [], "a pop-up at login")
        time.sleep(3)
        self.file("sink", "Volume: 0.50")
        self.signal("pactl", change)
        self.wait_call("xm-volume notify")

    def test_charger_out_and_in(self):
        self.start()
        self.ac.write_text("0\n")
        self.wait_call("xm-power charger off")
        self.assertEqual(self.calls_with("xm-power charger on"), [])
        self.ac.write_text("1\n")
        self.wait_call("xm-power charger on")

    def test_charger_pulled_out_while_the_laptop_was_off(self):
        """The profile daemon brings the last profile back at boot: balanced,
        on battery. The charger's last state is kept over a reboot."""
        kept = self.sb.home / ".local/state/xm-charger"
        kept.parent.mkdir(parents=True)
        kept.write_text("1\n")
        self.ac.write_text("0\n")
        self.start()
        self.wait_call("xm-power charger off")
        self.assertEqual(kept.read_text(), "0\n")
        time.sleep(0.3)
        self.assertEqual(len(self.calls_with("xm-power charger")), 1)

    def test_same_charger_state_at_login_keeps_the_profile_you_picked(self):
        kept = self.sb.home / ".local/state/xm-charger"
        kept.parent.mkdir(parents=True)
        for state in "0", "1":
            with self.subTest(online=state):
                self.sb.clear_calls()
                kept.write_text(state + "\n")
                self.ac.write_text(state + "\n")
                proc = self.start()
                time.sleep(0.3)
                self.assertEqual(self.calls_with("xm-power charger"), [])
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(5)

    def test_battery_low_then_critical_once_each(self):
        self.ac.write_text("0\n")
        self.start()
        self.write("class/power_supply/BAT0/capacity", 14)
        self.wait_call("Battery low")
        self.write("class/power_supply/BAT0/capacity", 4)
        self.wait_call("Battery critical")
        time.sleep(0.6)
        self.assertEqual(len(self.calls_with("Battery low")), 1)
        self.assertEqual(len(self.calls_with("Battery critical")), 1)
        self.assertTrue(any("-u critical" in c for c in self.calls_with("Battery critical")))

    def test_almost_empty_starts_the_countdown_once(self):
        self.ac.write_text("0\n")
        self.start()
        self.write("class/power_supply/BAT0/capacity", 3)
        self.wait_call("Battery critical")
        self.assertEqual(self.calls_with("last-minute"), [])
        self.write("class/power_supply/BAT0/capacity", 2)
        self.wait_call("xm-battery last-minute")
        self.write("class/power_supply/BAT0/capacity", 1)
        time.sleep(0.6)
        self.assertEqual(len(self.calls_with("last-minute")), 1)
        # called off, then unplugged again: it counts anew
        self.ac.write_text("1\n")
        self.wait_call("xm-power charger on")
        self.ac.write_text("0\n")
        wait_for(lambda: len(self.calls_with("last-minute")) == 2, what="a second countdown")

    def test_no_battery_warning_while_charging(self):
        self.start()
        self.write("class/power_supply/BAT0/capacity", 2)
        time.sleep(0.8)
        self.assertEqual(self.calls_with("Battery"), [])

    def test_brightness_and_keyboard_light(self):
        self.start()
        self.write("class/backlight/amdgpu_bl1/brightness", 120)
        self.wait_call("xm-brightness notify")
        self.write("class/leds/asus::kbd_backlight/brightness", 2)
        self.wait_call("xm-kbdlight notify")

    def test_no_brightness_popups_while_dim_fades(self):
        (self.sb.run_dir / "xm-dim.quiet").touch()
        self.start()
        self.write("class/backlight/amdgpu_bl1/brightness", 20)
        time.sleep(0.5)
        self.assertEqual(self.calls_with("xm-brightness"), [])

    def test_runs_without_an_nvidia_card(self):
        # no card on the PCI bus: the loop died on its first check (set -u)
        self.start()
        time.sleep(0.5)   # past a few 5-tick checks
        self.write("class/backlight/amdgpu_bl1/brightness", 70)
        self.wait_call("xm-brightness notify", "the loop still running")

    def test_nvidia_awake_on_battery_warns_once(self):
        nv = self.nvidia("suspended")
        self.ac.write_text("0\n")
        self.start()
        nv.write_text("active\n")
        wait_for(lambda: self.calls_with("NVIDIA card awake"), timeout=8, what="the NVIDIA warning")
        time.sleep(0.5)
        self.assertEqual(len(self.calls_with("NVIDIA card awake")), 1)

    def test_cpu_hot(self):
        self.start()
        self.write("class/hwmon/hwmon3/temp1_input", 91000)
        self.wait_call("CPU at 91")

    def test_bluetooth_device_connects_and_goes(self):
        self.start()
        self.file("bt", "Device AA:BB:CC:DD:EE:FF My Headset")
        self.signal("bluez", BT_SIGNAL % "true")
        self.wait_call("Connected My Headset")
        self.assertIn("xm-bt refresh", self.sb.calls())
        self.file("bt", "")
        self.signal("bluez", BT_SIGNAL % "false")
        self.wait_call("Disconnected My Headset")

    def test_bluetooth_asked_only_when_bluez_says_so(self):
        """bluetoothctl every 5 s was half of this listener's CPU: now only
        on a device's Connected changing (not its signal strength)."""
        self.start()
        self.sb.clear_calls()
        self.signal("bluez", "/org/bluez/hci0/dev_AA: org.freedesktop.DBus.Properties.PropertiesChanged "
                             "('org.bluez.Device1', {'RSSI': <int16 -60>}, @as [])")
        time.sleep(0.6)   # many 5-tick checks
        self.assertEqual(self.calls_with("bluetoothctl"), [])
        self.signal("bluez", BT_SIGNAL % "true")
        self.wait_call("bluetoothctl devices Connected")

    def test_do_not_disturb_bell_follows_dunst(self):
        """The lock screen pauses dunst too: the bar's bell follows dunst's
        own signal, and its start."""
        self.start()
        self.sb.clear_calls()
        self.signal("dunst", "/org/freedesktop/Notifications: org.freedesktop.DBus.Properties.PropertiesChanged "
                              "('org.dunstproject.cmd0', {'displayedLength': <uint32 1>}, @as [])")
        time.sleep(0.3)
        self.assertEqual(self.calls_with("xm-dnd"), [], "a pop-up shown isn't a pause change")
        self.signal("dunst", "/org/freedesktop/Notifications: org.freedesktop.DBus.Properties.PropertiesChanged "
                              "('org.dunstproject.cmd0', {'paused': <true>, 'pauseLevel': <uint32 100>}, @as [])")
        self.wait_call("xm-dnd refresh")
        self.signal("dunst", "The name org.freedesktop.Notifications is owned by :1.42")
        wait_for(lambda: len(self.calls_with("xm-dnd refresh")) == 2, what="refresh after dunst restarted")

    def test_bar_fields_put_up_at_start(self):
        self.start()
        self.wait_call("xm-power refresh")
        self.wait_call("xm-volume refresh")

    def test_signal_listeners_stop_with_it(self):
        """gdbus monitor waits for its next signal: BlueZ's could be hours
        away, and it outlived a stopped xm-events (past a log out)."""
        proc = self.start()
        self.signal("bluez", BT_SIGNAL % "false")
        log = str(self.sb.log)
        tails = lambda: subprocess.run(["pgrep", "-f", f"tail -n \\+1 -f {log}.(bluez|dunst)"],
                                       capture_output=True, text=True).stdout.split()
        wait_for(lambda: len(tails()) == 2, what="both listeners")
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(5)
        wait_for(lambda: tails() == [], what="the listeners gone")

    def test_bluetooth_switched_off_and_on_elsewhere(self):
        self.start()
        self.write("class/rfkill/rfkill0/soft", 1)
        self.wait_call("xm-bt notify off")
        self.write("class/rfkill/rfkill0/soft", 0)
        self.wait_call("xm-bt notify on")

    def test_power_profile_changed_elsewhere(self):
        self.start()
        self.write("firmware/acpi/platform_profile", "quiet")
        self.wait_call("xm-power notify")   # the pop-up, and the bar's icon

    def test_charger_change_has_one_popup_not_two(self):
        self.start()
        self.ac.write_text("0\n")
        self.write("firmware/acpi/platform_profile", "quiet")   # what the charger's profile does
        self.wait_call("xm-power charger off")
        time.sleep(0.5)
        self.assertEqual(self.calls_with("xm-power notify"), [])

    def test_microphone_muted_elsewhere(self):
        self.start()
        self.file("mic", "Volume: 1.00 [MUTED]")
        with open(f"{self.sb.log}.pactl", "a") as f:
            f.write("Event 'change' on source #52\n")
        self.wait_call("xm-volume micnotify")
        self.assertEqual(self.calls_with("xm-volume notify"), [], "the volume didn't change")

    def test_volume_changed_elsewhere(self):
        self.start()
        self.file("sink", "Volume: 0.55")
        with open(f"{self.sb.log}.pactl", "a") as f:
            f.write("Event 'change' on sink #51\n")
        self.wait_call("xm-volume notify")
        self.assertEqual(self.calls_with("micnotify"), [])

    def test_a_stopped_copy_leaves_the_lock_free(self):
        """Its listeners (pactl here) outlived it and kept the lock: a copy
        started again quit at once, silently."""
        first = self.start()
        os.kill(first.pid, signal.SIGTERM)   # the main process only, as pkill does
        first.wait(5)
        self.start()   # asserts it is still running


if __name__ == "__main__":
    unittest.main()
