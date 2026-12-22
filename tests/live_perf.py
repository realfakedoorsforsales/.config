"""Opt-in CPU checks on your real system: tests/run --live (never in tests/run
or the pre-push hook). Nothing here changes anything: the bar's scripts are
run as the bar runs them (read-only queries), and the running bar, xm-events
and the NVIDIA card are only watched.

Shares are of one CPU core: 0.01 is 1%.
"""
import os
import re
import resource
import subprocess
import time
import unittest
from pathlib import Path

from xmtest import BIN, REPO, cpu_share, wait_for

BAR_BUDGET = 0.06          # every bar script together, with the real programs
RUNNING_BAR_BUDGET = 0.08  # xmobar and the scripts it runs, as they run now
EVENTS_BUDGET = 0.01       # xm-events with its listeners and xm-xwatch
NET_PANEL_BUDGET = 0.06    # the open net panel with its root half (nethogs, ss, resolvectl): 3.9% quiet,
#                            5.1-5.7% with a busy browser (ss reruns as sockets change); 7.6% when ss ran every 2 s
FEED = "/usr/local/sbin/xm-netwatch-feed"


def child_cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def session_of(pid):
    stat = Path(f"/proc/{pid}/stat").read_text()
    return int(stat[stat.rindex(")") + 2:].split()[3])


def pid_of(pattern):
    r = subprocess.run(["pgrep", "-of", pattern], capture_output=True, text=True)
    return int(r.stdout.split()[0]) if r.stdout.strip() else None


class BarScripts(unittest.TestCase):
    def test_bar_scripts_with_the_real_programs(self):
        """They used ~31% of a core: powerprofilesctl (Python), nvidia-smi,
        Python for the USB icon, and a coreutils program per value read
        (Ubuntu's are slow to start: /usr/bin/env alone ~6 ms)."""
        rc = (REPO / "xmonad/xmobar/xmobarrc").read_text()
        # your own XDG_RUNTIME_DIR: wpctl finds PipeWire through it (xm-net's
        # speeds stay right: it divides by the time between its runs)
        env = dict(os.environ)
        env["PATH"] = f"{BIN}:{env.get('PATH', '')}"
        total, costs = 0, {}
        for prog, args, alias, rate in re.findall(
                r'^\s*,\s*Run Com "([^"]+)"\s*\[([^\]]*)\]\s*"(\w+)"\s+(\d+)', rc, re.M):
            argv = [str(BIN / prog), *re.findall(r'"([^"]*)"', args)]
            interval, runs = int(rate) / 10, 5
            before, start = child_cpu(), time.monotonic()
            for _ in range(runs):
                subprocess.run(argv, env=env, capture_output=True, timeout=10)
            cpu, wall = (child_cpu() - before) / runs, (time.monotonic() - start) / runs
            costs[alias] = f"{cpu * 1000:.0f} ms / {interval:g} s"
            with self.subTest(field=alias):
                self.assertLess(wall, min(0.25, interval / 4), f"{alias} takes {wall * 1000:.0f} ms")
            total += cpu / interval
        print(f"\n  bar scripts: {total:.1%} of a core  {costs}")
        self.assertLess(total, BAR_BUDGET, costs)


class Running(unittest.TestCase):
    """What runs in your session right now (after ./install.sh --no-apt and
    a fresh bar: Alt+Q)."""

    def share_of(self, pattern, seconds=10):
        pid = pid_of(pattern)
        if pid is None:
            self.skipTest(f"{pattern} is not running")
        # bash keeps its script open: "(deleted)" once install.sh replaced
        # it, which it does on every run; older only if the text differs
        for fd in Path(f"/proc/{pid}/fd").iterdir():
            try:
                link = os.readlink(fd)
                if link.endswith(" (deleted)") and "/bin/xm-" in link:
                    installed = Path(link.removesuffix(" (deleted)"))
                    if not installed.exists() or fd.read_bytes() != installed.read_bytes():
                        self.skipTest(f"the running {pattern} is an older copy: log out and in again")
            except OSError:
                pass
        return cpu_share(session_of(pid), seconds)

    def test_running_bar(self):
        share = self.share_of("^xmobar ")
        print(f"\n  xmobar and its scripts: {share:.1%} of a core")
        self.assertLess(share, RUNNING_BAR_BUDGET)

    def test_running_xm_events(self):
        share = self.share_of("/.local/bin/xm-events")   # the running copy, not the repo path
        print(f"\n  xm-events and xm-xwatch: {share:.1%} of a core")
        self.assertLess(share, EVENTS_BUDGET)


class NvidiaSleeps(unittest.TestCase):
    def test_idle_nvidia_card_goes_to_sleep(self):
        """With no program but Xorg using it, the card powers down. The bar
        ran nvidia-smi every 2 s while it was awake, which kept it awake all
        session, on battery too."""
        devs = [d for d in Path("/sys/bus/pci/devices").iterdir()
                if (d / "vendor").read_text().strip() == "0x10de"
                and (d / "class").read_text().startswith("0x03")]
        if not devs or not (Path("/sys/bus/pci/drivers/nvidia") / devs[0].name).exists():
            self.skipTest("no NVIDIA card on the nvidia driver")
        status = devs[0] / "power/runtime_status"
        users = subprocess.run(
            "find /proc/[0-9]*/fd -maxdepth 1 -lname '/dev/nvidia[0-9]*' 2>/dev/null"
            " | cut -d/ -f3 | sort -u | xargs -r -I{} cat /proc/{}/comm",
            shell=True, capture_output=True, text=True).stdout.split()
        # A program holding it open (LibreWolf's video decoder does) doesn't
        # keep it awake by itself: wait first, then blame only if it's used.
        users = [u for u in users if u != "Xorg"]
        end = time.monotonic() + 30
        while status.read_text().strip() != "suspended":
            if time.monotonic() > end:
                if users:
                    self.skipTest(f"awake, and open in {', '.join(sorted(set(users)))}")
                self.fail(f"the NVIDIA card stayed {status.read_text().strip()} for 30 s with nothing using it")
            time.sleep(1)


