"""CPU budgets: what runs all the time (the bar's scripts, xm-events,
xm-xwatch) and the help window while Alt+/ is held. Programs that
could reach your session are stubs, so these measure the scripts' own cost;
tests/run --live (live_perf.py) measures them with the real programs.

Shares are of one CPU core: 0.01 is 1%."""
import os
import re
import resource
import signal
import subprocess
import time
import unittest
from pathlib import Path

from xmtest import BIN, LOG_STUB, REPO, Sandbox, Xvfb, cpu_share, repo_scripts, wait_for

# GTK alone takes ~0.2 s of CPU to load; a start that quits early takes ~0.05
EARLY_QUIT_CPU = 0.12


def child_cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def bar_commands():
    """(alias, argv, seconds between runs) for every Run Com in xmobarrc."""
    rc = (REPO / "xmonad/xmobar/xmobarrc").read_text()
    for prog, args, alias, rate in re.findall(r'^\s*,\s*Run Com "([^"]+)"\s*\[([^\]]*)\]\s*"(\w+)"\s+(\d+)', rc, re.M):
        yield alias, [prog, *re.findall(r'"([^"]*)"', args)], int(rate) / 10


# The net panel's root half, faked through the stubbed sudo: what the real
# one streams on a busy laptop (12 programs, 80 sockets, a lookup a second)
FAKE_FEED = LOG_STUB + r"""i=0
while :; do
  printf 'N\tRefreshing:\n'
  for p in 1 2 3 4 5 6 7 8 9 10 11 12; do printf 'N\t/usr/bin/prog%s/%s/1000\t%s.5\t%s0.25\n' $p $p $p $p; done
  printf 'S-\n'
  for p in $(seq 1 80); do
    printf 'S\ttcp ESTAB 0 0 192.168.1.5:%s 140.82.%s.4:443 users:(("prog",pid=1,fd=%s))\n' $((40000 + p)) $p $p
  done
  printf 'S.\n'
  printf 'D\t{"question":[{"class":1,"type":1,"name":"host%s.example.com"}],"answer":[{"rr":{"key":{"class":1,"type":1,"name":"x"},"address":[140,82,%s,4]}}]}\n' $i $((i % 80 + 1))
  i=$((i + 1))
  sleep 1
done
"""


def processes_under(root):
    """pids whose command line mentions root (the sandbox's stubs)."""
    out = []
    for d in Path("/proc").iterdir():
        try:
            if d.name.isdigit() and str(root) in (d / "cmdline").read_bytes().decode(errors="replace"):
                out.append(int(d.name))
        except OSError:
            pass
    return out


