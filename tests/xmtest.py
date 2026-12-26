"""Shared test harness.

Sandbox: a throwaway HOME, XDG folders and PATH. Every program that could
touch the real session (lock, notifications, the bar, xmonad's own restart,
pkill, apps) is a stub that only logs "name args" to a file, so a test can
check what would have run. DISPLAY is unset unless an Xvfb is started, so a
forgotten X call fails instead of reaching your screen.

Xvfb: a hidden X server of its own (1920x1080, 24-bit).
Xmonad: your xmonad.hs, built once into ~/.cache/xm-tests, running in an Xvfb.
Window: a stand-in program window (tests/xclient.py).
"""
import ctypes
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

# Programs inherit blocked signals. A terminal inside the Claude app has
# SIGUSR1 blocked: a second xm-kbd or xm-netwatch start couldn't pass its
# press on, so checks failed there that pass in your session.
signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGUSR1, signal.SIGUSR2})

REPO = Path(__file__).resolve().parent.parent
BIN = REPO / "xmonad" / "bin"
TESTS = REPO / "tests"
# XM_TEST_CACHE: the pre-push hook's own copy, so a tests/run here at the
# same time can't rebuild the xmonad it tests with from uncommitted files
CACHE = Path(os.environ.get("XM_TEST_CACHE")
             or Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "xm-tests")
SCREEN = (1920, 1080)

# Never the real thing inside a test.
ALWAYS_STUBBED = """
    loginctl systemctl systemd-inhibit i3lock xss-lock dunst dunstctl dunstify
    gnome-screenshot grim spectacle
    notify-send picom xmobar trayer copyq udiskie autorandr setxkbmap xrdb
    pkill pgrep killall nmcli bluetoothctl brightnessctl pactl wpctl playerctl
    gammastep flameshot nsxiv powerprofilesctl prime-select nvidia-smi zenity
    dmenu dmenu_run terminator telegram-desktop librewolf firefox nautilus
    claude-desktop btop sudo pkexec apt apt-get xmessage xdg-open upower rfkill
    ip xmonad xset busctl udisksctl gdbus
""".split()

LOG_STUB = '#!/bin/sh\nprintf \'%s\\n\' "$(basename "$0")${*:+ $*}" >>"$XM_TEST_LOG"\n'

# pgrep: "running" are the names in $XM_TEST_RUNNING (the last argument is the name)
PGREP_STUB = LOG_STUB + 'for n; do last=$n; done\nfor r in $XM_TEST_RUNNING; do [ "$r" = "$last" ] && exit 0; done\nexit 1\n'


# xset: "xset q" answers like the real one (DPMS 600 s); everything is logged
XSET_STUB = LOG_STUB + """[ "$1" = q ] && printf 'DPMS (Display Power Management Signaling):\\n  Standby: 600    Suspend: 600    Off: 600\\n  DPMS is Enabled\\n'
exit 0
"""

# brightnessctl over a fake /sys: FILE is its brightness file (xm-dim writes that itself)
BRIGHTNESS_SYSFS = LOG_STUB + """v=$(cat FILE)
case "$*" in
  *-m) echo "amdgpu_bl1,backlight,$v,$((v / 1000))%,100000" ;;
  *get) echo "$v" ;;
  *max) echo 100000 ;;
esac
exit 0
"""


def repo_scripts():
    return sorted(p.name for p in BIN.glob("xm-*") if p.is_file())


