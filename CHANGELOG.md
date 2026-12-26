# Changelog

The current version is in `VERSION`; each version is also a git tag, `vX.Y.Z`.
The last number goes up for fixes, the middle one for new features or keys,
the first for big changes (a new bar, another window manager). A full review
is stamped with a `review/YYYY-MM-DD` tag on the commit it left behind, and
recorded in `.claude/reviews/`: the next review starts from there.

## 1.17.0 — 2026-12-26

- The Fn keys work on the lock screen: volume, mute, microphone, brightness (hold them to
  go on) and play / pause / next / previous. i3lock takes the whole keyboard, so they did
  nothing there.
- Their pop-ups show on the lock screen, in the corner where they always are, the keyboard
  light's too. That one came up only after unlocking. What is playing isn't
  named while locked.
- The README's film is of the real screen, with the frost and the blur
  (`tests/shoot_tour.py`; it asks first, and paints over the address, the Wi-Fi's name
  and the tray).

## 1.16.1 — 2026-12-26

- `get.sh` no longer shows git's warning that the release's tag "is not a commit!"; a
  download cut off halfway goes on when you run it again.
- GitHub's workflows use `actions/checkout@v7`: v4 needs a Node.js that GitHub is dropping.

## 1.16.0 — 2026-12-26

The setup has a name, **frostmonad**, and one command that installs it:

- `get.sh` gets the latest release, and `install.sh` asks a few questions the first
  time (layouts, place, browser, colours, optional parts, font, session), each with
  its answer ready. It lists what it will do before it changes anything. `--setup`
  asks again; without a terminal, with `--no-apt` or with settings of your own there
  are no questions.
- `--font` gets the icon font, checked against a known checksum. `--session` makes
  XMonad the session you log in to; `--uninstall` puts both back.
- After those questions the help window opens by itself at the first login, once.
- `THEME` in `config/settings`: purple (as before), blue, green, red, or four colours
  of your own, for the borders, bar, pop-ups, terminal and our windows.
- **Alt+Ctrl+T**, a panel for it, like the night light's: a ready-made theme, or your own
  colour with a slider. Enter changes the whole desktop in ~3 s (`xm-theme set` does it).
- Small screens, from 1280×800: the bar leaves out what doesn't fit (it cut off the
  clock) and the help window shrinks to fit (it was cut off).
- The tests run on GitHub for every push and pull request.
- The README has a short film (`tests/shoot_tour.py`), and says what Wayland means for it.

## 1.15.0 — 2026-12-26

- Five wallpapers come with the setup: photos by Wolfgang Hasselmann (Unsplash),
  scaled to 4K, in `config/wallpapers/`. `install.sh` puts the ones you don't have
  into `~/Pictures/Wallpapers`; one you deleted doesn't come back.
- The red tree is the default: a first login was black until you picked one.
- The README starts with a picture of the real desktop (`docs/first-screen.jpg`, the
  network's name and address blurred); the tiled windows (`docs/desktop.jpg`, was
  `.png`) are under Windows.

## 1.14.0 — 2026-12-26

Made for other people to use, too:

- What is yours is in one file, `config/settings` (git ignores it; made from
  `config/settings.example`): keyboard layouts, XKB options, the night light's
  place, the programs on Super+letter. Empty: the system's layouts, the time
  zone's city.
- `install.sh` leaves out what changes the system beyond this desktop, unless
  `EXTRAS` in `config/settings` or an option asks for it: `--amd` (amdgpu in the
  initramfs), `--login-screen`, `--net-panel` (sudo without a password for its
  helper), `--battery-off` (UPower at 1%).
- New, optional: the keyboard light is on (33%) while you type the disk password
  (`--kbd-light`, ASUS laptops). Its driver loaded only after the unlock.
- `./install.sh --uninstall` takes everything out and puts the `.bak-DATE` files
  back. A system file of yours is backed up too now (localectl writes one of the
  same name), and so is a link, which was deleted.
- It stops before changing anything on another system than Ubuntu 26.04
  (`--force` tries anyway), and names a missing font or program.
- The bar leaves out a make of graphics card this machine doesn't have, and the
  battery on a computer without one; the CPU temperature works on Intel too.