class ToggledWindows(unittest.TestCase):
    """xm-keys-hold (Alt+/) and xm-netwatch (Alt+Ctrl+/), the real ones: a
    press opens, the next closes. Holding the keys repeats the press ~25
    times a second: starting the viewer on every repeat took 85% CPU, and a
    press still held when it closed could open it again (a flash)."""

    def setUp(self):
        self.sb = Sandbox(real=["xm-keys-hold", "xm-netwatch"])
        self.addCleanup(self.sb.cleanup)
        self.sb.stub("sudo", FAKE_FEED)
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        self.sheet = self.sb.root / "keys.txt"
        self.sheet.write_text(">> Help\nAlt+/                   These shortcuts\n")

    def windows(self, cls="xm-keys"):
        # shown ones: GTK also makes a hidden leader window with the same class
        return self.x._run("xdotool", "search", "--onlyvisible", "--classname", f"^{cls}$").stdout.split()

    def start(self, *cmd):
        """CPU seconds a start that hands its press on takes."""
        before = child_cpu()
        r = self.sb.run(*cmd, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        return child_cpu() - before

    def hold(self, down, keys="alt+slash"):
        self.x._run("xdotool", "keydown" if down else "keyup", keys)

    def mark(self, wid):
        """What xmonad does on a press while the window is open."""
        self.x._run("xprop", "-id", str(wid), "-f", "_XM_TOGGLE", "32c", "-set", "_XM_TOGGLE", "1")

    def open(self, *cmd, cls="xm-keys"):
        proc = self.sb.popen(*cmd, start_new_session=True)
        self.addCleanup(proc.wait, 5)   # reaped: no "still running" warning
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        return proc, int(wait_for(lambda: self.windows(cls), 10, what=cls)[0])

    def test_repeats_of_the_opening_press_keep_it_open_cheaply(self):
        self.hold(True)
        self.addCleanup(self.hold, False)
        proc, w = self.open("xm-keys-hold", "--key", self.sheet)
        share = cpu_share(proc.pid, 2)   # reads the keys every 40 ms while they're down
        self.assertLess(share, 0.05, f"open help window uses {share:.1%} of a core")
        self.assertLess(self.start("xm-keys-hold", "--key", self.sheet), EARLY_QUIT_CPU,
                        "a second start (key repeat) wasn't cheap")
        self.mark(w)                     # xmonad's mark on a repeat
        time.sleep(0.3)
        self.assertEqual(self.windows(), [str(w)], "a repeat closed it")
        self.hold(False)
        time.sleep(0.3)
        self.assertEqual(self.windows(), [str(w)], "letting go closed it: it toggles now")
        share = cpu_share(proc.pid, 2)   # keys up: nothing to read
        self.assertLess(share, 0.01, f"open help window uses {share:.1%} of a core")

    def test_the_next_press_closes_it_without_a_flash(self):
        self.hold(True)
        proc, w = self.open("xm-keys-hold", "--key", self.sheet)
        self.hold(False)
        time.sleep(0.2)
        self.hold(True)                  # the next press
        self.addCleanup(self.hold, False)
        self.mark(w)
        wait_for(lambda: not self.windows(), 1, what="the window to close")
        for _ in range(3):               # its repeats, while the window is gone
            self.assertLess(self.start("xm-keys-hold", "--key", self.sheet), EARLY_QUIT_CPU)
        time.sleep(0.2)
        self.assertEqual(self.windows(), [], "a repeat opened it again")
        self.assertIsNone(proc.poll(), "quit before the keys came up: repeats would reopen it")
        self.hold(False)
        proc.wait(1)

    def test_a_repeat_starting_as_the_keys_come_up_does_not_reopen_it(self):
        """A repeat from just before the keys came up starts a moment later:
        gone at once with the keys, the closed window left the lock free,
        and that late start opened a new one (live: the net panel)."""
        for cmd, cls in ((("xm-keys-hold", "--key", self.sheet), "xm-keys"),
                         (("xm-netwatch", "--key"), "xm-netwatch")):
            with self.subTest(window=cls):
                keys = "alt+slash" if cls == "xm-keys" else "ctrl+alt+slash"
                self.hold(True, keys)
                proc, w = self.open(*cmd, cls=cls)
                self.hold(False, keys)
                time.sleep(0.2)
                self.hold(True, keys)                  # the next press
                self.mark(w)
                wait_for(lambda: not self.windows(cls), 1, what="the window to close")
                self.hold(False, keys)
                time.sleep(0.15)                       # the late repeat's start
                late = self.sb.popen(*cmd, start_new_session=True)
                self.addCleanup(lambda: late.poll() is None and late.kill())
                time.sleep(0.8)
                self.assertEqual(self.windows(cls), [], "the late repeat opened it again")
                self.assertIsNotNone(late.poll(), "the late repeat didn't hand on its press and quit")
                proc.wait(2)

    def opacities_until_gone(self, w, cls="xm-keys"):
        seen, end = [], time.monotonic() + 2
        while self.windows(cls) and time.monotonic() < end:
            v = self.x.prop(w, "_NET_WM_WINDOW_OPACITY")
            if v is not None and v.isdigit() and (not seen or seen[-1] != int(v)):   # not: gone meanwhile
                seen.append(int(v))
        return seen

    def test_closing_fades_the_glass_out(self):
        """Opacity down in even steps from below frost.glsl's band (0.90),
        then gone: picom fades the blur behind with it."""
        proc, w = self.open("xm-keys-hold", self.sheet)
        time.sleep(0.5)
        start = time.monotonic()
        self.mark(w)
        seen = self.opacities_until_gone(w)
        took = time.monotonic() - start
        self.assertFalse(self.windows(), "never went")
        self.assertGreaterEqual(len(seen), 5, f"no fade, only {seen}")
        self.assertEqual(seen, sorted(seen, reverse=True), "it brightened during the fade")
        self.assertLess(seen[0], 0.895 * 0xffffffff, "into the frost band: a frosted flash")
        self.assertGreater(took, 0.15)
        self.assertLess(took, 0.6)
        proc.wait(2)

    def test_escape_and_a_click_fade_out_too(self):
        for how in ("Escape", "click"):
            with self.subTest(how=how):
                proc, w = self.open("xm-netwatch", cls="xm-netwatch")
                time.sleep(0.5)
                if how == "Escape":
                    self.x._run("xdotool", "windowfocus", "--sync", str(w), "key", "Escape")
                else:
                    self.addCleanup(self.sb.popen("xm-netwatch").wait, 5)
                self.assertGreaterEqual(len(self.opacities_until_gone(w, "xm-netwatch")), 5, "gone at once")
                proc.wait(2)

    def test_a_click_on_the_bar_closes_the_net_panel_at_once(self):
        proc, w = self.open("xm-netwatch", cls="xm-netwatch")
        wait_for(lambda: any(c.startswith("sudo -n /usr/local/sbin/xm-netwatch-feed")
                             for c in self.sb.calls()), what="the root half started")
        self.assertLess(self.start("xm-netwatch"), EARLY_QUIT_CPU)
        proc.wait(2)
        self.assertEqual(self.windows("xm-netwatch"), [])
        wait_for(lambda: not processes_under(self.sb.stubs), 2, what="the root half to stop with it")

    def test_net_panel_is_cheap_while_open(self):
        """Redrawn once a second from a busy feed."""
        proc, w = self.open("xm-netwatch", cls="xm-netwatch")
        time.sleep(2)                    # past start-up and the first rows
        share = cpu_share(proc.pid, 5)   # the fake root half counts too
        self.assertLess(share, 0.04, f"the open net panel uses {share:.1%} of a core")


# Event streams that wait for events, like the real ones, instead of ending
PACTL = LOG_STUB + '[ "$1" = subscribe ] && exec sleep 1000\nexit 0\n'
NMCLI = LOG_STUB + """case "$*" in
  monitor) exec sleep 1000 ;;
  *"DEVICE,TYPE device"*) echo "wlp3s0:wifi" ;;
esac
exit 0
"""
GDBUS = LOG_STUB + '[ "$1" = monitor ] && exec sleep 1000\nexit 0\n'


class Pollers(unittest.TestCase):
    """xm-events and xm-xwatch run for the whole session."""

    def setUp(self):
        self.sb = Sandbox(real=["xm-events", "xm-xwatch"])
        self.addCleanup(self.sb.cleanup)

    def share(self, *cmd, seconds=6):
        proc = self.sb.popen(*cmd, start_new_session=True)

        def stop():
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            proc.wait(5)
        self.addCleanup(stop)
        time.sleep(1)   # past start-up
        self.assertIsNone(proc.poll(), f"{cmd[0]} stopped")
        return cpu_share(proc.pid, seconds)

    def test_xm_events(self):
        """Its loop reads sysfs every second: with a `cat` per value and a
        `sleep` process per round it used ~3% of a core."""
        self.sb.stub("pactl", PACTL)
        self.sb.stub("nmcli", NMCLI)
        self.sb.stub("gdbus", GDBUS)
        self.sb.stub("xm-xwatch")   # measured on its own below (needs an X screen)
        share = self.share("xm-events")
        self.assertLess(share, 0.01, f"xm-events uses {share:.1%} of a core")

    def test_xm_loading_waits_without_polling(self):
        """It waits on X's events: nothing to do while no window opens."""
        sb = Sandbox(real=["xm-loading"])
        self.addCleanup(sb.cleanup)
        x = Xvfb(sb)
        self.addCleanup(x.stop)
        self.sb = sb
        share = self.share("xm-loading")
        self.assertLess(share, 0.002, f"xm-loading uses {share:.1%} of a core while idle")

    def test_xm_overview_watch_waits_without_polling(self):
        """It holds pictures X keeps anyway: nothing to do between windows."""
        sb = Sandbox(real=["xm-overview"])
        self.addCleanup(sb.cleanup)
        x = Xvfb(sb)
        self.addCleanup(x.stop)
        self.sb = sb
        share = self.share("xm-overview", "watch")
        self.assertLess(share, 0.002, f"xm-overview watch uses {share:.1%} of a core while idle")

    def test_xm_xwatch(self):
        x = Xvfb(self.sb)
        self.addCleanup(x.stop)
        share = self.share("xm-xwatch")
        self.assertLess(share, 0.01, f"xm-xwatch uses {share:.1%} of a core")

    def test_xm_xwatch_sleeps_until_x_reports_something(self):
        """It waits on X's events: asking 4 times a second woke it ~12 times
        in 3 s even with nothing changing."""
        x = Xvfb(self.sb)
        self.addCleanup(x.stop)
        holder = self.sb.popen("python3", REPO / "tests" / "xclient.py", "--clipboard",
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(holder.wait, 5)
        self.addCleanup(holder.stdin.close)
        self.addCleanup(holder.stdout.close)
        holder.stdout.readline()   # the clipboard has an owner: nothing to restore
        proc = self.sb.popen("xm-xwatch")
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        time.sleep(1)   # past start-up

        def wakeups():
            status = Path(f"/proc/{proc.pid}/status").read_text()
            return int(re.search(r"^voluntary_ctxt_switches:\s+(\d+)", status, re.M)[1])
        before = wakeups()
        time.sleep(3)
        self.assertLess(wakeups() - before, 3, "xm-xwatch woke up with nothing to do")


class BarScripts(unittest.TestCase):
    """Every script the bar runs, with the programs it asks stubbed: the
    scripts' own cost (bash, forks) per second of bar time. Together they
    used ~31% of a core with the real programs; live_perf.py checks that."""

    def setUp(self):
        self.sb = Sandbox(real=repo_scripts())
        self.addCleanup(self.sb.cleanup)

    def test_scripts_own_cost(self):
        total, costs = 0, {}
        for alias, argv, interval in bar_commands():
            runs = 5
            before = child_cpu()
            for _ in range(runs):
                r = self.sb.run(*argv)
                self.assertEqual(r.returncode, 0, f"{alias}: {r.stderr}")
            cpu = (child_cpu() - before) / runs
            costs[alias] = f"{cpu * 1000:.0f} ms every {interval:g} s"
            with self.subTest(field=alias):
                self.assertLess(cpu, 0.025, f"{alias}: {cpu * 1000:.0f} ms of CPU a run")
            total += cpu / interval
        self.assertLess(total, 0.05, f"bar scripts: {total:.1%} of a core: {costs}")

    def test_nothing_polls_the_nvidia_card(self):
        """nvidia-smi every 2 s kept the card awake all session on battery."""
        for alias, argv, _ in bar_commands():
            code = [line.split("#")[0] for line in (BIN / argv[0]).read_text().splitlines()]
            self.assertFalse([c for c in code if "nvidia-smi" in c], alias)


if __name__ == "__main__":
    unittest.main()
