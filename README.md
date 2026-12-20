# Light xmonad + xmobar setup

Asus Zenbook UM535QE, Ubuntu 26.04, X11. Edit here, then run `./install.sh --no-apt`
to copy into `~/.config` and `~/.local/bin` and recompile.

```
xmonad/xmonad.hs     keys, layouts, autostart, bar format
xmonad/build         compiles with /usr/bin/ghc (ghcup's GHC lacks xmonad libs)
xmobar/xmobarrc      the bar
dunst/dunstrc        pop-ups
picom/picom.conf     vsync only, against screen tearing
autorandr/postswitch after a monitor change: wallpaper, night light, bar, tray
gtk-3.0, gtk-4.0     theme, icons, cursor, font for GTK apps (Yaru-magenta)
x11/                 Xresources, cursor theme, touchpad + keyboard layouts (Xorg)
bin/xm-*             helper scripts
install.sh           apt packages + copy + recompile
```

## Keys

**Alt** is xmonad's key (windows, layouts, system); **Super+letter** starts programs.
All shortcuts: **Alt+Shift+/** or **Alt+F1**. All xmonad defaults are kept, on Alt.

| Keys | Action |
|---|---|
| Super+t / c / w / f / s | Telegram / Claude / LibreWolf / Nautilus (files) / wallpaper picker |
| Alt+Shift+Return | Terminator |
| Super+Space | Keyboard layout us → by → ru (shown in the bar) |
| Alt+p | dmenu: run an installed program |
| Alt+Space / Alt+Shift+Space | Next window layout (tall, wide, full) / reset |
| Alt+h / Alt+l | Shrink / grow the main window area |
| Alt+j / Alt+k | Focus next / previous window |
| Alt+1…9 / Alt+Shift+1…9 | Go to workspace / move window there |
| Ctrl+Alt+Left / Right | Previous / next workspace (add Shift to take the window along) |
| Alt+Shift+c / Alt+q / Alt+Shift+q | Close window / restart xmonad / quit |
| Alt+\` | Drop-down terminal |
| Alt+v | Clipboard history (CopyQ; also in the tray) |
| Alt+Shift+\` / Alt+Ctrl+\` | Show the last pop-up again / close all pop-ups |
| Alt+Shift+d | Display layout menu (laptop only, extend, mirror, saved profiles) |
| Alt+Shift+z | Night light on/off (2700 K, on by default) |
| Alt+Shift+p | Next power profile (power-saver → balanced → performance) |
| Alt+x / Alt+z | Lock / dim on-off |
| Fn+F1 / F2 / F3 | Mute / volume down / up |
| Fn+F4 / F5 | Brightness down / up |
| Fn+F7 | Keyboard light 0 → 33 → 66 → 100% (the firmware cycles it; `xm-events` shows the pop-up) |
| Print / Shift+Print / Ctrl+Print | Flameshot: select area / whole desktop / current monitor |

## Windows

New windows tile (tall layout first). Each window has a 2 px border, purple
when focused and grey otherwise, and a 6 px gap separates windows and the
screen edge; a window alone on a workspace gets neither. Terminator is set to
open fullscreen for GNOME, but tiles here; video and browsers still go
fullscreen. Copy and paste: Ctrl+C / Ctrl+V in apps, Ctrl+Shift+C / Ctrl+Shift+V
in Terminator (Ctrl+C there stops the running command).

## Scripts

| Script | Does |
|---|---|
| `xm-volume`, `xm-brightness`, `xm-kbdlight` | change the level, show a pop-up with a progress bar |
| `xm-events` | background listener: pop-ups for changes made elsewhere (other apps, firmware, charger, low battery, Wi-Fi, Bluetooth) |
| `xm-dim` | dims after 5 min idle, unless media is playing or a window is fullscreen |
| `xm-lock` | i3lock via xss-lock; locks before suspend too |
| `xm-wifi`, `xm-bt` | bar icons, dmenu pickers, on/off |
| `xm-wallpaper` | feh + nsxiv: pick (m to mark, q to apply), random, restore at login; images in `~/Pictures/Wallpapers` |
| `xm-ip` | active IP address in the bar; click copies it |
| `xm-power` | power profile icon in the bar; click switches |
| `xm-nightlight` | gammastep at 2700 K; state survives logins and monitor changes |
| `xm-display` | monitor layouts via xrandr, profiles via autorandr |
| `xm-tray` | starts or restarts trayer |
| `xm-gpu` | AMD load from sysfs; NVIDIA only while that card is already awake |
| `xm-screenshot`, `xm-dmenu`, `xm-keys`, `xm-notify` | small wrappers |

## First session checks

- **Fn keys:** run `xev -event keyboard` and press each Fn key. If one shows
  a different name than the bindings in `xmonad.hs`, change it there.
- **Brightness:** `install.sh` adds you to group `video` and a udev rule
  that makes the keyboard light writable by `video` too (not `input`, which
  can read raw keystrokes). Log out and back in once after that.
- **Wi-Fi name:** the bar's network speed uses `wlp3s0` (in `xmobarrc`).
