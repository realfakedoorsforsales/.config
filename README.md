# Light xmonad + xmobar setup

Asus Zenbook UM535QE (AMD + NVIDIA), Ubuntu 26.04, X11. Edit here, then run
`./install.sh --no-apt` to copy into `~/.config` and `~/.local/bin` and
recompile (`./install.sh` also installs packages and system files; needs sudo).

```
xmonad/xmonad.hs           keys, layouts, autostart, bar format
xmonad/build               compiles with /usr/bin/ghc (ghcup's GHC lacks xmonad libs)
xmobar/xmobarrc            the bar
xmobar/icons/              AMD and NVIDIA logos (make-amd-xpm.py draws the AMD one)
dunst/dunstrc              pop-ups
picom/picom.conf           vsync only, against screen tearing
autorandr/postswitch       after a monitor change: wallpaper, night light, bar, tray
gtk-3.0, gtk-4.0           theme, icons, cursor, font for GTK apps (Yaru-magenta)
x11/                       Xresources, cursor theme, ~/.xsessionrc,
                           touchpad + keyboard layouts (Xorg)
xdg-desktop-portal/        GTK portal for the xmonad session (snap apps need it)
upower/                    at 2% battery: power off (/etc/UPower/UPower.conf.d/, sudo)
autostart/picom.desktop    keeps picom out of GNOME
bin/xm-*                   helper scripts
install.sh                 apt packages + copy + recompile
```

## Keys

