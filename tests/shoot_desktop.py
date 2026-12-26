#!/usr/bin/python3
"""Redraws docs/desktop.jpg, the README's picture of tiled windows.

    python3 tests/shoot_desktop.py

Your xmonad.hs with the real bar, picom and terminals, in a hidden X server
(Xvfb): nothing appears on your screen, and nothing of yours is in the
picture. The network, its name and the address are made up (stubs), the
wallpaper is the setup's default one, the terminals show files of this repo.
Not a test (no test_ prefix): tests/run never runs it.
"""
import contextlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PIL import ImageGrab

from xmtest import REPO, SCREEN, Sandbox, Xmonad, Xvfb, wait_for

WALLPAPER = REPO / "config/wallpapers/wolfgang-hasselmann-oMzSc49KxvA-unsplash.jpg"
OUT = REPO / "docs" / "desktop.jpg"
SAYS = {   # what the bar's scripts print: their own icons and colours
    "xm-gpu": "<fc=#ff7b72>AMD</fc>   7%  <fc=#76b900>NV</fc> <fc=#555555> zzz</fc>  ",
    "xm-temp": "<fc=#bbbbbb> 48°</fc>",
    "xm-charge": "<fc=#888888>/80</fc>",
    "xm-net": "<fn=1><fc=#f778ba>\U000F01DA</fc></fn> 1.2MB/s <fn=1><fc=#f778ba>\U000F0552</fc></fn>  84KB/s",
    "xm-ip": "<fn=1><fc=#a5d6ff>\U000F0A60</fc></fn> 192.0.2.17",   # an address for examples (RFC 5737)
    "xm-wifi": "<fn=1><fc=#79c0ff>\U000F0928</fc></fn> lambda-net",
    "xm-bt": "<fn=1><fc=#79c0ff>\U000F00AF</fc></fn>",
}
ROOT = {   # and what the others put on the root window
    "_XM_VOL": "<fn=1><fc=#d2a8ff>\U000F057E</fc></fn>  40%",
    "_XM_MIC": "<fn=1><fc=#7ee787>\U000F036C</fc></fn>",
    "_XM_DND": "<fn=1><fc=#f2cc60>\U000F009A</fc></fn>",
    "_XM_POWER": "<fc=#7ee787>\U000F05D1</fc>",
    "_XMONAD_TRAYPAD": " ",
}
SHOWN = ("sed -n '/^myKeys ::/,/^      ^++^ section \"Tools\"/p' xmonad/xmonad.hs",
         "cat xmonad/build", "cat config/picom/frost.glsl")


def terminal(sb, x, i, cmd):
    """The i-th terminal, showing what cmd prints."""
    sb.popen("terminator", "-u", "-T", cmd.split()[-1], "-x", "sh", "-c",
             f"printf '\\033[1;35mλ>\\033[0m {cmd.split()[-1]}\\n'; {cmd}; sleep 60",
             cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for(lambda: len(x._run("xdotool", "search", "--onlyvisible", "--class", "terminator").stdout.split()) >= i,
             15, what=f"terminal {i}")


@contextlib.contextmanager
def stage(size, real):
    """A hidden screen with the wallpaper, picom and the bar's made-up values,
    ready for xmonad: (sandbox, X server)."""
    sb = Sandbox(real=real)
    x = None
    try:
        for name in ("xmobar", "terminator"):
            sb.unstub(name)
        for name, says in SAYS.items():
            (sb.root / name).write_text(says + "\n")
            sb.stub(name, f"#!/bin/sh\ncat '{sb.root / name}'\n")
        config = sb.home / ".config"
        shutil.copytree(REPO / "xmonad/xmobar", config / "xmobar")
        for d in ("terminator", "gtk-3.0"):
            shutil.copytree(REPO / "config" / d, config / d)
        fonts = subprocess.run(["fc-list", "JetBrainsMono Nerd Font", "file"], capture_output=True, text=True).stdout
        for f in fonts.split(":"):   # this home has none
            if f.strip():
                (sb.home / ".local/share/fonts").mkdir(parents=True, exist_ok=True)
                shutil.copy(f.strip(), sb.home / ".local/share/fonts")
        x = Xvfb(sb, size)
        sb.run("feh", "--bg-fill", WALLPAPER, check=True)
        for name, value in ROOT.items():
            sb.run("xprop", "-root", "-f", name, "8u", "-set", name, value, check=True)
        sb.popen("/usr/bin/picom", "--config", REPO / "config/picom/picom.conf", "--backend", "xrender",
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        yield sb, x
    finally:
        if x:
            x.stop()
        sb.cleanup()


def main(size=SCREEN, out=OUT, key=None):
    """size and key (one to press at the end) are for looking at other screens:
    python3 tests/shoot_desktop.py 1280x800 /tmp/small.png alt+slash"""
    with stage(size, ("xm-bar", "xm-keys-hold")) as (sb, x):
        wm = Xmonad(x)
        try:
            for i, cmd in enumerate(SHOWN, 1):
                terminal(sb, x, i, cmd)
            time.sleep(4)   # the bar's first values, the last window's fade
            if key:
                x.key(key)
                time.sleep(2)
            out.parent.mkdir(exist_ok=True)
            ImageGrab.grab(xdisplay=x.display).convert("RGB").save(out, quality=90, optimize=True)
        finally:
            wm.stop()
    print(f"{out}: {out.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    if sys.argv[1:]:
        main(tuple(map(int, sys.argv[1].split("x"))), Path(sys.argv[2]), *sys.argv[3:4])
    else:
        main()