- The bar no longer stays empty on a computer without Bluetooth (`bluetoothctl`
  waited for good, and the bar with it).
- In a virtual machine picom runs without OpenGL (no frost or blur): with it
  new windows such as the help window never showed. No radio, no error in the journal
  every 5 s.
- Licence: BSD-3-Clause. The README starts with a picture (`tests/shoot_desktop.py`),
  how to install and how to undo it. A pushed version tag becomes a GitHub release.
- Tests: two about the bash history had never run (they came after the file's end).

## 1.13.1 — 2026-12-26

- After a screenshot with Flameshot the keys go to the focused window again.
  They went to whatever lay under the mouse: the workspaces (Super) didn't
  close on Escape after a picture of them, unless the mouse was over them.

## 1.13.0 — 2026-12-26

- One bash history for every terminal: each command is kept as soon as it's done
  (not when its terminal closes), with its time, and without a limit. Ctrl+R
  searches all of it with fzf, newest first; ↑ keeps to the terminal's own.
  `install.sh` adds one line to `~/.bashrc` and copies the old `~/.bash_history`
  into the new file, `~/.local/state/bash/history`, once. New package: fzf.

## 1.12.0 — 2026-12-25

- Experimental: the logo over a loading program is no longer drawn and undrawn.
  It stands there faintly, and its three colours light up one after the other;
  once the program is there it finishes its round, then fades. Back to the pen:
  `LOADING = "drawn"` in `xm-logo`. Login, log out, reboot and shut down keep it.
- LibreWolf's private windows (Firefox's too) open without the logo and are never
  held: they are nearly empty and stay so. They leave no line in the log either.
- Programs that look loaded and aren't are looked at only once they have painted:
  LibreWolf passed for full after 60 ms, before anything was in its window, and
  its frost went too early.
- Tests: the live check of the frost looks beside the logo, not under it.

## 1.11.0 — 2026-12-25

- Programs that look loaded and aren't (Firefox, GIMP, FreeTube, LibreWolf after a
  boot: their window is drawn, nearly empty, 1-2 s before anything is in it) keep
  the frost, with the logo from the start, until something is there; 8 s at
  most. `xm-loading` learns which they are from its log: a new one opens empty
  once, and is held from then on. Claude has the logo from the start too.
- Experimental, off: the logo over every program as it starts (`SIGN_ALL` in
  `xm-loading`).
- The logo is no longer cut off half drawn: once the program is there its frost
  goes at once, as before, and the logo finishes the drawing or undrawing it is
  in, then fades. 1.5 s at most; clicks go through it.
- The workspaces (Super): the one you had just left sometimes showed its programs'
  names in place of its picture.

## 1.10.2 — 2026-12-25

- The workspaces (Super): a tap of Super while they fade out, or just after you
  went to one, opens them again. It did nothing for ~0.25 s after Escape and
  ~50 ms after going.
- Tests: the jump zoom looks up to three times (picom sometimes drew its first
  frame late, and that stopped a push) and runs with those that count frames.

## 1.10.1 — 2026-12-25

- The workspaces (Super): a click on one at a side no longer goes there at once.
  It comes to the middle first, opaque, and the next click or Enter goes. The
  mouse over one at a side gives it the same bright frame as in the middle.

## 1.10.0 — 2026-12-25

- A program slow to start shows it is on its way: frosted for 0.8 s, its window
  gets the Haskell logo, drawn and undrawn until the frost goes, with GHCi's
  prompt under it: `λ> :load Claude`. Quicker starts look as before.
- The welcome and goodbye screens have the same: the logo as wide as its prompt
  (about 230 px at 1080, it was 384), and `λ> :load xmonad`, `:quit xmonad` (log
  out), `:reload system` (reboot) or `:quit system` (shut down) in place of
  "Shutting down" and no words at login. Pop-ups keep the plain words.
- The logo and its prompt are one file, `xm-logo`; an install that changes it
  replaces the running `xm-loading` at Alt+Q too.
- The net panel no longer flashes for a frame as it opens (about 1 time in 20).
  It gets its rows while still hidden, and picom's animation for a new size showed
  it at full strength. A window still loading keeps its frost the same way when
  another one opens beside it.
