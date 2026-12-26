"""Wi-Fi and Bluetooth: the click menus, the headset's battery warnings
(nmcli, bluetoothctl and dmenu stubbed) and the Wi-Fi password agent, on a
private D-Bus with a stand-in for NetworkManager."""
import os
import subprocess
import time
import unittest
import warnings

from gi.repository import Gio, GLib

from test_hardware import DMENU, Case
from xmtest import LOG_STUB, wait_for

# saved: Home, "Cafe: guests" and Broken (which won't connect); -e no: names
# as they are, else ":" comes as "\:", as the real one does
NMCLI = LOG_STUB + r"""case "$*" in
  *"dev wifi list"*) printf '%s\n' '*:80:WPA2:Home' ' :60:WPA2:Cafe\: guests' ' :50::Open' ' :40:WPA2:Locked' \
      ' :30:WPA2:Broken' ' :20:WPA2:Home' ' :10:WPA2:' ;;
  "-e no "*"NAME connection show") printf '%s\n' Home 'Cafe: guests' Broken ;;
  *"NAME connection show") printf '%s\n' Home 'Cafe\: guests' Broken ;;
  "connection up id Broken") exit 4 ;;
  "dev wifi connect Locked") exit 4 ;;
  "radio wifi") echo enabled ;;
esac
exit 0
"""


class WifiMenu(Case):
    real = ("xm-wifi",)

    def setUp(self):
        super().setUp()
        self.sb.stub("nmcli", NMCLI)
        self.sb.stub("xm-dmenu", DMENU)

    def pick(self, choice):
        self.sb.clear_calls()
        self.sb.env["XM_PICK"] = choice
        r = self.sb.run("xm-wifi", "menu")
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.sb.calls()

    def test_lists_each_network_once_the_one_in_use_marked(self):
        self.pick("")
        menu = self.menu()
        self.assertEqual(len([m for m in menu if " Home " in m]), 1, menu)
        self.assertTrue(menu[0].startswith("* Home"), menu)
        self.assertIn("80%", menu[0])
        self.assertTrue(any("Cafe: guests" in m for m in menu), menu)
        self.assertIn("\U000F033E", menu[1])       # locked
        self.assertNotIn("\U000F033E", next(m for m in menu if "Open " in m))
        self.assertEqual(len(menu), 5 + 2, "the nameless one listed")   # + on/off, nmtui

    def test_escape_connects_to_nothing(self):
        self.assertFalse([c for c in self.pick("") if "connect" in c])
        self.assertFalse(self.popups())

    def test_a_saved_network_connects(self):
        self.assertIn("nmcli connection up id Home", self.pick("Home"))
        self.assertEqual(len(self.popups()), 1)
        self.assertIn("Connecting… Home", self.popups()[0])

    def test_a_saved_network_with_a_colon_in_its_name(self):
        """nmcli writes it "Cafe\\: guests": it was never found among the
        saved ones, and was set up as a new one each time."""
        calls = self.pick("Cafe: guests")
        self.assertIn("nmcli connection up id Cafe: guests", calls)
        self.assertFalse([c for c in calls if "dev wifi connect" in c])

    def test_a_saved_one_that_fails_says_so(self):
        self.pick("Broken")
        self.assertIn("-u critical network", self.popups()[-1])
        self.assertIn("Could not connect Broken", self.popups()[-1])

    def test_a_new_one_open_connects_locked_asks_for_the_password(self):
        calls = self.pick("Open ")
        self.assertIn("nmcli dev wifi connect Open", calls)
        self.assertFalse([c for c in calls if c.startswith("terminator")])
        self.assertIn("terminator -x nmtui-connect Locked", self.pick("Locked"))

    def test_the_two_entries_below(self):
        self.assertIn("nmcli radio wifi off", self.pick("Turn Wi-Fi on/off"))
        self.assertIn("terminator -x nmtui", self.pick("Open nmtui"))


BLUETOOTHCTL = LOG_STUB + r"""case "$*" in
  show) echo "Powered: ${XM_BT_POWER:-yes}" ;;
  "devices Connected") [ -n "$XM_BT_GONE" ] || echo "Device AA:AA:AA:AA:AA:AA My Headset" ;;
  "devices Paired") printf '%s\n' "Device AA:AA:AA:AA:AA:AA My Headset" "Device BB:BB:BB:BB:BB:BB Mouse" "Device CC:CC:CC:CC:CC:CC Broken" ;;
  info*) [ -n "$XM_BT_BATT" ] && echo "	Battery Percentage: 0x0f ($XM_BT_BATT)" ;;
  "connect CC"*) exit 1 ;;
esac
exit 0
"""


