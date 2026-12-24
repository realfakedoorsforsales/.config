# Changelog

The current version is in `VERSION`; each version is also a git tag, `vX.Y.Z`.
The last number goes up for fixes, the middle one for new features or keys,
the first for big changes (a new bar, another window manager). A full review
is stamped with a `review/YYYY-MM-DD` tag on the commit it left behind, and
recorded in `.claude/reviews/`: the next review starts from there.

## 1.3.0 — 2026-12-24

- Pop-ups: a left click does what the program offers (Telegram opens the
  chat) and closes it; it only closed before. Alt+A goes to the program of
  the latest pop-up that came from one, on any workspace, also after the
  pop-up has gone; Telegram and Claude closed to the tray are started again
  (`xm-popjump`).
- The bar's volume, microphone, do-not-disturb bell and power profile are
  put on it when they change (root window properties) instead of asked for
  every 1-5 s: the bar's scripts used ~3.6% of a core here, about half of
  it on these.
- `xm-events`: Bluetooth devices from BlueZ's own signals instead of
  `bluetoothctl` every 5 s (half of its CPU); the charger and the power
  profile checked every second (bash reading the files, no process
  started). xmonad starts it on every restart too: a copy that died comes
  back.
- Tests: pyflakes checks the Python scripts, as shellcheck does the bash
  ones (needs `python3-pyflakes`, which `install.sh` installs). The README
  no longer states a test count that went stale. pyflakes found two
  unused names (`xm-wifi-agent`, `test_splash.py`), now gone.
- The bar config: the old commented-out network monitor block is gone.

## 1.2.0 — 2026-12-24

- Welcome screen: the Haskell logo comes up out of the login screen's
  picture (0.4 s, smooth) instead of appearing at once; the screen leaves
  only once it is fully up.
- Log out, reboot and shut down: once the action is under way, the logo
  dims away into the blurred screen (0.8 s); "Shutting down" (or "Logging
  out", "Rebooting") stays.

## 1.1.0 — 2026-12-24

- Three-finger swipe on the touchpad: previous / next workspace (fingers
  left: the next one). `xm-gestures` takes the swipes from X itself
  (XInput 2.4), so it needs no access to `/dev/input`; a pop-up if it
  can't have them. The help window shows it with the workspace keys.

## 1.0.1 — 2026-12-24

- The pre-push hook tests each commit once: a branch and two tags on one
  commit ran the tests three times (an annotated tag's sha is the tag's own).
- A test left its child process running (a warning in the output).

## 1.0.0 — 2026-12-24

The first version: the setup as it stood after its first full review (eight
lens reviewers over the whole code at `b78879b`, a refuter on every finding:
36 confirmed and fixed, 7 refuted; `.claude/reviews/2026-12-24.md`).

- Dimming: a video in GNOME's Video Player or Celluloid in a window keeps the
  screen on; Alt+Z pressed twice during its fade no longer loses the brightness.
- Workspaces: Ctrl+Alt+arrows never step onto the drop-down terminal's hidden
  workspace. Alt+Shift+Q logs out like the session menu.
- New pop-ups: wallpaper change, display layout change, and the microphone,
  Bluetooth on/off and power profile changed elsewhere.
- Login and install: the build rebuilds after a GHC or library upgrade or when
  the binary can't start; `install.sh` installs xmonad, its libraries, dmenu
  and Terminator, and stops if xmonad doesn't build; a deleted wallpaper no
  longer leaves the desktop black; the welcome screen can't get stuck.
- Help window and net panel: visible when brought from the other monitor, not
  closed by a held key's repeats, not killed by a second start while loading.
- Smaller: the media title's "&", the battery's "100%%", the net field's width
  past 100 MB/s, the USB icon for an empty card reader, the tray after Alt+Q.
- Tests: 283 (were 238). `xm-events` tested on a fake `/sys`; a broken test
  file fails `tests/run`; `--live` always asks; the pre-push hook builds from
  its own cache copy; two flaky tests made steady.