- The workspaces (Super) are a ring in place of the 3 x 3 grid, in under a third
  of its space (1217 x 270 px at 1080, it was about 1470 x 900): the one you are on
  and the next in the middle, the ones before and after them smaller and
  see-through at the sides. ← → pick, and turn it past the middle; so do the wheel
  and two fingers. Over each workspace its programs, `1 :: [Claude, LibreWolf]`,
  and under them what Enter does, `λ> windows $ W.view "3"`.

## 1.9.0 — 2026-12-25

- Shut down, reboot and log out close every window first, on every workspace,
  as Alt+Shift+C does: each puffs away, then the goodbye screen comes. Before,
  a shut down stopped X at once and every program ended there and then. Slow ones
  get their time: 10 s to close their windows (a pop-up says which one is waited
  for), then 10 s to finish under the goodbye screen (LibreWolf takes ~5), then
  they are told to quit. If the shut down would be refused (an upgrade is
  running), nothing is closed.
- Two windows closing at the same moment both puff: the second one's puff was
  lost now and then, always if its program hid it before quitting. (Alt+Q once
  after the install.)
- Claude on a weak connection, as right after a boot, stays frosted until its
  page is there (60 s at most, it was 10: about one start in five took longer,
  and showed a bare white window). Offline its error shows at once, as before.
- LibreWolf or Claude left for another workspace while it opens is still frosted
  when you come back: it came back bare, half loaded.
- Shut down and reboot: the Haskell logo is undrawn again. It stood there whole
  until the power went: its animation started once the shut down was under way,
  but X stops ~25 ms into that, and the panel keeps the last frame for the ~6 s
  left. Now the logo is undrawn first, then the shut down starts.

## 1.8.1 — 2026-12-25

- The night light panel disappeared twice, with a blink: it faded out, then a
  frost puff came in its place. The `xm-loading` running since login didn't
  know the new panel, and Alt+Q left it running. Now Alt+Q after an install
  replaces it.
- The net panel closed about a second after it opened came back at full
  strength for a frame in its fade out: its first numbers widened it just
  then. It no longer changes while it closes.
- Tests: every glass window appears once and disappears once, whichever way it
  is closed, through a real picom (`test_glass.py`).

## 1.8.0 — 2026-12-25

- Alt+Ctrl+Z: a night light panel. Pick a profile (Soft 4000 K, Warm 3400 K,
  GNOME 2700 K, Candle 2000 K) or set your own warmth and brightness, and the
  hours: sunset to sunrise, all day, or set times. The screen shows a colour as
  you pick it; Enter keeps it, Escape puts the old one back. Nothing changes
  until then: 2700 K from sunset to sunrise.
- Night light turned off fades out in 2 s (gammastep's own took 4 s), and a
  monitor plugged in no longer makes the screen go to daylight and back.

## 1.7.1 — 2026-12-25

- Claude stays frosted until its page is there (10 s at most). Its window is
  empty for 1.2-5.5 s, longest at the first start after a boot, and the frost
  went at 0.3 s: over a blank window, then its old size drawn in a corner.
- Every window's opening is logged in `~/.local/state/xm-loading.log` (what
  drew when, no titles); "EARLY" marks a frost that went before the program
  was there. For artifacts seen now and then.
- The charger pulled out (or put in) while the laptop was off switches the
  power profile at login: the old one came back, balanced on battery.
- The workspaces overview has no line of key hints under it.

## 1.7.0 — 2026-12-24

- Super on its own (a tap) shows all nine workspaces in small, as they looked
  when you left them: arrows pick, Enter or a click goes there, Escape or
  Super stays (`xm-overview`). Super+letter works as before.
- Alt+Ctrl+↑: back to the last workspace, and again to flip between the two.
- Battery: at 2% a pop-up counts 60 s down, then the laptop shuts down through
  the goodbye screen; plugging in calls it off. UPower cut the session off
  there 20 s after a silent 2%; it is the net under it now, at 1% (needs
  `./install.sh`, with sudo).