class Sandbox:
    """real: repo scripts (xmonad/bin/xm-*) that run for real; every other xm-* is
    a logging stub, as is everything in ALWAYS_STUBBED."""

    def __init__(self, real=()):
        self.root = Path(tempfile.mkdtemp(prefix="xm-test-"))
        self.home = self.root / "home"
        self.stubs = self.root / "stubs"
        self.realbin = self.root / "bin"
        self.run_dir = self.root / "run"
        self.log = self.root / "calls.log"
        for d in (self.home, self.stubs, self.realbin, self.run_dir):
            d.mkdir(parents=True)
        # this machine has Bluetooth; one without: remove it
        (self.root / "sys/class/bluetooth").mkdir(parents=True)
        self.run_dir.chmod(0o700)
        self.log.touch()
        for name in ALWAYS_STUBBED + [s for s in repo_scripts() if s not in real]:
            self.stub(name)
        self.stub("pgrep", PGREP_STUB)
        self.stub("pkill", PGREP_STUB)   # pkill -0 NAME: "is it running?"
        self.stub("xset", XSET_STUB)
        for name in real:
            (self.realbin / name).symlink_to(BIN / name)
        self.env = {
            "PATH": f"{self.stubs}:{self.realbin}:/usr/bin:/bin",
            "HOME": str(self.home),
            "USER": os.environ.get("USER", "test"),
            "LOGNAME": os.environ.get("USER", "test"),
            "LANG": "C.UTF-8",
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_CACHE_HOME": str(self.home / ".cache"),
            "XDG_DATA_HOME": str(self.home / ".local/share"),
            "XDG_RUNTIME_DIR": str(self.run_dir),
            "XDG_PICTURES_DIR": str(self.home / "Pictures"),
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent",
            "XM_TEST_LOG": str(self.log),
            # xm-login-image: never /var/lib/xm-login (absent unless a test makes it)
            "XM_LOGIN_DIR": str(self.root / "login"),
            "XM_TEST_RUNNING": "",
            # scripts that write to /sys (xm-dim: the backlight) never get the
            # real one: a test that forgot this turned the screen black
            "XM_SYS": str(self.root / "sys"),
        }

    def stub(self, name, body=LOG_STUB):
        p = self.stubs / name
        # the name written in: $(basename "$0") started a program per call
        p.write_text(body.replace('$(basename "$0")', name))
        p.chmod(0o755)

    def unstub(self, name):
        (self.stubs / name).unlink(missing_ok=True)

    def calls(self):
        return self.log.read_text().splitlines()

    def clear_calls(self):
        self.log.write_text("")

    def run(self, *cmd, check=False, timeout=30, **kw):
        return subprocess.run([str(c) for c in cmd], env=self.env, capture_output=True,
                              text=True, check=check, timeout=timeout, **kw)

    def popen(self, *cmd, **kw):
        return subprocess.Popen([str(c) for c in cmd], env=self.env, **kw)

    def cleanup(self):
        """Stops what the test left running first. xmonad's late start-up
        commands ("sleep 2; copyq") outlive it (each has a session of its
        own): with the stubs gone they found the real /usr/bin/copyq, which
        made this folder again and left its warnings as files in tests/."""
        for _ in range(20):   # again: one being killed may just have started another
            left = self.left_running()
            if not left:
                break
            for pid in left:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            time.sleep(0.01)
        shutil.rmtree(self.root, ignore_errors=True)

    def left_running(self):
        """Processes started with this sandbox's environment, still alive."""
        mine, out = f"XM_TEST_LOG={self.log}".encode(), []
        for env in Path("/proc").glob("[0-9]*/environ"):
            try:   # a zombie's is empty
                if mine in env.read_bytes().split(b"\0"):
                    out.append(int(env.parent.name))
            except OSError:
                continue
        return out


def wait_for(fn, timeout=5.0, interval=0.05, what="condition"):
    """Polls fn until it returns something true; returns that value."""
    end = time.monotonic() + timeout
    while True:
        v = fn()
        if v:
            return v
        if time.monotonic() > end:
            raise AssertionError(f"timed out after {timeout}s waiting for {what}")
        time.sleep(interval)


