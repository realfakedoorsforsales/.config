"""CPU budgets: what runs all the time (the bar's scripts, xm-events,
xm-xwatch) and the help window while Alt+/ is held. Programs that
could reach your session are stubs, so these measure the scripts' own cost;
tests/run --live (live_perf.py) measures them with the real programs.

Shares are of one CPU core: 0.01 is 1%."""
import os
import re
import resource
import signal
import time
import unittest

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


class HelpWindow(unittest.TestCase):
    """xm-keys-hold, the window shown while Alt+/ is held. Holding
    the keys used to start it again on every key repeat (85% CPU), and a
    start still loading when the keys came up flashed the window again."""

    def setUp(self):
        self.sb = Sandbox(real=["xm-keys-hold"])
        self.addCleanup(self.sb.cleanup)
        self.x = Xvfb(self.sb)
        self.addCleanup(self.x.stop)
        self.sheet = self.sb.root / "keys.txt"
        self.sheet.write_text(">> Help\nAlt+F1                  Show this cheat sheet\n")

    def windows(self):
        return self.x._run("xdotool", "search", "--classname", "^xm-keys$").stdout.split()

    def start(self):
        """CPU seconds a start that quits at once takes."""
        before = child_cpu()
        r = self.sb.run("xm-keys-hold", self.sheet, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        return child_cpu() - before

    def hold(self, down):
        self.x._run("xdotool", "keydown" if down else "keyup", "alt+slash")

    def test_a_start_after_the_keys_came_up_shows_nothing(self):
        cpu = self.start()
        self.assertLess(cpu, EARLY_QUIT_CPU, "loaded GTK before seeing the keys were up")
        self.assertEqual(self.windows(), [])

    def test_held_window_is_cheap_and_closes_without_a_flash(self):
        self.hold(True)
        self.addCleanup(self.hold, False)
        proc = self.sb.popen("xm-keys-hold", self.sheet, start_new_session=True)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        wait_for(self.windows, 10, what="the help window")

        share = cpu_share(proc.pid, 2)
        self.assertLess(share, 0.05, f"open help window uses {share:.1%} of a core")
        self.assertLess(self.start(), EARLY_QUIT_CPU, "a second start (key repeat) wasn't cheap")
        self.assertEqual(len(self.windows()), 1)

        self.hold(False)
        proc.wait(1)                          # closes within a second of letting go
        end = time.monotonic() + 0.5          # ...and doesn't come back
        while time.monotonic() < end:
            self.assertEqual(self.windows(), [], "the window flashed again after the keys came up")
            time.sleep(0.02)


# Event streams that wait for events, like the real ones, instead of ending
PACTL = LOG_STUB + '[ "$1" = subscribe ] && exec sleep 1000\nexit 0\n'
NMCLI = LOG_STUB + """case "$*" in
  monitor) exec sleep 1000 ;;
  *"DEVICE,TYPE device"*) echo "wlp3s0:wifi" ;;
esac
exit 0
"""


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

    def test_xm_xwatch(self):
        x = Xvfb(self.sb)
        self.addCleanup(x.stop)
        share = self.share("xm-xwatch")
        self.assertLess(share, 0.01, f"xm-xwatch uses {share:.1%} of a core")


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