class BluetoothMenu(Case):
    real = ("xm-bt",)

    def setUp(self):
        super().setUp()
        self.sb.stub("bluetoothctl", BLUETOOTHCTL)
        self.sb.stub("xm-dmenu", DMENU)

    def pick(self, choice, **env):
        self.sb.clear_calls()
        self.sb.env.update(XM_PICK=choice, **env)
        r = self.sb.run("xm-bt", "menu")
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.sb.calls()

    def test_no_bluetooth_in_the_machine_never_waits(self):
        """bluetoothctl waits for its service for good there: the whole bar
        stayed empty (seen in a virtual machine)."""
        (self.sb.root / "sys/class/bluetooth").rmdir()
        self.sb.stub("bluetoothctl", LOG_STUB + "sleep 60\n")
        r = self.sb.run("xm-bt", "bar", timeout=5)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("\U000F00B2", r.stdout)   # the "off" icon
        self.sb.run("xm-bt", "toggle", timeout=5)
        self.assertIn("could not turn on", " ".join(self.popups()))
        self.assertNotIn("bluetoothctl", " ".join(self.sb.calls()))

    def test_a_service_that_hangs_is_given_3_s(self):
        self.sb.stub("bluetoothctl", LOG_STUB + "sleep 60\n")
        self.assertIn("\U000F00B2", self.sb.run("xm-bt", "bar", timeout=8).stdout)

    def test_marks_the_connected_one(self):
        self.pick("")
        self.assertEqual(self.menu()[:3], ["● My Headset", "○ Mouse", "○ Broken"])
        self.assertFalse(self.popups())

    def test_connects_and_disconnects(self):
        self.assertIn("bluetoothctl disconnect AA:AA:AA:AA:AA:AA", self.pick("My Headset"))
        self.assertIn("Disconnected My Headset", self.popups()[-1])
        self.assertIn("bluetoothctl connect BB:BB:BB:BB:BB:BB", self.pick("Mouse"))
        self.assertIn("Connecting… Mouse", self.popups()[-1])

    def test_a_device_that_does_not_answer_says_so(self):
        self.pick("Broken")
        self.assertIn("Could not connect Broken", self.popups()[-1])
        self.assertIn("-u critical", self.popups()[-1])

    def test_power_and_pairing(self):
        self.assertIn("bluetoothctl power off", self.pick("Turn Bluetooth off"))
        self.assertIn("terminator -x bluetoothctl", self.pick("Pair a new device"))
        self.assertIn("bluetoothctl power on", self.pick("Turn Bluetooth on", XM_BT_POWER="no"))


class HeadsetBattery(Case):
    """A pop-up at 15%, a critical one at 5%, once each until it is charged
    or gone; the bar works the level out every 30 s."""
    real = ("xm-bt",)

    def setUp(self):
        super().setUp()
        self.sb.stub("bluetoothctl", BLUETOOTHCTL)

    def at(self, level, gone=""):
        self.sb.clear_calls()
        self.sb.env.update(XM_BT_BATT=str(level), XM_BT_GONE=gone)
        r = self.sb.run("xm-bt", "refresh")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        return self.popups()

    def test_once_at_each_level(self):
        self.assertEqual(self.at(40), [])
        (low,) = self.at(15)
        self.assertIn("Headset battery low My Headset: 15%", low)
        self.assertEqual(self.at(14), [])
        (critical,) = self.at(5)
        self.assertIn("-u critical", critical)
        self.assertIn("Headset battery critical My Headset: 5%", critical)
        self.assertEqual(self.at(4), [])
        self.assertEqual(self.at(15), [], "charging, not low again")
        self.assertEqual(self.at(60), [])
        self.assertEqual(len(self.at(12)), 1, "charged since: warns again")

    def test_already_critical_warns_once(self):
        self.assertEqual(len(self.at(3)), 1)
        self.assertEqual(self.at(3), [])

    def test_reconnected_it_warns_again(self):
        self.assertEqual(len(self.at(10)), 1)
        self.assertEqual(self.at("", gone="1"), [])
        self.assertEqual(len(self.at(10)), 1)

    def test_a_device_without_a_level(self):
        self.assertEqual(self.at(""), [])


NM_XML = """<node><interface name="org.freedesktop.NetworkManager.AgentManager">
  <method name="Register"><arg name="identifier" type="s" direction="in"/></method></interface></node>"""
AGENT = "/org/freedesktop/NetworkManager/SecretAgent"
IFACE = "org.freedesktop.NetworkManager.SecretAgent"