**Alt** is xmonad's key (windows, layouts, system); **Super+letter** starts programs.
All shortcuts: hold **Ctrl+Shift+/** (shown while held), or **Alt+Shift+/** /
**Alt+F1** (scrollable, stays open). All xmonad defaults are kept, on Alt.

| Keys | Action |
|---|---|
| Ctrl+Shift+/ (hold) / Alt+Shift+/ / Alt+F1 | Cheat sheet: while held / scrollable, stays open |
| Super+t / c / w / f / s | Telegram / Claude / LibreWolf / Nautilus (files) / wallpaper picker |
| Super+[ / Super+] | Previous / next wallpaper in the folder, with a crossfade |
| Alt+Shift+Return | Terminator |
| Alt+p | dmenu: run an installed program |
| Super+Space | Keyboard layout gb → by → ru (pop-up, and shown in the bar) |
| Alt+Space / Alt+Shift+Space | Next window layout (tall, wide, full) / reset |
| Alt+[ / Alt+] | Main area narrower / wider |
| Alt+; / Alt+' | Focused window shorter / taller |
| Alt+, / Alt+. | More / fewer windows in the main area |
| Alt+j / Alt+k | Focus next / previous window |
| Alt+Tab / Alt+Shift+Tab | The same: next / previous window on this workspace |
| Alt+Shift+j / Alt+Shift+k | Swap the focused window with the next / previous one |
| Alt+m | Focus the main window |
| Alt+Return | Swap the focused window into the main area |
| Alt+t | Put a floating window back into the tiling |
| Alt+n | Refresh window sizes |
| Alt+1…9 / Alt+Shift+1…9 | Go to workspace / move window there |
| Ctrl+Alt+Left / Right / Ctrl+Alt+Shift+Left / Right | Previous / next workspace / the same, taking the window along |
| Alt+w / e / r / Alt+Shift+w / e / r | Focus monitor 1 / 2 / 3 / move the window there |
| Alt+Shift+c / Alt+q / Alt+Shift+q | Close window / restart xmonad / quit |
| Alt+b | Close the bar and tray / bring them back |
| Alt+\` | Drop-down terminal |
| Alt+v | Clipboard history (CopyQ; also in the tray) |
| Alt+Shift+\` / Alt+Ctrl+\` | Show the last pop-up again / close all pop-ups |
| Alt+Shift+d | Display layout menu (laptop only, extend, mirror, saved profiles) |
| Alt+Shift+z | Night light on/off (2700 K from sunset to sunrise, on by default) |
| Alt+Shift+p | Next power profile (power-saver → balanced → performance) |
| Alt+Shift+n | Do not disturb on/off: pop-ups wait (critical ones still show); red bell on the bar |
| Alt+x / Alt+z | Lock / dim on-off |
| Alt+l | Lock now, even if xss-lock is not running |
| Power key | Session menu: lock, suspend, log out, reboot, shut down (no confirmation; Escape cancels) |
| Fn+F1 / F2 / F3 | Mute / volume down / up |
| Fn+F4 / F5 | Brightness down / up |
| Media keys (play/pause, next, previous; mic mute) | Through playerctl, with a pop-up of the track or state; mic mute turns the bar's mic red |
| Fn+F7 | Keyboard light 0 → 33 → 66 → 100% (the firmware cycles it; `xm-events` shows the pop-up) |
| Print / Shift+Print / Ctrl+Print | Flameshot: select area / whole desktop / current monitor; saved and on the clipboard (Ctrl+V) |

Right Alt is a normal Alt (not AltGr), so Alt shortcuts work with either key.

## Bar

Left: λ (opens dmenu), workspaces (click to switch), layout, focused program.
Right: CPU load and temperature, AMD load and NVIDIA state (`on` awake, `zzz` asleep, `off` disabled), memory,
download/upload, IP, Wi-Fi, Bluetooth (with headset battery when reported),
volume, microphone (red while muted), keyboard layout, battery (`/80` while the
charge limit is on), power profile, do-not-disturb bell (red while on), clock and
tray. During fullscreen video the bar and tray hide. Every field keeps its width
(the IP, Wi-Fi name and headset battery are padded), so nothing shifts.

| Click | Does |
|---|---|
| CPU / memory | btop |
| IP | copies the address |
| Wi-Fi / Bluetooth | left: pick a network or device; right: radio on/off |
| volume | left: mute; scroll: up/down |
| microphone | mute on/off |
| bell | do not disturb on/off |
| battery | left: details (time left, power draw, health); right: charge limit 80% ↔ 100% |
| power profile | next profile |
| clock | calendar; scroll for other months |
| USB drive (only while one is in) | open, mount or eject |

## Windows

New windows tile (tall layout first). Every window has a 3 px border, bright
purple when focused and dark grey otherwise, and a 6 px gap separates windows and the
screen edge, even when a window is alone. Terminator and Claude ask for
fullscreen when they open; here they tile. Video and browsers still go
fullscreen. Copy and paste: Ctrl+C / Ctrl+V in apps, Ctrl+Shift+C / Ctrl+Shift+V
in Terminator (Ctrl+C there stops the running command). The clipboard survives
closing the app you copied from (CopyQ puts the last item back).

## Scripts

| Script | Does |
|---|---|
| `xm-volume`, `xm-brightness`, `xm-kbdlight` | change the level, show a pop-up with a progress bar |
| `xm-events` | background listener: pop-ups for changes made elsewhere (other apps, firmware, charger, low battery, Wi-Fi, Bluetooth), CPU at 90 °C, the NVIDIA card awake on battery for a minute (with the programs using it); starts `xm-xwatch` |
| `xm-xwatch` | keyboard layout pop-up; restores the clipboard when its app closes |
| `xm-dim` | dims after 5 min idle, unless a browser or video player plays, or a window covers a whole monitor (music alone doesn't stop it; Claude and Terminator, which keep a fullscreen flag while tiled, don't either) |
| `xm-lock`, `xm-lock-image` | i3lock via xss-lock (also before suspend) on a blurred, darkened copy of the wallpaper; the screen goes off 30 s after locking; `xm-lock now` locks at once (Alt+l) |
| `xm-media` | media keys: play/pause, next, previous, with a pop-up |
| `xm-dnd` | do not disturb (Alt+Shift+n, bell on the bar): dunst pause level 50; the lock uses 100 and puts it back |
| `xm-session` | session menu on the power key |
| `xm-bar` | Alt+B: close / bring back the bar and tray; hides them during fullscreen video |
| `xm-keys`, `xm-keys-hold` | cheat sheet: scrollable terminal / centred window while Ctrl+Shift+/ is held |
| `xm-calendar`, `xm-battery` | clock and battery pop-ups |
| `xm-claude` | starts Claude with its white tray icon (Super+C) |
| `xm-nvrun` | run a program on the NVIDIA card (`xm-nvrun PROGRAM`) |
| `xm-wifi-agent` | Wi-Fi password agent for NetworkManager (zenity dialog, no icon) |
| `xm-usb`, `xm-usb-menu` | USB icon on the bar while a drive is in (bash answers "none" without starting Python); open / mount / eject menu |
| `xm-wifi`, `xm-bt` | bar icons, dmenu pickers, on/off; the bar reads a cache that `xm-events` refreshes on every change (at most 30 s old) |
| `xm-wallpaper`, `xm-wallpaper-fade` | feh + nsxiv: pick (m to mark, q to apply), next / prev, random, restore at login; changes crossfade; images in `~/Pictures/Wallpapers` |
| `xm-ip`, `xm-net` | active IP (click copies it); download/upload speed |
| `xm-power` | power profile icon in the bar; click switches; plugging the charger in picks balanced, out power saver (one pop-up; Alt+Shift+P overrides until the next plug change) |
| `xm-gpu` | AMD load, NVIDIA state; never opens the NVIDIA card (polling `nvidia-smi` kept it awake all session) |
| `xm-nightlight` | gammastep: 2700 K from sunset to sunrise (Warsaw, `gammastep/config.ini`); on/off survives logins |
| `xm-charge` | battery charge limit 80% / 100%; restored at login |
| `xm-temp` | CPU temperature (yellow from 70 °C, red from 85 °C) |
| `xm-display` | monitor layouts via xrandr, profiles via autorandr |
| `xm-tray` | starts, restarts or raises trayer |
| `xm-screenshot`, `xm-dmenu`, `xm-notify` | small wrappers |

Wi-Fi passwords: when a network needs one, `xm-wifi-agent` asks in a small
dialog (no tray icon). Password networks only; enterprise logins aren't handled.

USB drives mount on their own (`udiskie`), with a pop-up. While one is
plugged in, a USB icon on the bar opens a menu to open, mount or eject it
(`xm-usb`).

## Tests

```bash
tests/run
```

About 105 tests, ~45 s: the files run side by side (the first run also builds `xmonad.hs`,
~1 min). The whole output of the last run stays in `~/.cache/xm-tests/last-run.log`,
so a failure that doesn't happen again still has its name and error. They never
touch your desktop: X tests start a hidden X server of their own (Xvfb), and every
program that could reach your session (lock, pop-ups, bar, tray, apps, `pkill`)
is replaced by a stub that only records what would have run.

| File | Checks |
|---|---|
| `test_static.py` | shellcheck, every key xmonad really grabs (no leftover built-in keys like Alt+H), no key bound twice or doing the same as another, every key's program installed, README keys all bound and every bound key in the README, settings you chose (picom, bar/tray match, Claude pop-ups 30 s) |
| `test_xmonad.py` | your `xmonad.hs` in Xvfb: gaps and borders, layouts, resize and workspace keys, Alt+Tab through the windows, held Ctrl+Shift+/ starting one help window, idle dim (dims with tiled Claude and with music, not during video), every key runs its command, fullscreen hides the bar and the windows behind it (also after Alt+Q and switching workspaces), and through a real picom the window behind a fullscreen video never flashes, Terminator/Claude tile when they ask for fullscreen, dialogs float |
| `test_wallpaper.py` | next / prev order and wrap-round, quick presses, names with quotes, the crossfade really blends, old wallpapers are freed, a see-through xmobar survives fades (one used to kill it), the lock-screen image |
| `test_lock.py` | Alt+L with and without xss-lock, pop-ups paused (and do-not-disturb kept after unlocking), screen off 30 s after locking, layout reset to gb, the sleep lock released before suspend |
| `test_scripts.py` | `xm-ip`, `xm-nvrun` (NVIDIA EGL, no AMD video settings), `xm-claude`, `xm-notify`, the build script's skip, the bar hiding during fullscreen (also when its runs finish out of order), bar fields keeping their width in every state, the volume, Wi-Fi and Bluetooth caches, power profile on charger changes, do not disturb, media pop-ups |
| `test_perf.py` | CPU budgets: the help window while Ctrl+Shift+/ is held (one window, no flash after letting go), `xm-events` and `xm-xwatch` under 1% of a core, the bar scripts' own cost, nothing on the bar polling the NVIDIA card |

`tests/run xmonad` runs one file; `tests/run -k Fullscreen` only matching tests.

`git push` runs them first (`githooks/pre-push`, turned on by `install.sh`): it tests
the commit being pushed in a temporary checkout and stops the push if a test fails.
Skip it once with `git push --no-verify`.

### Live checks on your real screen

```bash
tests/run --live
```

Opt-in, ~30 s, never run by `tests/run` or the push hook. They check what only your
GPU and picom can show, and ask before starting (press Enter). Don't touch the keyboard
or mouse meanwhile:

| Check | What happens on screen |
|---|---|
| no flash behind a fullscreen video | on two empty workspaces, a magenta window behind a fullscreen dark-green one; switches between them 5 times; then the bar must come back and stay |
| smooth wallpaper fade | the next wallpaper fades in (at least 15 frames, no stall over 70 ms, the bar still running after), then yours fades back |
| bar and tray: one see-through strip | reads the bar's top row: 85% black over the wallpaper, the tray the same |
| Claude pop-ups stay | two test pop-ups: another app's closes after 2 s, Claude's stays (then both close) |
| CPU use (`live_perf.py`) | the bar's scripts with the real programs (under 6% of a core; was ~31%), the running bar and `xm-events`, the idle NVIDIA card going to sleep within 30 s |
| drawing the bar (`live_perf.py`) | Xorg + picom + xmobar for 10 s with the bar shown, 10 s with it hidden, then the bar back: drawing it once a second costs ~0.2% of a core, so it keeps its 1 s refresh |

Afterwards you are back on your workspace with the same window focused. Each check
skips itself if it can't run (no picom or bar, fewer than two empty workspaces, one wallpaper).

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