class Screen:
    """Queries an X display through the stock X tools (xprop, xwininfo,
    xdotool). Xvfb is one; tests/live_screen.py uses your real one."""

    def __init__(self, display, env):
        self.display, self.env = display, env

    def _run(self, *cmd):
        return subprocess.run(cmd, env={**self.env, "DISPLAY": self.display},
                              capture_output=True, text=True, timeout=10)

    def root_prop(self, name):
        out = self._run("xprop", "-root", name).stdout
        return None if "not found" in out or "no such atom" in out else out.split("=", 1)[-1].strip()

    def prop(self, wid, name):
        out = self._run("xprop", "-id", str(wid), name).stdout
        return None if "not found" in out or "no such atom" in out else out.split("=", 1)[-1].strip()

    def window_id_prop(self, name):
        v = self.root_prop(name)
        m = re.search(r"0x[0-9a-f]+", v or "")
        return int(m.group(0), 16) if m else None

    def current_ws(self):
        v = self.root_prop("_NET_CURRENT_DESKTOP")
        return int(v) if v else None

    def desktop_of(self, wid):
        v = self.prop(wid, "_NET_WM_DESKTOP")
        return int(v) if v else None

    def info(self, wid):
        """xwininfo: x, y (inside the border), width, height, border, mapped"""
        out = self._run("xwininfo", "-id", str(wid)).stdout
        get = lambda k: re.search(rf"{k}:\s+(-?\d+)", out)
        if not get("Width"):
            return None
        return {
            "x": int(get("Absolute upper-left X").group(1)),
            "y": int(get("Absolute upper-left Y").group(1)),
            "width": int(get("Width").group(1)),
            "height": int(get("Height").group(1)),
            "border": int(get("Border width").group(1)),
            "mapped": "IsViewable" in out,
        }

    def mapped(self, wid):
        i = self.info(wid)
        return bool(i and i["mapped"])

    def key(self, *keys):
        """xdotool key names, e.g. key("alt+2")"""
        for k in keys:
            self._run("xdotool", "key", "--clearmodifiers", k)
            time.sleep(0.05)

    def keyboard(self):
        """The window X sends the keys to; _NET_ACTIVE_WINDOW is only the one
        xmonad thinks has them."""
        return int(self._run("xdotool", "getwindowfocus", "-f").stdout or 0)

    def pixel(self, x, y):
        from PIL import ImageGrab
        return ImageGrab.grab(bbox=(x, y, x + 1, y + 1), xdisplay=self.display).getpixel((0, 0))[:3]