def pid_cpu(pids):
    """CPU seconds used so far by these processes (and their reaped children)."""
    total = 0
    for pid in pids:
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            continue
        total += sum(int(v) for v in stat[stat.rindex(")") + 2:].split()[11:15])
    return total / os.sysconf("SC_CLK_TCK")


class BarRedraw(unittest.TestCase):
    """What drawing the bar costs: Xorg, picom and xmobar with the bar shown,
    against the same with its window hidden (xmobar keeps running and its
    scripts keep polling). The bar redraws every second (net speed, volume);
    the difference says whether a 2 s refresh would be worth having."""

    def test_cost_of_showing_the_bar(self):
        if not os.environ.get("DISPLAY"):
            self.skipTest("no DISPLAY: run from your desktop")
        names = {"Xorg": None, "picom": None, "xmobar": None}
        for name in names:
            names[name] = pid_of(f"^(/usr/lib/xorg/)?{name}( |$)")
        if None in names.values():
            self.skipTest(f"not running: {[n for n, p in names.items() if p is None]}")
        bar = subprocess.run(["xdotool", "search", "--classname", "^xmobar$"],
                             capture_output=True, text=True).stdout.split()
        if not bar:
            self.skipTest("no bar window")

        def viewable():
            return all("IsViewable" in subprocess.run(["xwininfo", "-id", w], capture_output=True,
                                                      text=True).stdout for w in bar)

        if not viewable():   # nothing to measure, and xm-bar sync rightly keeps it hidden
            self.skipTest("the bar is hidden (a fullscreen window on this workspace): leave fullscreen and run again")
        pids = list(names.values())

        def share(seconds=10):
            before = pid_cpu(pids)
            time.sleep(seconds)
            return (pid_cpu(pids) - before) / seconds

        shown = share()
        for w in bar:
            subprocess.run(["xdotool", "windowunmap", w])
        try:
            time.sleep(1)
            hidden = share()
        finally:
            subprocess.run(["xm-bar", "sync"])   # back as xmonad wants it
        time.sleep(1)
        self.assertTrue(viewable(), "the bar didn't come back: Alt+Q brings it")
        print(f"\n  Xorg + picom + xmobar: {shown:.1%} of a core with the bar shown, "
              f"{hidden:.1%} hidden: drawing it costs {shown - hidden:.1%}")
        self.assertLess(shown - hidden, 0.05, "drawing the bar costs more than 5% of a core")


class NetPanel(unittest.TestCase):
    """The net panel's root half as installed (./install.sh): sudo runs it
    without a password, each of its sources streams, it stops with the
    panel, and the open panel's cost with real traffic."""

    def setUp(self):
        if not Path(FEED).exists():
            self.skipTest(f"{FEED} isn't installed: run ./install.sh")

    def feed_procs(self):
        return subprocess.run(["pgrep", "-f", FEED], capture_output=True, text=True).stdout.split()

    def test_root_half_streams_every_source(self):
        proc = subprocess.Popen(["sudo", "-n", FEED], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        time.sleep(1.5)
        # a lookup for resolvectl monitor to report (example.com: IANA's own test name)
        subprocess.run(["getent", "hosts", "example.com"], capture_output=True, timeout=10)
        time.sleep(3)
        proc.terminate()
        out, err = proc.communicate(timeout=5)
        self.assertNotIn("password", err, "sudo asked for a password: /etc/sudoers.d/xm-netwatch missing")
        lines = out.splitlines()
        tags = {l.split("\t", 1)[0] for l in lines}
        self.assertNotIn("E", tags, [l for l in lines if l.startswith("E")])
        self.assertIn("S-", tags, "no ss snapshot")
        self.assertTrue([l for l in lines if l.startswith("S\t") and "users:((" in l],
                        "ss sees no program behind any socket: not root?")
        self.assertTrue([l for l in lines if l.startswith("N\tRefreshing")], "nothing from nethogs")
        self.assertTrue([l for l in lines if l.startswith("D\t") and "example.com" in l],
                        "resolvectl monitor didn't report the lookup")
        wait_for(lambda: not self.feed_procs(), 3, what="the root half to stop on TERM")
        self.assertEqual(subprocess.run(["pgrep", "-x", "nethogs"], capture_output=True).returncode, 1,
                         "nethogs left running")

    def test_open_panel_cost(self):
        # one already open (another workspace too): this start would close it
        # and quit, and the second would open one nobody closes
        self.assertEqual(subprocess.run(["pgrep", "-fx", r"\S*python3 \S*xm-netwatch( --key)?"],
                                        capture_output=True).returncode, 1,
                         "a net panel is open: close it (Alt+Ctrl+/) and run again")
        proc = subprocess.Popen(["xm-netwatch"], start_new_session=True)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        time.sleep(3)                       # past start-up, nethogs' first blocks
        self.assertIsNone(proc.poll(), "the panel quit by itself")
        share = cpu_share(proc.pid, 10)
        print(f"\n  open net panel with its root half: {share:.1%} of a core")
        subprocess.run(["xm-netwatch"], timeout=5)   # a second click closes it
        proc.wait(3)
        wait_for(lambda: not self.feed_procs(), 3, what="the root half to stop with the panel")
        self.assertLess(share, NET_PANEL_BUDGET)


if __name__ == "__main__":
    unittest.main()
