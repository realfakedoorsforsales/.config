#!/usr/bin/python3
"""Redraws docs/help-window.png, the README's picture of the help window.

    python3 tests/shoot_help.py

Builds the cheat sheet from xmonad.hs (as xmonad writes it), shows it with
xmonad/bin/xm-keys-hold in a hidden X server (Xvfb) and saves the window. Nothing
appears on your screen. The PNG keeps a hash of the sheet it shows, so
test_static.py fails when a key changes and the picture doesn't.
Not a test (no test_ prefix): tests/run never runs it.
"""
import hashlib
import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path

from PIL import Image, PngImagePlugin

from xmtest import BIN, REPO, Xvfb, cheat_sheet

OUT = REPO / "docs" / "help-window.png"
HASH_KEY = "cheat-sheet-sha256"

# xm-keys-hold as it is, except that it doesn't wait for held keys and saves
# its own window a second after showing it, then quits.
SNAP = '''    win.show_all()

    def snap():
        w = win.get_window()
        Gdk.pixbuf_get_from_window(w, 0, 0, w.get_width(), w.get_height()).savev(
            sys.argv[2], "png", [], [])
        Gtk.main_quit()
        return False
    GLib.timeout_add(1000, snap)
'''


def sheet_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def shot_hash(path=OUT):
    """The sheet hash the picture was drawn from (None if there is none)."""
    try:
        with Image.open(path) as im:
            return im.text.get(HASH_KEY)
    except FileNotFoundError:
        return None


def main():
    sheet = cheat_sheet()
    src = (BIN / "xm-keys-hold").read_text()
    for old, new in (("def still_held():\n", "def still_held():\n    return True\n"),
                     ("    win.show_all()\n", SNAP)):
        if old not in src:
            sys.exit(f"shoot_help: xm-keys-hold changed, can't find {old.strip()!r}")
        src = src.replace(old, new, 1)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "sheet.txt").write_text(sheet)
        (tmp / "viewer.py").write_text(src)
        x = Xvfb(types.SimpleNamespace(env={**os.environ, "XDG_RUNTIME_DIR": str(tmp)}))
        try:
            subprocess.run([sys.executable, tmp / "viewer.py", tmp / "sheet.txt", tmp / "raw.png"],
                           env=x.sandbox.env, check=True, timeout=30)
        finally:
            x.stop()
        meta = PngImagePlugin.PngInfo()
        meta.add_text(HASH_KEY, sheet_hash(sheet))
        OUT.parent.mkdir(exist_ok=True)
        Image.open(tmp / "raw.png").convert("RGB").save(OUT, pnginfo=meta, optimize=True)
    print(f"{OUT.relative_to(REPO)}: {OUT.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    main()