- A headset's battery: a pop-up at 15%, a critical one at 5%.
- Right click on the bar's volume: pick the sound output.
- Alt+Shift+A: keep awake, no dimming or locking until it is off again or the
  session ends.
- Monitors: one plugged in without a saved profile goes right of the laptop's;
  pulled out, the laptop's screen comes back on. Autorandr did nothing then:
  after "External only" the screen stayed dark.
- `./install.sh --check`: what is installed differs from the repo, and which of
  the session's programs aren't running. An unknown option stops it (it
  installed everything).
- Wi-Fi: a saved network with ":" in its name is found again.
- Tests: nothing a test started outlives it (xmonad's late "copyq" started the
  real CopyQ, which left its warnings as files in `tests/`); a second
  `tests/run` waits for the first; the splash test that failed half the time
  counts looks instead of time; an X error xmonad makes fails the test. New:
  the Wi-Fi and Bluetooth menus, the Wi-Fi password agent, `~/.xsessionrc`, a
  monitor going away, `install.sh`'s backups and failed build.

## 1.6.0 — 2026-12-24

- Experimental: the Haskell logo is drawn at login. A pen of light traces the
  outline of each shape and the purple washes in behind it (1.2 s; it faded in
  over 0.4 s). The welcome screen stays until the drawing is done (it was 1 s
  at least). Log out, reboot and shut down play it backwards (0.8 s, as the
  fade out before it).

## 1.5.1 — 2026-12-24

- A pop-up stays in view when a window opens: a program that raises its window
  as it shows it covered the pop-up. The frost puff of a closing window goes
  under it too.

## 1.5.0 — 2026-12-24

- The lock screen shows the keyboard layout, Caps Lock and Num Lock, and
  Super+Space switches the layout there. It starts in gb with Caps Lock off:
  it meant to, but stayed in the layout in use, so locked in ru no password
  worked and only a reboot helped.
- Dimming fades smoothly in 0.3 s, and back up the same way (was 9 steps down,
  and at once back up).
- No volume, Wi-Fi or Bluetooth pop-ups blinking in the first 10 s of a login;
  the bar still follows.
- A new window is plain frost until its program has drawn all of it. LibreWolf
  first draws itself at its last size: at its first start after login that was
  a blurred, jerky zoom.
- Log out brings the login screen at once. It hung for 90 s on a black
  console: `loginctl terminate-session` also stopped GDM's own process, which
  got stuck. Now the programs close under the goodbye screen (5 s at most),
  then xmonad exits.
- At login the bar, the tray and CopyQ start once the welcome screen is gone,
  which leaves sooner (it waited for CopyQ). The bar's frost flashed as a
  white strip under it.
- No flashes over the welcome and goodbye screens: a pop-up showed over them
  for up to 0.1 s, and the end of a session dropped to
  black, then the console.
- At login the welcome picture comes up out of the black in 0.3 s (it popped
  on). X takes ~1.4 s to start, with nothing on screen.
- The bar and tray open as they close, backwards: their puff builds up over
  the wallpaper, and from its strongest they fade in over it. The light frost over the
  nearly black bar was grey.
- btop (a click on the bar's CPU or memory) stays frosted until btop itself has
  drawn, 4 s at most. Waking the NVIDIA card takes it up to 1.7 s, and the
  frost went after 0.6 s, over an empty terminal.
- Alt+Tab during a fullscreen video shows the window you go to over the video;
  on the video again, the video is in front, still fullscreen. The window
  grows over it and shrinks away. The mouse passing over the video changes
  nothing; a click on it goes back. A window that opens meanwhile shows over
  the video too: it was hidden behind it, with the keyboard in it.
- Going to a window from a pop-up (a click, or Alt+A) zooms it in, from 85%.
- Tests: `tests/run --live` shows a pop-up with the time your settings are
  back, and another once they are. Ctrl+C puts them back too: it left the
  check under way as it was. Two checks no longer fail in a terminal inside
  the Claude app, which blocks a signal (SIGUSR1) the scripts use.

## 1.4.0 — 2026-12-24

- Num Lock is on after login (`xm-kbd numlock`, run once by xmonad).
  Alt+Q leaves it as you set it.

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