class Xvfb(Screen):
    def __init__(self, sandbox, size=SCREEN):
        r, w = os.pipe()
        self.proc = subprocess.Popen(
            ["Xvfb", "-displayfd", str(w), "-screen", "0", f"{size[0]}x{size[1]}x24",
             "-nolisten", "tcp", "-noreset"],
            pass_fds=[w], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(w)
        num = b""
        with os.fdopen(r, "rb") as f:
            while not num.endswith(b"\n"):
                c = f.read(1)
                if not c:
                    raise RuntimeError("Xvfb did not start")
                num += c
        super().__init__(":" + num.decode().strip(), sandbox.env)
        self.sandbox = sandbox
        sandbox.env["DISPLAY"] = self.display

    def stop(self):
        self.sandbox.env.pop("DISPLAY", None)
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()



class Window:
    """A stand-in program window (see xclient.py)."""

    def __init__(self, x, cls="TestWindow", dialog=False, fullscreen_at_map=False, fullscreen_before_map=False,
                 size="400x300", colour="808080", paint_delay=None, argb=False, keep_painting=0,
                 window_type=None, strut_bottom=0, first_paint=None, whole_after=None,
                 program_after=None, program_size=None, role=None, popup=False, map_raised=False, page_after=None,
                 closes_after=None, quits_after=None, to_tray=False, takes_focus=False):
        args = ["python3", str(TESTS / "xclient.py"), "--class", cls, "--size", size,
                "--colour", colour]
        if dialog:
            args.append("--dialog")
        if fullscreen_at_map:
            args.append("--fullscreen-at-map")
        if fullscreen_before_map:
            args.append("--fullscreen-before-map")
        if paint_delay is not None:
            args += ["--paint-delay", str(paint_delay)]
        if argb:
            args.append("--argb")
        if keep_painting:
            args += ["--keep-painting", str(keep_painting)]
        if window_type:
            args += ["--type", window_type]
        if strut_bottom:
            args += ["--strut-bottom", str(strut_bottom)]
        if first_paint:
            args += ["--first-paint", first_paint]
        if whole_after is not None:
            args += ["--whole-after", str(whole_after)]
        for name, value in (("--program-after", program_after), ("--program-size", program_size), ("--role", role),
                            ("--page-after", page_after), ("--closes-after", closes_after),
                            ("--quits-after", quits_after)):
            if value is not None:
                args += [name, str(value)]
        if to_tray:
            args.append("--to-tray")
        if popup:
            args.append("--popup")
        if takes_focus:
            args.append("--takes-focus")
        if map_raised:
            args.append("--map-raised")
        self.x = x
        self.proc = subprocess.Popen(args, env={**x.env, "DISPLAY": x.display},
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.id = int(self.proc.stdout.readline())

    def fullscreen(self, on=True):
        self.proc.stdin.write(f"fullscreen {'on' if on else 'off'}\n")
        self.proc.stdin.flush()
        self.proc.stdout.readline()

    def activate(self):
        """Asks for the focus, as a program does when its pop-up is clicked."""
        self.proc.stdin.write("activate\n")
        self.proc.stdin.flush()
        self.proc.stdout.readline()

    def hide(self, show=False):
        """Hides the window (show=True: shows it again), keeping it: how
        Claude closes to the tray and comes back."""
        self.proc.stdin.write("show\n" if show else "hide\n")
        self.proc.stdin.flush()
        self.proc.stdout.readline()

    def close(self, hide_first=False):
        """hide_first: like a program quitting (Terminator, Telegram and
        LibreWolf all hide their window, then destroy it)."""
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write("close\n" if hide_first else "quit\n")
                self.proc.stdin.flush()
                self.proc.wait(3)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                self.proc.kill()
        for pipe in (self.proc.stdin, self.proc.stdout):
            try:
                pipe.close()
            except BrokenPipeError:
                pass

    def info(self):
        return self.x.info(self.id)

    def mapped(self):
        return self.x.mapped(self.id)


class XkbState:
    """The keyboard of an X display: layout, Caps Lock, Num Lock; and key
    presses as the keyboard sends them (by keycode). xdotool puts the layout
    back after each key it presses, so it can't switch it."""
    SUPER, SPACE, CAPS, NUM = 133, 65, 66, 77

    def __init__(self, display):
        P, U = ctypes.c_void_p, ctypes.c_uint
        self.x, self.xtst = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
        self.x.XOpenDisplay.restype, self.x.XOpenDisplay.argtypes = P, [ctypes.c_char_p]
        self.d = P(self.x.XOpenDisplay(display.encode()))
        ints = [ctypes.c_int() for _ in range(3)] + [ctypes.c_int(1), ctypes.c_int(0)]
        self.x.XkbQueryExtension(self.d, *map(ctypes.byref, ints))
        self.x.XkbLockGroup.argtypes = [P, U, U]
        self.x.XkbLockModifiers.argtypes = [P, U, U, U]

    def set(self, group, caps):
        self.x.XkbLockGroup(self.d, 0x100, group)
        self.x.XkbLockModifiers(self.d, 0x100, 2, 2 if caps else 0)
        self.x.XSync(self.d, 0)

    def get(self):
        """(layout, Caps Lock, Num Lock)"""
        state = (ctypes.c_ubyte * 32)()   # XkbStateRec: group first, locked_mods at 9
        self.x.XkbGetState(self.d, 0x100, state)
        return state[0], bool(state[9] & 2), bool(state[9] & 16)

    def press(self, *codes):
        for down, keys in ((1, codes), (0, codes[::-1])):
            for k in keys:
                self.xtst.XTestFakeKeyEvent(self.d, k, down, 0)
        self.x.XSync(self.d, 0)


# ---------------------------------------------------------------- xmonad

class Xmonad:
    """xmonad built from this repo's xmonad/ folder (with its build script),
    in ~/.cache/xm-tests. Rebuilt only when xmonad.hs changes."""

    config_dir = CACHE / "xmonad-config"
    cache_dir = CACHE / "xmonad-cache"
    build_cache = CACHE / "build-cache"
    _built = False

    @classmethod
    def build(cls):
        # tests/run builds once before starting its processes side by side:
        # several "xmonad --recompile" at once would share these folders
        if cls._built or os.environ.get("XM_TESTS_PREBUILT"):
            return
        for d in (cls.config_dir, cls.cache_dir, cls.build_cache, CACHE / "xmonad-data"):
            d.mkdir(parents=True, exist_ok=True)
        for f in ("xmonad.hs", "build"):
            # copied only when the content differs: the build script rebuilds
            # when xmonad.hs is newer than the binary, and a fresh checkout
            # (the pre-push hook) has every file dated now
            src, dst = REPO / "xmonad" / f, cls.config_dir / f
            if not dst.exists() or dst.read_bytes() != src.read_bytes():
                shutil.copy(src, dst)
        env = {"PATH": "/usr/bin:/bin", "HOME": str(Path.home()),
               "XMONAD_CONFIG_DIR": str(cls.config_dir),
               "XMONAD_CACHE_DIR": str(cls.cache_dir),
               "XMONAD_DATA_DIR": str(CACHE / "xmonad-data"),
               "XDG_CACHE_HOME": str(cls.build_cache)}
        r = subprocess.run(["/usr/bin/xmonad", "--recompile"], env=env,
                           capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise RuntimeError("xmonad.hs failed to build:\n" + r.stdout + r.stderr)
        cls._built = True

    def __init__(self, x):
        self.build()
        self.x = x
        sb = x.sandbox
        # xmonad restarts by running "xmonad" from PATH: the real one, logged
        sb.stub("xmonad", LOG_STUB + 'exec /usr/bin/xmonad "$@"\n')
        sb.env.update({
            "XMONAD_CONFIG_DIR": str(self.config_dir),
            "XMONAD_CACHE_DIR": str(self.cache_dir),
            "XMONAD_DATA_DIR": str(sb.root / "xmonad-data"),
        })
        (sb.root / "xmonad-data").mkdir(exist_ok=True)
        self.errlog = open(sb.root / "xmonad.log", "w")
        self.proc = sb.popen("/usr/bin/xmonad", stdout=self.errlog, stderr=self.errlog,
                             start_new_session=True)
        wait_for(lambda: x.root_prop("_NET_SUPPORTING_WM_CHECK"), 15, what="xmonad to start")
        wait_for(lambda: x.root_prop("_XMONAD_LOG"), 5, what="xmonad's first status")

    def restart(self):
        """Like Alt+Q. Done once the new xmonad has set its status again."""
        self.x._run("xprop", "-root", "-remove", "_XMONAD_LOG")
        self.x.sandbox.run("/usr/bin/xmonad", "--restart")
        wait_for(lambda: self.x.root_prop("_XMONAD_LOG"), 15, what="xmonad to restart")
        time.sleep(0.2)

    def log_text(self):
        return (self.x.sandbox.root / "xmonad.log").read_text()

    def stop(self):
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            os.killpg(self.proc.pid, signal.SIGKILL)
        self.errlog.close()


# ---------------------------------------------------------------- key bindings

def xmonad_source():
    return (REPO / "xmonad" / "xmonad.hs").read_text()


def bindings():
    """Every literal key binding in xmonad.hs, in order:
    (key, description, kind, payload); kind "run" has the shell command as
    payload, kind "action" the Haskell expression."""
    src = xmonad_source()
    consts = dict(re.findall(r'^(\w+)\s*=\s*"([^"]*)"\s*$', src, re.M))
    out = []
    for m in re.finditer(r'\(\s*"([^"]+)"\s*,\s*run\s+"([^"]*)"\s+("(?:[^"\\]|\\.)*"|\w+)', src):
        key, name, cmd = m.groups()
        cmd = cmd[1:-1] if cmd.startswith('"') else consts.get(cmd, cmd)
        out.append((key, name, "run", cmd))
    for m in re.finditer(r'^\s*\(?\s*[\[,]\s*\("([^"]+)",\s*addName\s+"([^"]*)"\s+(.*)\)\s*$', src, re.M):
        key, name, action = m.groups()
        out.append((key, name, "action", action.strip()))
    return out


XDO_NAMES = {"[": "bracketleft", "]": "bracketright", ";": "semicolon", "'": "apostrophe",
             "`": "grave", ",": "comma", ".": "period", "/": "slash"}


def xdotool_key(key):
    """xmonad's EZConfig notation ("M-S-<Return>", "M4-]") as xdotool's."""
    mods = {"M": "alt", "M1": "alt", "M4": "super", "S": "shift", "C": "ctrl"}
    parts = key.split("-")
    *ms, k = parts if not key.endswith("-") else parts[:-2] + ["-"]
    k = k[1:-1] if k.startswith("<") and k.endswith(">") else XDO_NAMES.get(k, k)
    k = {"Space": "space"}.get(k, k)   # EZConfig's <Space> is X's "space"
    return "+".join([mods[m] for m in ms] + [k])


# ---------------------------------------------------------------- key dump

MODS = {"Shift": 1, "Ctrl": 4, "Alt": 8, "Super": 64}


def key_dump():
    """Builds tests/haskell/KeyDump.hs against xmonad.hs (as module Config)
    and returns (final, named): the (mask, keysym) pairs xmonad really grabs,
    and myKeys' own as {(mask, keysym): cheat-sheet line} plus their count."""
    final, named, count = set(), {}, 0
    for line in _key_dump_lines():
        if line.startswith("SHEET "):
            continue
        kind, mask, sym, *rest = line.split(" ", 3)
        if kind == "KEY":
            final.add((int(mask), sym))
        else:
            named[(int(mask), sym)] = rest[0] if rest else ""
            count += 1
    return final, named, count


SHEET_MODS = (("M4-", "Super+"), ("M1-", "Alt+"), ("S-", "Shift+"), ("C-", "Ctrl+"))


def cheat_sheet():
    """The cheat sheet as xmonad.hs's showSheet writes it to
    $XDG_RUNTIME_DIR/xmonad-keys.txt (the help windows read that file)."""
    out = []
    for line in _key_dump_lines():
        if not line.startswith("SHEET "):
            continue
        line = line[6:].replace("\\n", "\n")
        if line and not line.startswith(">>"):   # showSheet's pretty, headings too
            key, _, rest = line.partition(" ")
            name = ""
            while mod := next(((m, n) for m, n in SHEET_MODS if key.startswith(m)), None):
                name, key = name + mod[1], key[len(mod[0]):]
            line = (name + key).ljust(24) + rest.lstrip(" ")
        out.append(line)
    return "\n".join(out) + "\n"


def _key_dump_lines():
    d = CACHE / "keydump"
    (d / "build").mkdir(parents=True, exist_ok=True)
    config = "module Config where\n" + xmonad_source()
    for name, text in (("Config.hs", config),
                       ("KeyDump.hs", (TESTS / "haskell" / "KeyDump.hs").read_text())):
        p = d / name
        if not p.exists() or p.read_text() != text:   # unchanged: ghc skips the rebuild
            p.write_text(text)
    r = subprocess.run(["/usr/bin/ghc", "--make", "-O0", "-v0", "-i" + str(d),
                        "-outputdir", str(d / "build"), "-o", str(d / "keydump"), str(d / "KeyDump.hs")],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError("KeyDump failed to build:\n" + r.stdout + r.stderr)
    return subprocess.run([str(d / "keydump")], capture_output=True, text=True, check=True).stdout.splitlines()


# ---------------------------------------------------------------- CPU use

TICK = os.sysconf("SC_CLK_TCK")


def session_cpu(sid):
    """CPU seconds used so far by every process in session sid, counting
    the children they have already reaped (short-lived commands)."""
    total = 0
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            data = stat.read_text()
        except OSError:
            continue
        f = data[data.rindex(")") + 2:].split()   # f[0] is field 3 (state)
        if int(f[3]) == sid:
            total += sum(int(v) for v in f[11:15])   # utime stime cutime cstime
    return total / TICK


def cpu_share(sid, seconds):
    """Share of one core that session sid uses over the next `seconds`."""
    before = session_cpu(sid)
    time.sleep(seconds)
    return (session_cpu(sid) - before) / seconds