class WifiAgent(Case):
    """xm-wifi-agent, as NetworkManager talks to it. The password box
    (zenity) is a stub that answers, cancels or waits."""
    real = ("xm-wifi-agent",)

    def setUp(self):
        super().setUp()
        address = f"unix:path={self.sb.root}/bus"
        self.bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", f"--address={address}"],
                                    stderr=subprocess.DEVNULL)
        self.addCleanup(self.bus.wait, 5)
        self.addCleanup(self.bus.terminate)
        wait_for((self.sb.root / "bus").exists, what="the bus")
        self.sb.env["DBUS_SYSTEM_BUS_ADDRESS"] = address
        self.nm = Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
        self.nm.set_exit_on_close(False)
        self.agents = []

        def register(_c, sender, _p, _i, _m, args, invocation):
            self.agents.append((sender, args.unpack()[0]))
            invocation.return_value(None)
        self.nm.register_object_with_closures2(
            "/org/freedesktop/NetworkManager/AgentManager",
            Gio.DBusNodeInfo.new_for_xml(NM_XML).interfaces[0], register, None, None)
        self.name("RequestName", "(su)", ("org.freedesktop.NetworkManager", 0))
        self.zenity("echo 'pass word'")
        self.agent = self.sb.popen("xm-wifi-agent")
        self.addCleanup(self.agent.wait, 5)
        self.addCleanup(self.agent.terminate)
        self.wait(lambda: self.agents, "the agent to register")

    def name(self, method, kind, args):
        self.nm.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", method,
                          GLib.Variant(kind, args), None, 0, 5000, None)

    def zenity(self, body):
        self.sb.stub("zenity", LOG_STUB + body + "\n")

    def wait(self, fn, what):
        def look():
            with warnings.catch_warnings():   # PyGObject's own, on every call
                warnings.simplefilter("ignore", DeprecationWarning)
                while GLib.MainContext.default().iteration(False):
                    pass
            return fn()
        return wait_for(look, 5, 0.01, what)

    def call(self, method, kind, *args):
        """Sends the call; the list returned gets its answer or error."""
        out = []

        def done(conn, result):
            try:
                out.append(conn.call_finish(result).unpack())
            except GLib.Error as e:
                out.append(Gio.DBusError.get_remote_error(e))
        self.nm.call(self.agents[-1][0], AGENT, IFACE, method, GLib.Variant(kind, args), None, 0, 8000, None, done)
        return out

    def ask(self, mgmt="wpa-psk", setting="802-11-wireless-security", flags=1):
        conn = {"connection": {"id": GLib.Variant("s", "saved name")},
                "802-11-wireless": {"ssid": GLib.Variant("ay", "Café".encode())},
                "802-11-wireless-security": {"key-mgmt": GLib.Variant("s", mgmt)}}
        return self.call("GetSecrets", "(a{sa{sv}}osasu)", conn, "/c/1", setting, [], flags)

    def answer(self, out):
        self.wait(lambda: out, "an answer")
        return out[0]

    def test_asks_and_hands_the_password_over(self):
        for mgmt, key in (("wpa-psk", "psk"), ("sae", "psk"), ("none", "wep-key0")):
            with self.subTest(security=mgmt):
                self.assertEqual(self.answer(self.ask(mgmt)),
                                 ({"802-11-wireless-security": {key: "pass word"}},))
        self.assertIn("zenity --password --title=Wi-Fi: Café", self.sb.calls())

    def test_cancelled(self):
        self.zenity("exit 1")
        self.assertEqual(self.answer(self.ask()), IFACE + ".UserCanceled")
        self.zenity("echo")   # OK with nothing typed
        self.assertEqual(self.answer(self.ask()), IFACE + ".UserCanceled")

    def test_what_it_cannot_help_with_opens_no_box(self):
        """An enterprise login, or a retry in the background."""
        for args in ({"mgmt": "wpa-eap"}, {"setting": "802-1x"}, {"flags": 0}):
            with self.subTest(**args):
                self.assertEqual(self.answer(self.ask(**args)), IFACE + ".NoSecrets")
        self.assertFalse([c for c in self.sb.calls() if c.startswith("zenity")])

    def test_networkmanager_takes_the_question_back(self):
        self.zenity('echo $$ >"$XM_TEST_LOG.box"; exec sleep 30')
        out = self.ask()
        box = self.sb.root / "calls.log.box"
        self.wait(lambda: box.exists() and box.read_text().strip(), "the box")
        self.call("CancelGetSecrets", "(os)", "/c/1", "802-11-wireless-security")
        self.assertEqual(self.answer(out), IFACE + ".UserCanceled")
        self.assertFalse(os.path.exists(f"/proc/{box.read_text().strip()}"), "the box is still open")

    def test_registers_again_when_networkmanager_restarts(self):
        self.name("ReleaseName", "(s)", ("org.freedesktop.NetworkManager",))
        time.sleep(0.1)
        self.name("RequestName", "(su)", ("org.freedesktop.NetworkManager", 0))
        self.wait(lambda: len(self.agents) == 2, "a second registration")

    def test_one_copy(self):
        self.assertEqual(self.sb.run("xm-wifi-agent", timeout=5).returncode, 0)
        self.assertEqual(len(self.agents), 1)


if __name__ == "__main__":
    unittest.main()
