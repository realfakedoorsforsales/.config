# frostmonad

**A light, frosted-glass XMonad desktop for Ubuntu.**

![The empty desktop: a photo of a red tree under a grey sky, the bar along the bottom](docs/first-screen.jpg)

A tiling desktop that stays out of the way: xmonad arranges the windows, xmobar is
the bar, dunst shows a pop-up for every change, and a handful of small `xm-*`
scripts do the rest. New windows open through frosted glass.

![A short film: three terminals open through frosted glass and tile, the layout changes, a picture opens on the next workspace, then the workspaces in small, the help window, the theme panel, a volume pop-up, and a window closing in a puff](docs/tour.gif)

<sub>Filmed on the real screen, in the red theme. The address and the Wi-Fi's name on the bar are made up, the tray is left out.</sub>

It began as one person's setup for one laptop: use it whole, or borrow what you like
([BSD-3-Clause](LICENSE)).

| | |
|---|---|
| **Runs on** | Ubuntu 26.04 Desktop, X11 (the installer stops on another release; it counts on what Ubuntu's desktop brings: GDM, NetworkManager, BlueZ, PipeWire) |
| **Screen** | from 1280×800; below 1850 px wide the bar leaves out the address, the Wi-Fi's name and more, and the help window shrinks to fit |
| **Used daily on** | Asus Zenbook UM535QE, AMD + NVIDIA graphics (PRIME on-demand) |
| **Installed, used and removed again on** | a clean Ubuntu 26.04 in QEMU (no frost or blur in a virtual machine) |
| **Not tried on real hardware** | Intel or NVIDIA alone, desktop computers, other laptops' Fn keys |
| **Keyboard** | the shortcuts are laid out for US and UK keyboards: where ``[ ] ; ' / ` `` need Shift or AltGr (German, French…) some are awkward; they are all in `xmonad.hs` |
| **Not Wayland** | xmonad needs X11. Ubuntu's own session no longer uses it, but still packages it; should Ubuntu drop X11, this ends there |

[Install](#install) · [Keys](#keys) · [Bar](#bar) · [Windows](#windows) ·
[Bash history](#bash-history) · [Scripts](#scripts) · [Tests](#tests) · [First session](#first-session-checks)

The version is in [`VERSION`](VERSION) (also a git tag, `vX.Y.Z`); what each one
changed is in [`CHANGELOG.md`](CHANGELOG.md).

## Install

Paste this into a terminal:

```bash
wget -qO- https://raw.githubusercontent.com/realfakedoorsforsales/frostmonad/main/get.sh | sh
```

It gets the latest release into `~/frostmonad` and asks a few questions: keyboard layouts,
where you are, browser, colours, optional parts, the icon font, and whether to log in to this
desktop from now on. Each has its answer ready, so Enter is enough. Then it lists what it
will do and asks once more; until then nothing is changed but `git` (if it was missing) and that
folder. At the end, log out and in again:
the help window opens by itself the first time.

<details>
<summary><b>The same by hand</b>, without running a script from the internet</summary>

```bash
sudo apt install git
```

```bash
git clone https://github.com/realfakedoorsforsales/frostmonad.git ~/frostmonad
```

```bash
~/frostmonad/install.sh
```

</details>

Ubuntu's own session stays beside it, behind the gear on the login screen.

- **Your own files are kept.** Whatever it replaces is moved to `NAME.bak-DATE` first.
- **Your answers** are in `config/settings`, a short file with comments. Change it and run
  `./install.sh` again, or have the questions again with `./install.sh --setup`. Colours are
  easier to pick with Alt+Ctrl+T.
- **The icon font** (*JetBrainsMono Nerd Font*, 6 MB) comes from its own GitHub releases and is
  checked against a known checksum. Later: `./install.sh --font`.
- **Five photos** by [Wolfgang Hasselmann](https://unsplash.com/@wolfgang_hasselmann) go into
  `~/Pictures/Wallpapers`; Super+S picks one, Super+] shows the next. Put your own beside them;
  one you delete stays deleted.
- **It adds** you to the group `video` (brightness keys without sudo) and one line to `~/.bashrc`
  ([bash history](#bash-history)).
- **To update,** paste the first command again.

### Optional parts

These change the system beyond this desktop. The questions offer the ones your computer has a
use for, and Enter leaves them out. They are `EXTRAS` in `config/settings`, or an option:

| Option | Does |
|---|---|
| `--net-panel` | the net panel (Alt+Ctrl+/) can read connections: a root-owned helper that anyone in the group `sudo` may run **without a password**. It takes no arguments and only reads |
| `--login-screen` | the login screen shows your wallpaper, blurred, for every user |
| `--battery-off` | at 1% battery the laptop powers off instead of hibernating |
| `--amd` | loads `amdgpu` before the disk password and rebuilds the initramfs. Only if AMD graphics start with a black screen |
| `--kbd-light` | the keyboard light is on (33%) while you type the disk password, then goes back to the level you last had. ASUS laptops only; rebuilds the initramfs |

Without `--battery-off` the session itself still shuts the laptop down at 2%, after a 60 s
countdown ([Bar](#bar)).

### Take it out again

Log in to Ubuntu's own session first, then:

```bash
./install.sh --uninstall
```

removes what was installed, in your home and in `/etc`, and puts your `.bak-DATE` files back.
A file you changed in place is kept as `NAME.changed-DATE`. The apt packages, your shell history
since (`~/.local/state/bash/history`) and the group `video` stay; it says so at the end.

### Change it

Edit in the repo (or in `config/settings`), never in `~/.config` or `~/.local/bin` directly. Then:

```bash
./install.sh --no-apt
```

copies everything into place and recompiles xmonad, without sudo. To see what differs from
the repo, and which of the session's programs aren't running, without changing anything:

```bash
./install.sh --check
```

<details>
<summary><b>What's where</b></summary>

```
xmonad/                    the XMonad environment
  xmonad.hs                keys, layouts, autostart, bar format
  build                    compiles with /usr/bin/ghc (ghcup's GHC lacks xmonad libs)
  xmobar/                  the bar: xmobarrc, icons/ (AMD and NVIDIA logos)
  bin/xm-*                 helper scripts (-> ~/.local/bin)
config/                    other programs' settings (-> ~/.config, ~)
  settings.example         what is yours: copied to config/settings, which git ignores
  dunst/  picom/           pop-ups; vsync against screen tearing, frost.glsl (frosted new windows)
  gammastep/               night light
  bash/history.bash        one history for every terminal, Ctrl+R (~/.bashrc loads it)
  terminator/              terminal colours: light, in the desktop's purples and colours
  autorandr/postswitch     after a monitor change: wallpaper, night light, bar, tray
  autostart/               keeps picom out of GNOME
  gtk-3.0/  gtk-4.0/       theme, icons, cursor, font for GTK apps (Yaru-magenta)
  xdg-desktop-portal/      GTK portal for the xmonad session (snap apps need it)
  x11/                     Xresources, cursor theme, ~/.xsessionrc, ~/.xinputrc
  wallpapers/              the photos that come with it, and whose they are
  system/                  installed with sudo, into /etc:
    xorg.conf.d/           touchpad, keyboard layouts
    udev/                  keyboard light and battery charge limit without sudo
    upower/                optional: at 1% battery, power off
    sbin/  sudoers.d/      optional: the net panel's root half (-> /usr/local/sbin), allowed without a password
    dracut/                optional: amdgpu from boot on; the keyboard light on at the disk password
    gdm/                   optional: the login screen: blurred wallpaper, ink-splash Ubuntu logo, the desktop's accent, 24 h clock
tests/                     tests/run, and shoot_*.py (make the pictures and the film in docs/)
hooks/pre-push             runs the tests before every push
.github/                   on GitHub: tests for every push and pull request; a tag vX.Y.Z becomes a release
get.sh                     the one command: gets the latest release, starts install.sh
install.sh                 the questions, apt packages + copy + recompile; --check, --uninstall
```

</details>

## Keys

**Alt** is xmonad's key (windows, layouts, system). **Super+letter** starts programs.
The programs in the picture (Telegram, Claude, LibreWolf) are the author's: yours are the
`PROGRAMS` in `config/settings`.
**Alt+/** shows every shortcut; Alt+/ again (or Escape) closes it.
**Alt+Ctrl+/** (or a click on the bar's net speeds) opens the net panel the same way:
speed per program, every connection with the host name the program looked up,
DNS lookups as they happen, and the ports open to the outside.

![The help window: every shortcut as keycaps, in Keyboard, Programs, Session, Tools, Windows, Layout, Workspaces, Monitors, Sound and light, Screenshots](docs/help-window.png)

- **Super+Space** goes back to the keyboard layout you used before, like Alt+Tab
  does for windows: tap it to flip between your two latest; keep Super down and
  press Space again to go one further back. A pop-up shows the layout (and the bar).
  Caps Lock shows a pop-up when it turns on or off.
- **Super** on its own (a tap) shows all nine workspaces in small, each as it looked when
  you left it. ← → ↑ ↓ pick one, Enter or a click goes there; Escape, Super again or a
  click beside it stays (Super once more, even while it fades out, opens it again).
  **Alt+Ctrl+↑** goes back to the last workspace, and again to flip between the two.
- **Alt+Ctrl+Z** opens the night light panel: 1-5 pick a profile (Soft, Warm, GNOME,
  Candle, or Custom with your own warmth and brightness), Tab goes to the next row and
  ← → change it, or use the mouse. The hours are sunset to sunrise, all day, or set
  times. The screen shows each colour at once, also by day; Enter keeps it (and turns
  night light on), Escape puts back what was there. Alt+Shift+Z turns it on or off.
- **Alt+Ctrl+T** opens the theme panel: 1-4 pick purple, blue, green or red, 5 or ← → a
  colour of your own. The panel shows each one at once; Enter gives it to the borders, bar,
  pop-ups, our windows and newly opened terminals (xmonad restarts, ~3 s, your windows stay),
  Escape leaves it. It is kept as `THEME` in `config/settings`, where you can also write four
  colours by hand.
- **Alt+Shift+A** keeps the screen awake: no dimming or locking until you press it again
  or the session ends (Alt+L still locks).
- **Alt+L** locks the screen. When xss-lock is running it asks logind to lock and
  xss-lock starts the locker; when it isn't, Alt+L starts the locker itself. The
  old Alt+X only did the first, so with xss-lock gone it did nothing.
  The lock shows your screen as it was, blurred; the login screen (boot, log
  out) shows your wallpaper, blurred and darker, and follows it when it changes,
  with Ubuntu's logo as a white ink splash at the bottom.
  The Fn keys work while locked: sound, microphone, brightness, keyboard light and
  play / pause / next, with their pop-ups in the same corner (never what is playing:
  anyone can read a lock screen).
- **Logging in** keeps that picture while the Haskell logo is drawn in the middle
  (1.2 s: a pen of light traces its outline, the purple washes in) and
  `λ> :load xmonad` is typed under it, as in GHCi, until
  everything the session starts is up (not the bar and tray; 15 s at most); then
  it fades out and the desktop comes into focus. The logo is as wide as the prompt
  under it, here and everywhere else it shows.
- **Workspaces** have no number keys: Super's overview, Ctrl+Alt+←/→, a three-finger swipe on the
  touchpad (fingers left: the next one, as the screen follows them), or click one on the bar.
- **Power key** opens the session menu: lock, suspend, log out, reboot, shut down.
  Alt+Shift+Q logs out the same way (ending only xmonad left its helpers running).
  No confirmation; Escape cancels. Log out, reboot and shut down first close every
  window, on every workspace, as Alt+Shift+C does (10 s at most; a pop-up says what is
  waited for), then show the goodbye screen: the screen fades out of focus (0.3 s), the Haskell logo and
  `λ> :quit system` (reboot: `:reload system`, log out: `:quit xmonad`) on it; programs still
  saving get up to 10 s more; the logo is undrawn
  (0.8 s), the drawing at login backwards, then it happens. If it
  fails, the screen comes back with a pop-up saying why.
- **Fn+F7** cycles the keyboard light 0 → 33 → 66 → 100% (the firmware does it;
  `xm-events` shows the pop-up).
- **Pop-ups**: a click on one does what its program offers (Telegram opens
  that chat and comes up), then closes it; right click closes them all.
  **Alt+A** goes to the program of the latest pop-up that came from one, on
  whatever workspace it is, also after the pop-up has gone; Telegram and
  Claude closed to the tray are started again, which brings them back.
- **Media keys** go through playerctl, with a pop-up of the track or state;
  mic mute turns the bar's microphone red.
- **PrtSc** keys use Flameshot; every shot is saved and on the clipboard (Ctrl+V).
- **Right Alt** is AltGr where your layout has one; `lv3:ralt_alt` in `XKB_OPTIONS`
  (`config/settings`) makes it a normal Alt, so Alt shortcuts work with either key.

The window is drawn from the descriptions in `xmonad.hs` (keys next to each other
with the same description share a line). After adding or changing a key, redraw
the picture (the tests fail until you do):

```bash
python3 tests/shoot_help.py
```

## Bar

**Left:** λ (opens dmenu), workspaces (click to switch), layout, focused program.
**Right**, in order:

| Field | Shows | Click |
|---|---|---|
| CPU | load and temperature (yellow from 70 °C, red from 85 °C) | btop |
| GPU | AMD load; NVIDIA `on` awake, `zzz` asleep, `off` disabled; a make you don't have isn't shown | |
| Memory | | btop |
| Network | download / upload speed | |
| IP | the active address | copies it |
| Wi-Fi, Bluetooth | network; device, with headset battery when reported | left: pick a network or device · right: radio on/off |
| USB | only while a drive is in | open, mount or eject |
| Volume | | left: mute · right: pick the output (speakers, headset) · scroll: up/down |
| Microphone | red while muted | mute on/off |
| Battery | `/80` while the charge limit is on | left: details (time left, power draw, health) · right: charge limit 80% ↔ 100% |
| Power profile | power-saver / balanced / performance | next profile |
| Bell | do not disturb, red while on | on/off |
| Keyboard layout | next to the clock | |
| Clock | | calendar; scroll for other months |
| Tray | | |

- During fullscreen video the bar and tray hide; **Alt+B** closes them or brings them back.
- **Alt+Tab** during fullscreen video shows the window you go to over the video, in its
  usual place (one at a time); on the video again, that is in front, still fullscreen.
  The window grows over it from 85% and shrinks away (0.25 s). The mouse passing over the
  video changes nothing; a click on it goes back to it.
- Volume, microphone, do not disturb and the power profile change on the bar the
  moment they change, wherever the change came from: nothing asks for them on a timer.
- **Battery:** a pop-up at 15% and a critical one at 5%. At 2% one counts 60 s down, then
  the laptop shuts down as from the session menu; plugging the charger in calls it off.
  (The battery's own electronics protect the cells; this is so your work is closed
  properly, as the last percents can go at once.) With `--battery-off` UPower powers off at 1%
  if that failed.
  A headset that reports its battery warns at 15% and 5% too.
- **Monitors:** plug one in and it goes right of the laptop's screen, pull it out and the
  laptop's comes back, unless a saved profile (Alt+Shift+D) says otherwise.
- **On a small screen** it leaves out, so that the clock stays in view: below 1850 px the IP
  address and the Wi-Fi's name (the icon stays), below 1550 px also the graphics card,
  temperature, a headset's battery and the month, below 1450 px the network speeds.
- Every field keeps its width (the IP, Wi-Fi name and headset battery are padded),
  so nothing shifts when a value changes.

## Windows

![Three terminals tiled side by side, the focused one with a bright purple border](docs/desktop.jpg)

- New windows open on the workspace you are on, always: no program has a workspace of
  its own, and a program asking to move itself (Firefox's session restore) is ignored.
- New windows tile, tall layout first. While the program starts, its window is frosted
  glass from the first moment: what was under the window, blurred, under a light tint,
  then, once it has drawn its whole window, the program showing blurred through it, then the frost fades away (0.25 s) once the program has drawn
  and paused 0.15 s; frosted at least 0.3 s (no blink), 2 s at most. Measured here:
  Terminator and LibreWolf come out after about 0.4-0.5 s, Telegram after 1.5 s.
  btop from the bar: once btop itself has drawn in its terminal, 4 s at most (it draws after
  0.05 s, or 1.5 s when it has to wake the NVIDIA card).
  Claude: plain frost until its page (or its "Couldn't connect") is there, 60 s at most: its window is
  empty for 1.2-5.5 s, longer on a weak connection.
  Left for another workspace while it opens, a window is still frosted when you come back in time.
  Frosted for 0.8 s, it shows the Haskell logo, its three colours lighting up in turn, with `λ> :load Claude`
  (or whichever program) under it. Once the program is there the frost goes at once, and the logo
  finishes its round before it fades (2 s at most; clicks go through it). Experimental: `LOADING = "drawn"`
  in `xm-logo` has it drawn and undrawn by the pen, as at login.
  A window too small for it stays plain.
  Some programs look loaded before they are: their window is drawn, nearly empty, and what it is to
  show comes 1-2 s later (Firefox, GIMP, FreeTube, LibreWolf after a boot). Those keep the frost, with
  the logo from the start, until something is there, 8 s at most. `xm-loading` learns which they are
  from its log: a new one opens empty once, and is held from then on. A browser's private window
  (LibreWolf, Firefox) is empty and stays so: the usual short frost, no logo, and nothing in the log.
  Experimental, off: the logo over every program as it starts (`SIGN_ALL` in `xm-loading`).
  The help window, the net panel, the night light, the theme and the workspaces are glass (see-through, blurred behind), so no frost:
  they stay hidden until GTK has drawn them, then fade in (0.2 s), blur and all.
- Menus and tooltips that draw their own rounded shadow (the Claude app's) get none from
  picom, which drew a second, square border around them; opaque menus keep it.
- Pop-ups stay above windows that open or close meanwhile.
- Closing a window: a frost puff where it was, blurring what is there and fading out
  (0.25 s); then the other windows move in. The bar and tray (Alt+B) close with
  a puff the same way, and open with that puff played backwards (0.25 s), once they
  have drawn, then fade in over it (0.3 s). The help window, the net panel, the night light and the theme fade
  out instead (0.2 s), blur and all. Switching workspaces has no frost or puff: the
  windows of the workspace you come to grow from 96% to full size (0.15 s).
  Changing or resetting the layout (Alt+Space, Alt+Shift+Space) zooms the same way:
  each window grows where it lands, frosted while it redraws at its new size (browsers
  take ~0.1 s), then sharp again by 0.2 s.
- Every window has a 3 px border, bright purple when focused and dark grey otherwise;
  a 6 px gap separates windows and the screen edge, even when a window is alone.
- Terminator and Claude ask for fullscreen when they open; here they tile.
  Video and browsers still go fullscreen: the window grows out of its tile to the whole
  screen and shrinks back into it, evenly (0.25 s), showing its old picture until it
  gets there, then the new one at once. Frosted meanwhile, like a window
  that opens, clearing by 0.55 s, so the browser redrawing the page in steps (white
  strips round it for ~0.45 s) happens under the frost (picom; other tiles changing
  size don't animate, apart from a layout change's zoom).
- Copy and paste: Ctrl+C / Ctrl+V in apps, Ctrl+Shift+C / Ctrl+Shift+V in Terminator
  (Ctrl+C there stops the running command). The clipboard survives closing the app
  you copied from (CopyQ puts the last item back).

## Bash history

Every terminal writes to one history, `~/.local/state/bash/history`: each command as
soon as it's done, with its time, and nothing is ever cut.

- **Ctrl+R** searches it (fzf), commands from terminals still open included. What you
  typed so far is the search; Enter puts the command on the prompt, to edit or run;
  Escape leaves the prompt as it was.
- **↑** keeps to this terminal's own commands (and what was there when it opened).
- A command typed **after a space** is not kept: for anything with a password in it.

`install.sh` adds the line that loads it to the end of `~/.bashrc`, and copies the old
`~/.bash_history` over once (left as it is, no longer written to).

## Scripts

- **Wi-Fi passwords:** when a network needs one, `xm-wifi-agent` asks in a small
  dialog (no tray icon). Password networks only; enterprise logins aren't handled.
- **USB drives** mount on their own (`udiskie`), with a pop-up. While one is
  plugged in, a USB icon on the bar opens a menu to open, mount or eject it (`xm-usb`).

<details>
<summary><b>Every script in <code>bin/</code></b></summary>

| Script | Does |
|---|---|
| `xm-volume`, `xm-brightness`, `xm-kbdlight` | change the level, show a pop-up with a progress bar |
| `xm-events` | background listener: pop-ups for changes made elsewhere (other apps, firmware, charger, low battery, Wi-Fi, Bluetooth devices (when BlueZ says one connected or left) and on/off, microphone mute, power profile), CPU at 90 °C, the NVIDIA card awake on battery for a minute (with the programs using it); puts volume, microphone, the do-not-disturb bell (when dunst says its pause level changed) and the power profile on the bar; starts `xm-xwatch`; quiet for the first 10 s of a login, while the volume, Wi-Fi and Bluetooth come back |
| `xm-xwatch` | keyboard layout and Caps Lock on/off pop-ups; restores the clipboard when its app closes (at once; CopyQ tried 10 times, 3 s apart, then it waits for the next copy); monitors plugged in or out; waits on X events (XKB, XFixes, RandR), no polling |
| `xm-gestures` | three-finger swipe on the touchpad: presses Ctrl+Alt+→ (fingers left) or ← (right) once the fingers come up, after 100 px mostly sideways; takes every swipe from programs (X's own XInput 2.4 gestures, a passive grab on the root window: no `/dev/input`, no input group); four fingers ignored; a pop-up if X can't give it the swipes; waits on X events, no polling |
| `xm-loading` | frosted new windows: once the program has drawn and paused (X's Damage reports; the one for showing the window, border included, doesn't count), 0.3 s minimum, 2 s maximum (btop's terminal: once btop has drawn, 4 s; Claude: once its window shows a page, looked at after it draws, 60 s; hidden meanwhile, the mark stays and the time runs on), logs each opening in `~/.local/state/xm-loading.log` ("EARLY": the frost went before the program was there), fades the frost away by stepping the window's opacity from 0.90 to 0.99 (picom's `frost.glsl` draws that band as frost); the help window and net panel (glass) hidden until drawn instead, then faded in (opacity 0 to 0.89, then normal), also when Alt+/ brings one back from another workspace; where a program closes a window (not iconic: xmonad marks the windows it hides), a frost puff fading out (none for those two: they fade themselves out); programs that looked loaded before they were (learned from that log) held until their window shows something, 8 s at most; over a window frosted for 0.8 s, and over those at once, the logo and `:load NAME` (`xm-logo`; a see-through window clicks pass through, ~4% of a core while it shows, 15 MB more memory from the first one on); waits on X events, no polling; xmonad starts it on every (re)start |
| `xm-logo` | not started by itself: the Haskell logo with a GHCi prompt under it, its size, words and drawing, for `xm-splash` and `xm-loading` |
| `xm-overview` | the workspaces in small, on a ring (Super): the one you are on and the next in the middle, the ones before and after them see-through at the sides, the others by ← →, the wheel or two fingers (9 is followed by 1); a click on one at a side brings it to the middle, the next one goes there. Over each its programs (`1 :: [Claude, LibreWolf]`), under them what Enter does (`λ> windows $ W.view "3"`). `xm-overview watch` runs all session: it keeps the last picture X drew of each window as it is hidden (X itself keeps none), shrunk on the graphics card, in the X server only, nothing on disk; no polling. A window hidden since before it started shows its program's name |
| `xm-dim` | dims after 5 min idle, unless keep awake is on (`xm-dim awake`, Alt+Shift+A), a browser or video player plays, or a window covers a whole monitor (music alone doesn't stop it; Claude and Terminator, which keep a fullscreen flag while tiled, don't either); fades in 0.3 s, down and back up |
| `xm-lock`, `xm-lock-image` | i3lock via xss-lock (also before suspend) on the screen as it was, windows and all, blurred and a little darkened (the wallpaper if the screen can't be read); the screenshot lives in `$XDG_RUNTIME_DIR` only while locked; the screen goes off 30 s after locking; `xm-lock now` locks at once, even without xss-lock (Alt+L) |
| `xm-lock-keys` | the strip on the lock screen: layout (GB BY RU), Caps Lock, Num Lock; and the Fn keys: i3lock has the keyboard, so it hears of them through XInput's raw events (every key press comes by; all but the Fn keys are dropped at once) and runs what xmonad would, held ones again and again; their pop-ups, which `xm-notify` hands over through a pipe in `$XDG_RUNTIME_DIR` while dunst is paused. All drawn inside i3lock's own window, takes no keys. The lock starts in gb with Caps Lock off; Super+Space switches there through X's own toggle, on only while locked |
| `xm-login-image` | the login screen's background (GDM): the wallpaper, blurred and darkened, in `/var/lib/xm-login/`; `xm-wallpaper` remakes it after every change and at login |
| `xm-media` | media keys: play/pause, next, previous, with a pop-up |
| `xm-dnd` | do not disturb (Alt+Shift+n, bell on the bar): dunst pause level 50; the lock uses 100 and puts it back |
| `xm-popjump` | Alt+A: to the latest pop-up's program (its window, or Telegram / Claude started again); dunst runs it for every pop-up to note which program it came from; the window zooms in as you land |
| `xm-session` | session menu on the power key |
| `xm-splash` | the welcome screen (started by `~/.xsessionrc` before xmonad; waits for xmonad, the wallpaper, picom, `xm-loading` and the programs xmonad starts on this display; `xm-splash pending` lists what is still missing; the bar, the tray and CopyQ start once it is gone: they wait for the lock it holds; its picture comes up out of X's black start in 0.3 s on the root window, before GTK loads, and stays the root background until the wallpaper comes, so neither the start nor picom's first frames are black) and the goodbye screen; the Haskell logo is drawn on the login screen's picture at login and undrawn before reboot or shut down runs (X stops ~25 ms into it, and the panel keeps the last frame until the power goes), or while log out closes the programs, a GHCi prompt under it saying which (`xm-logo`); both above every window (back on top the moment another shows), fading (drawn see-through, clear of frost.glsl's band). Before it, every window is asked to close and puffs (10 s at most; nothing is closed if logind would refuse the power off); under it, programs still quitting get 10 s, then a SIGTERM and 5 s more. Log out does that to all of the session's programs (then killed), then has xmonad exit, and GDM brings the login screen |
| `xm-bar` | Alt+B: close / bring back the bar and tray; hides them during fullscreen video |
| `xm-keys-hold` | the help window (Alt+/ opens and closes it; holding the keys doesn't make it flicker); see-through, picom blurs behind it |
| `xm-netwatch`, `xm-netwatch-feed` | the net panel (Alt+Ctrl+/ or a click on the net speeds; same look and toggle as the help window): programs ↓/↑ (nethogs), connections program → host:port named from the DNS lookups (ss), DNS lookups (resolvectl monitor), ports open to the outside; the root half streams it through `sudo -n`, allowed by `/etc/sudoers.d/xm-netwatch` |
| `xm-kbd` | Super+Space: keyboard layout, last used first; `xm-kbd numlock` turns Num Lock on at login; `xm-kbd first`: gb and Caps Lock off, how the lock screen starts |
| `xm-calendar`, `xm-battery` | clock and battery pop-ups; `xm-battery last-minute`: the countdown at 2% (started by `xm-events`) |
| `xm-volume`, `xm-dnd`, `xm-power` on the bar | the bar shows properties of the root window (`_XM_VOL`, `_XM_MIC`, `_XM_DND`, `_XM_POWER`) that these set after every change, ours or (through `xm-events`) one made elsewhere |
| `xm-claude` | starts Claude with its white tray icon (Super+C) |
| `xm-nvrun` | run a program on the NVIDIA card (`xm-nvrun PROGRAM`) |
| `xm-wifi-agent` | Wi-Fi password agent for NetworkManager (zenity dialog, no icon) |
| `xm-usb`, `xm-usb-menu` | USB icon on the bar while a drive is in (bash answers "none" without starting Python); open / mount / eject menu |
| `xm-wifi`, `xm-bt` | bar icons, dmenu pickers, on/off; the bar reads a cache that `xm-events` refreshes on every change (at most 30 s old) |
| `xm-wallpaper`, `xm-wallpaper-fade` | feh + nsxiv: pick (m to mark, q to apply), next / prev, random, restore at login; changes crossfade; images in `~/Pictures/Wallpapers`; the red tree until you pick one |
| `xm-ip`, `xm-net` | active IP (click copies it); download/upload speed (click: the net panel) |
| `xm-power` | power profile icon in the bar; click switches; plugging the charger in picks balanced, out power saver, also when that happened while the laptop was off (one pop-up; Alt+Shift+P overrides until the next plug change) |
| `xm-gpu` | AMD load, NVIDIA state; never opens the NVIDIA card (polling `nvidia-smi` kept it awake all session) |
| `xm-nightlight`, `xm-nightlight-panel` | gammastep: 2700 K from sunset to sunrise (where `LOCATION` in `config/settings` says) until a profile is kept in the panel (Alt+Ctrl+Z; same look and toggle as the help window); the profile and on/off survive logins (`~/.local/state/xm-nightlight*`) |
| `xm-theme`, `xm-theme-panel` | the colours: `xm-theme set blue` or the panel (Alt+Ctrl+T) paints the installed files from the unpainted copies in `~/.local/share/xm-theme`, builds and restarts xmonad, and keeps `THEME` in `config/settings`; `install.sh` paints with it too |
| `xm-charge` | battery charge limit 80% / 100%; restored at login |
| `xm-temp` | CPU temperature (yellow from 70 °C, red from 85 °C) |
| `xm-display` | monitor layouts via xrandr, profiles via autorandr; `xm-display plugged` (run by `xm-xwatch` when X reports a monitor): extends to a new one, back to the laptop's screen without it; nothing when the same ones are there |
| `xm-tray` | starts, restarts or raises trayer |
| `xm-screenshot`, `xm-dmenu`, `xm-notify` | small wrappers |

</details>

## Tests

```bash
tests/run
```

They take ~70 s (the first run also builds `xmonad.hs`, ~1 min). They never
touch your desktop: X tests start a hidden X server of their own (Xvfb), and every
program that could reach your session (lock, pop-ups, bar, tray, apps, `pkill`) is
replaced by a stub that only records what would have run.

- Each test class runs in its own process (the wallpaper fades one per test),
  at most half your cores at once, the slowest by the last run first
  (`XM_TEST_JOBS=4 tests/run` to change how many). Five timing checks
  (crossfade frames, picom flash, workspace zoom, fullscreen grow, the bar
  scripts' CPU budget) run last, on their own: with company they failed now
  and then.
- One run at a time: a second one, the push hook's too, waits for the first.
- `tests/run xmonad` runs one file; `tests/run -k Fullscreen` only matching tests.
- The whole output of the last run stays in `~/.cache/xm-tests/last-run.log`,
  so a failure that doesn't happen again still has its name and error.
- `git push` runs them first (`hooks/pre-push`, turned on by `install.sh`): it
  tests the commit being pushed in a temporary checkout and stops the push if a
  test fails. Skip it once with `git push --no-verify`.

- On GitHub every push to `main` and every pull request runs them on a bare Ubuntu 26.04
  (`.github/workflows/tests.yml`), without the ones that time things
  (`XM_TEST_TIMING=0 tests/run`): its machines are slow and shared.

<details>
<summary><b>What each file checks</b></summary>

| File | Checks |
|---|---|
| `test_static.py` | shellcheck and pyflakes, every key xmonad really grabs (no leftover built-in keys like Alt+H), no key bound twice or doing the same as another, every key's program installed, the removed keys staying removed, the README's help-window picture showing the keys `xmonad.hs` has now, the help window drawing every key as keycaps (pairs on one line, balanced columns), the net panel (what the root half streams turned into its rows, the same toggle code in both windows, both on glass, the root half installed root-owned and allowed alone, refusing arguments), the login screen's GDM file and its folder, settings you chose (picom, bar/tray match, the layout next to the clock, Terminator light and every colour readable on it, Claude pop-ups 30 s, a click on a pop-up doing its action, volume / mic / bell / power profile on the bar from root window properties, not timers) |
| `test_xmonad.py` | your `xmonad.hs` in Xvfb: gaps and borders, layouts, resize and workspace keys (never onto the drop-down terminal's hidden workspace), a program asking for fullscreen before it opens, the help window brought over by a held key staying (the real one) or from the other monitor staying visible, Alt+Tab through the windows, Alt+A to the latest pop-up's program (on another workspace, newest first, by class or desktop entry, started again when closed to the tray, a pop-up when there is none), Alt+/ and Alt+Ctrl+/ starting one window however long they're held, the next press marking it to close, one on another workspace brought here (fading in again), both floating in the middle, idle dim (dims with tiled Claude and with music, not during video), every key runs its command, fullscreen hides the bar and the windows behind it (also after Alt+Q and switching workspaces), Alt+Tab shows one over the video and goes back (pop-ups stay above, the mouse alone doesn't swap them), the keyboard back on the focused window once Flameshot closes, and through a real picom the window behind a fullscreen video never flashes, Terminator/Claude tile when they ask for fullscreen, dialogs float, the frosted placeholder (0.3 s at least, until drawn and quiet, also while a program keeps drawing, 2 s at most, then a stepped fade; btop's terminal until btop draws, with the real Terminator too; Claude until its page is there, the real one offline and on a connection that hangs too; LibreWolf and Claude started together, on a weak connection, left for another workspace while they load; a puff where a program closes a window, none on a workspace switch, behind fullscreen or for the help window and net panel (they fade out); programs can't move themselves to a workspace, see-through menus without picom's shadow (opaque ones with it), when hidden, after a crashed watcher; nothing frosted without the watcher; the help window and net panel hidden until drawn, then faded in) |
| `test_overview.py` | the workspaces overview (the real one): a tap of Super opens it, Super+letter or Super held long doesn't, also with Num Lock on; every workspace pictured as it last looked, hidden ones too; two in the middle, one see-through at each side; arrows, the wheel, Enter, clicks, Escape and Super; the mouse beside it not taking the arrow keys away; the keys still working after a screenshot of it; no pictures without the watcher |
| `test_glass.py` | the help window, net panel, night light, theme and workspaces, the real ones through a real picom: each appears once and disappears once (no puff after its fade, no frame of it coming back), closed by Escape, Enter or its own key; the net panel also as its first numbers come |
| `test_sign.py` | the Haskell logo with its GHCi prompt: as wide as the prompt at every size, nothing drawn outside its area, no jump as it loops, lit in turn or drawn, programs' names; through a real picom, over a slow start only, or every program with the experiment on (a dialog only if slow), one each, in the window's middle, finishing its stroke once the frost goes, gone at once with the window or its workspace, under dialogs and pop-ups, clicks passing through, none on a small window or without picom; programs that look loaded before they are: learned from their first start, held till their window shows something or 8 s, a terminal (empty, and stays so) not, nor a browser's private window (the real LibreWolf's too) |
| `test_wireless.py` | the Wi-Fi and Bluetooth menus (saved, new, open and locked networks, a ":" in a name, failures saying so), the headset's battery warnings, the Wi-Fi password agent on a private D-Bus (asks, cancelled, taken back, enterprise logins refused, NetworkManager restarting) |
| `test_wallpaper.py` | next / prev order and wrap-round, quick presses, names with quotes, a pop-up for a change (none at login), a deleted wallpaper at login falling back to the first, the crossfade really blends, old wallpapers are freed, a see-through xmobar survives fades (one used to kill it), the lock-screen image (the screen blurred, the wallpaper without one), the login screen's image (made only for a new wallpaper, readable by GDM, after changes and at login) |
| `test_splash.py` | a process name cut mid-character not stopping the welcome screen's checks, the welcome screen covering the screen, override-redirect, gone after 15 s at most, what it waits for (only what is set up: wallpaper, night light; only programs on its own display); the logo drawn outline first, then filled, with no jump at either end (not on the root picture at login, the prompt typed with it; undrawn, the prompt staying, before log out, reboot or shut down runs); every window closed with its puff before the goodbye screen, slow, stuck and tray programs waited for or told to quit before the power off, nothing closed when it would be refused, xmonad's place-holder left alone; two goodbye screens at once both getting to their action; the goodbye screen reading the screen first, then running the action, staying, a failed action leaving with one pop-up, the screenshot removed; log out closing only this session's programs, then xmonad exiting; its picture staying on the root as the window goes; a window shown later covered at once; the session menu going through it for log out, reboot, shut down only |
| `test_lock.py` | Alt+L with and without xss-lock, the screenshot taken first and removed after unlocking, pop-ups paused (and do-not-disturb kept after unlocking), screen off 30 s after locking, starting in gb with Caps Lock off, Super+Space and the strip that shows the layout and locks, every Fn key working with the keyboard grabbed as i3lock does (held brightness repeating, a password running nothing), their pop-ups on the lock screen and dunst's again after unlocking, the sleep lock released before suspend |
| `test_scripts.py` | `tests/run` itself (a broken test file fails the run), `xm-ip`, `xm-nvrun` (NVIDIA EGL, no AMD video settings), `xm-claude`, `xm-notify`, the build script (its skip, and no skip after it changed or when the binary can't start), a pop-up for every key and click that changes something, the night light (what gammastep gets for each profile and hours, the real one reading every set time; the panel, the real one: keys, mouse, preview, every way of closing but Enter putting the old colour back), Alt+Z pressed twice during its fade, the help window and net panel surviving a second start while loading, the bar hiding during fullscreen (also when its runs finish out of order), bar fields keeping their width in every state, the Wi-Fi and Bluetooth caches, volume, mic, bell and power profile put on the bar after every change (and nothing breaking without X), each pop-up's program noted (not our own, the last 20), power profile on charger changes, do not disturb, media pop-ups (the title as dunst escapes it), the Caps Lock pop-up (on and off, none at start), the clipboard put back the moment the program holding it quits (not while another one holds it; a few tries, then none until the next copy), the keyboard layout stack (taps, Super held, a layout set elsewhere), `xm-gestures` (which swipes switch and which way, the swipe grab held in Xvfb, one copy, a pop-up when another program holds it, gone with the X session), `install.sh` into an empty home (every file in place, scripts gone from the repo removed), your settings put into the files (and a mistake in them installing nothing), its sudo half on a fake `/` (the optional parts only when asked for), another system refused, uninstalling leaving the home as it was, the questions of a first install (answered on a terminal, "no" at the end changing nothing), the icon font (a wrong checksum refused), every colour following the theme, changing it (any after any other, a failed build leaving the old one) and its panel (keys, mouse), `get.sh` getting the newest release and updating, the bar and help window on small screens |
| `test_hardware.py` | the scripts that read the hardware, with their programs stubbed and a fake `/sys`: `xm-events` on a fake `/sys` (charger, low and critical battery once each, brightness, keyboard light, Bluetooth devices (asked only when BlueZ signals a connection change) and on/off, the bell following dunst's pause level and restart, the bar's fields put up at start, its D-Bus listeners stopping with it, power profile, CPU heat, the NVIDIA card awake on battery, microphone and volume changed elsewhere, no NVIDIA card, its lock free once stopped), the battery pop-up (on battery, charging, held at the charge limit, no battery, full health), brightness (5% steps, never below 1%), the keyboard light's four positions, the bar's GPU, temperature (yellow from 70 °C, red from 85 °C) and charge-limit fields in every state and one width, the charge limit's toggle (saved, set again at login, a pop-up when it can't), the display menu (each layout's `xrandr`, profiles, a bad profile name, Mirror running postswitch once) and the pop-up after every layout change, screenshots, the USB menu (only USB drives, no icon for an empty card reader, open, mount, eject, a drive still in use), the calendar (weeks from Monday, red weekends, scrolling past the year's end) |
| `test_workspace_zoom.py` | through a real picom in Xvfb: coming back to a workspace zooms its windows in, a new window doesn't; changing and resetting the layout zoom too, and the mark that asks for it goes after; a fullscreen video grows out of its tile and shrinks back, frosted meanwhile (never see-through, sharp again after), a tile changing size jumps at once, sharp, and any window resized keeps its opacity (hidden or frosted); Alt+Tab's window grows over a fullscreen video and shrinks away, never in the frost band |
| `test_perf.py` | CPU budgets: the help window and net panel, the real ones (key repeats cheap and ignored, the next press closes without a flash, closing (key, Escape, click) fades them out in even steps below the frost band, a bar click closes the net panel and stops the root half, the open net panel under 4% with a busy fake feed), `xm-events` and `xm-xwatch` under 1% of a core (`xm-xwatch` not waking at all while nothing changes), `xm-loading` idle, the bar scripts' own cost, nothing on the bar polling the NVIDIA card |

</details>

### Live checks on your real screen

```bash
tests/run --live
```

Opt-in, ~2.5 min, never run by `tests/run` or the push hook. They check what only your
GPU and picom can show, and ask before starting (press Enter). A pop-up then stays up
with the time your settings are back (a new time if the checks run late), and another
says when they are. Don't touch the keyboard or mouse meanwhile; Ctrl+C ends the check
under way, then puts everything back. Afterwards you are back on your workspace with the
same window focused and your layout, and no key is left held down. Each check skips itself if it can't run (no picom or bar,
fewer than two empty workspaces, one wallpaper).

<details>
<summary><b>What happens on screen</b></summary>

| Check | What happens on screen |
|---|---|
| no flash behind a fullscreen video | on two empty workspaces, a magenta window behind a fullscreen dark-green one; switches between them 5 times; then the bar must come back and stay |
| smooth wallpaper fade (only with `XM_LIVE_WALLPAPER=1`: your wallpaper changes only when you change it) | the next wallpaper fades in (at least 15 frames, no stall over 70 ms, the bar still running after), then yours fades back |
| bar and tray: one see-through strip | reads the bar's top row: 85% black over the wallpaper, the tray the same |
| Claude pop-ups stay | two test pop-ups: another app's closes after 2 s, Claude's stays (then both close) |
| keyboard layout (Super+Space) | with your real gb/by/ru (Xvfb has one layout): a tap flips between the two latest, Super held walks further back; XKB's own toggle is off; your layout is put back |
| help window, net panel | Alt+/, then Alt+Ctrl+/: a tap opens each, on screen, in the theme's purples, on glass (the wallpaper blurred behind, not black), fading in with no empty bordered frame (also brought back from another workspace); it stays after letting go; the next tap fades it out |
| net panel's root half (`live_perf.py`) | runs through sudo without a password, streams nethogs, ss (with programs: root) and a lookup of example.com from resolvectl monitor, stops on TERM with nethogs; the open panel under 6% of a core |
| Terminator colours | a Terminator for a few seconds: the light #f7f5fb background, the palette's red and green |
| btop | btop from the bar's command: no empty terminal left as its frost goes |
| Alt+Tab over fullscreen video | a magenta window comes over a fullscreen dark-green one and goes again, with no flash of frost |
| frosted placeholder | a window that draws after 1.5 s: plain frost meanwhile, then the window itself after the fade, then on closing a frost puff (Xvfb's GL shows none of it) |
| CPU use (`live_perf.py`) | the bar's scripts with the real programs (under 6% of a core; was ~31%), the running bar and `xm-events`, the idle NVIDIA card going to sleep within 30 s |
| drawing the bar (`live_perf.py`) | Xorg + picom + xmobar for 10 s with the bar shown, 10 s with it hidden, then the bar back: drawing it once a second costs ~0.2% of a core, so it keeps its 1 s refresh |

</details>

## First session checks

- **Fn keys:** run `xev -event keyboard` and press each Fn key. If one shows
  a different name than the bindings in `xmonad.hs`, change it there.
- **Brightness:** `install.sh` adds you to group `video` and a udev rule
  that makes the keyboard light writable by `video` too (not `input`, which
  can read raw keystrokes). Log out and back in once after that.
- **NVIDIA:** on-demand mode (`prime-select on-demand`): AMD draws the
  desktop, NVIDIA sleeps until a program is started with `xm-nvrun`. In
  `nvidia` mode everything renders on NVIDIA (laggy here, more battery);
  `~/.xsessionrc` then routes its picture to the panel, or the screen stays
  black. `~/.xsessionrc` also keeps EGL and video decoding on AMD (the first
  render node, `renderD128`, is NVIDIA's, and LibreWolf opened it); `xm-nvrun`
  switches both to NVIDIA. The kernel module comes from
  `linux-modules-nvidia-595-open-generic-hwe-26.04`, which follows kernel updates.

## Licence

[BSD-3-Clause](LICENSE), as xmonad itself. Not the wallpapers: they are Wolfgang Hasselmann's
photos, under the [Unsplash License](config/wallpapers/README.md). The AMD, NVIDIA and Ubuntu logos
(`xmonad/xmobar/icons/`, `config/system/gdm/`) are their owners' trademarks and not part of it;
they only name the hardware and the system. Neither company nor Canonical has anything to do
with this setup.
