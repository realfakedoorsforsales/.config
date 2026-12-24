#!/usr/bin/env bash
# Installs the packages and copies this folder into place:
#   xmonad/xmonad.hs, build                -> ~/.config/xmonad/
#   xmonad/xmobar/                         -> ~/.config/xmobar/
#   xmonad/bin/xm-*                        -> ~/.local/bin/
#   config/dunst/ picom/ gammastep/        -> ~/.config/
#   config/terminator/config               -> ~/.config/terminator/ (colours: the desktop's)
#   config/gtk-3.0/ gtk-4.0/ settings.ini  -> ~/.config/gtk-*/ (other files there kept)
#   config/autorandr/postswitch            -> ~/.config/autorandr/ (saved profiles kept)
#   config/x11/Xresources, cursor theme    -> ~/.Xresources, ~/.icons/default/
#   config/x11/xsessionrc                  -> ~/.xsessionrc (names the session "xmonad")
#   config/x11/xinputrc                    -> ~/.xinputrc (no IBus in X sessions)
#   config/xdg-desktop-portal/*.conf       -> ~/.config/xdg-desktop-portal/ (GTK portal)
#   config/system/xorg.conf.d/*            -> /etc/X11/xorg.conf.d/ (touchpad, layouts; sudo)
#   config/system/upower/*.conf            -> /etc/UPower/UPower.conf.d/ (at 2% battery; sudo)
#   config/system/sbin/xm-netwatch-feed    -> /usr/local/sbin/ (net panel's root half; sudo)
#   config/system/sudoers.d/xm-netwatch    -> /etc/sudoers.d/ (runs it without a password; sudo)
#   config/system/dracut/*.conf            -> /etc/dracut.conf.d/ (amdgpu from boot on; sudo)
#   config/system/gdm/xm-login-screen      -> /etc/gdm3/, linked into GDM's settings (login
#                                             screen: blurred wallpaper, logo; sudo), /var/lib/xm-login/
#   config/system/gdm/xm-login-logo.png    -> /etc/gdm3/ (the login screen's logo; sudo)
#   hooks/                                 this repo's git hooks: tests before every push
# An existing, different file or folder is moved to NAME.bak-DATE first.
# Edit here in ~/dev/.config, then run again to update the copies.
#   ./install.sh            packages + copy + recompile
#   ./install.sh --no-apt   copy + recompile only
set -euo pipefail

src=$(cd "$(dirname "$0")" && pwd)
cfg=$src/config
stamp=$(date +%Y%m%d-%H%M%S)

packages=(
  xmonad libghc-xmonad-contrib-dev    # the window manager, and the GHC + libraries xmonad.hs builds with
  xserver-xorg-input-libinput         # keyboard + touchpad in X11 (Ubuntu ships Wayland-only)
  xmobar trayer dunst libnotify-bin   # bar, tray, pop-ups
  feh nsxiv flameshot                 # wallpaper (set, pick), screenshots
  xss-lock i3lock                     # idle dim/lock
  brightnessctl playerctl pulseaudio-utils x11-xserver-utils x11-utils xdotool
  btop
  suckless-tools terminator           # dmenu (launcher and every menu), the terminal (also python3-gi-cairo for the glass windows)
  nethogs                             # net panel (Alt+Ctrl+/): speed per program
  picom autorandr gammastep copyq     # no tearing, monitors, night light, clipboard
  udiskie                             # USB drives: auto-mount, eject from the tray
  mesa-va-drivers vainfo              # AMD hardware video decoding (VA-API), check tool
  python3-pil                         # wallpaper fade, lock and login images (xm-wallpaper-fade, xm-lock-image, xm-login-image)
  xvfb shellcheck python3-pyflakes    # tests/run: a hidden X screen, script checks (bash, Python)
)

if [[ ${1:-} != --no-apt ]]; then
  echo ":: installing packages"
  sudo apt-get install -y "${packages[@]}"

  # Brightness without sudo. Ubuntu's brightnessctl writes the files directly:
  # the screen backlight is writable by group video, the keyboard light by
  # group input. Joining input would let any program read raw keystrokes, so
  # the keyboard light is handed to video instead and only video is needed.
  rule=/etc/udev/rules.d/91-kbd-backlight-video.rules
  if [[ ! -f $rule ]]; then
    echo ':: keyboard light: writable by group video'
    echo 'ACTION=="add", SUBSYSTEM=="leds", KERNEL=="*kbd_backlight*", RUN+="/bin/chgrp video /sys/class/leds/%k/brightness", RUN+="/bin/chmod g+w /sys/class/leds/%k/brightness"' |
      sudo tee "$rule" >/dev/null
    sudo udevadm control --reload
    sudo udevadm trigger --action=add --subsystem-match=leds
  fi
  # Battery charge limit (80% / 100%, right click on the battery): also
  # writable by group video, through the same kind of rule.
  rule=/etc/udev/rules.d/92-battery-limit-video.rules
  if [[ ! -f $rule ]]; then
    echo ':: battery charge limit: writable by group video'
    echo 'ACTION=="add|change", SUBSYSTEM=="power_supply", KERNEL=="BAT*", RUN+="/bin/chgrp video /sys/class/power_supply/%k/charge_control_end_threshold", RUN+="/bin/chmod g+w /sys/class/power_supply/%k/charge_control_end_threshold"' |
      sudo tee "$rule" >/dev/null
    sudo udevadm control --reload
    sudo udevadm trigger --action=add --subsystem-match=power_supply
  fi
  if ! id -nG "$USER" | grep -qw video; then
    sudo usermod -aG video "$USER"
    echo '!! added you to group video: log out and back in for brightness keys'
  fi

  # Touchpad and keyboard layouts for X11 sessions (GNOME on Wayland keeps its own).
  for f in "$cfg"/system/xorg.conf.d/*.conf; do
    dest=/etc/X11/xorg.conf.d/$(basename "$f")
    if ! cmp -s "$f" "$dest"; then
      sudo install -D -m 644 "$f" "$dest"
      echo "   $f -> $dest (applies at next login)"
    fi
  done

  # Critical battery: power off (UPower reads its drop-in folder at start)
  for f in "$cfg"/system/upower/*.conf; do
    dest=/etc/UPower/UPower.conf.d/$(basename "$f")
    if ! cmp -s "$f" "$dest"; then
      sudo install -D -m 644 "$f" "$dest"
      sudo systemctl restart upower
      echo "   $f -> $dest"
    fi
  done

  # amdgpu in the initramfs (see the file). Ubuntu builds it with dracut:
  # update-initramfs is dracut's wrapper and /etc/initramfs-tools is unused.
  f=$cfg/system/dracut/xm-amdgpu.conf dest=/etc/dracut.conf.d/xm-amdgpu.conf
  if ! cmp -s "$f" "$dest"; then
    sudo install -D -m 644 "$f" "$dest"
    echo "   $f -> $dest (rebuilding the initramfs of every installed kernel)"
    if ! sudo update-initramfs -u -k all; then
      sudo rm -f "$dest"   # so the next run tries again (it skipped a file already in place)
      echo "!! the initramfs rebuild failed (is /boot full?); run ./install.sh again" >&2
      exit 1
    fi
  fi

  # Login screen: the wallpaper, blurred and darkened. GDM builds its
  # settings from /usr/share/gdm/dconf at every start; ours lives in /etc/gdm3
  # and is linked in there, as Debian's own 90-debian-settings is. The image
  # goes in a folder of yours that GDM can read, so xm-login-image can keep
  # it current without sudo.
  f=$cfg/system/gdm/xm-login-screen dest=/etc/gdm3/xm-login-screen.dconf
  link=/usr/share/gdm/dconf/95-xm-login-screen
  logo=$cfg/system/gdm/xm-login-logo.png
  if ! cmp -s "$logo" /etc/gdm3/xm-login-logo.png; then
    sudo install -D -m 644 "$logo" /etc/gdm3/xm-login-logo.png
    echo "   $logo -> /etc/gdm3/xm-login-logo.png (the login screen's logo)"
  fi
  if ! cmp -s "$f" "$dest" || [[ $(readlink "$link") != "$dest" ]]; then
    sudo install -D -m 644 "$f" "$dest"
    sudo ln -sfn "$dest" "$link"
    sudo /usr/share/gdm/generate-config
    echo "   $f -> $dest (the login screen, from the next time it shows)"
  fi
  if [[ ! -O /var/lib/xm-login ]]; then
    sudo install -d -o "$USER" -g "$(id -gn)" -m 755 /var/lib/xm-login
    echo "   /var/lib/xm-login: the login screen's image, yours, readable by GDM"
  fi

  # The net panel's root half (xm-netwatch, Alt+Ctrl+/): owned by root so only
  # root can change what it runs, and the one command the sudo group may run
  # without a password (it takes no arguments and only reads).
  f=$cfg/system/sbin/xm-netwatch-feed dest=/usr/local/sbin/xm-netwatch-feed
  if ! cmp -s "$f" "$dest"; then
    sudo install -D -o root -g root -m 755 "$f" "$dest"
    echo "   $f -> $dest"
  fi
  f=$cfg/system/sudoers.d/xm-netwatch dest=/etc/sudoers.d/xm-netwatch
  if ! sudo cmp -s "$f" "$dest"; then
    # a file in sudoers.d that doesn't parse breaks sudo itself: check first
    if sudo visudo -c -f "$f" >/dev/null; then
      sudo install -o root -g root -m 440 "$f" "$dest"
      echo "   $f -> $dest"
    else
      echo "!! $f doesn't parse (visudo -c -f): not installed, the net panel can't read"
    fi
  fi
fi

# Paths this script installed before: replaced without a backup.
manifest=~/.config/.xm-installed
mkdir -p ~/.config   # a fresh account has none yet
touch "$manifest"

put() { # source destination
  local from=$1 to=$2
  if [[ -L $to ]]; then
    rm "$to"
  elif [[ -d $to ]] && rmdir "$to" 2>/dev/null; then
    :   # was an empty folder
  elif [[ -e $to ]] && ! grep -qxF "$to" "$manifest" && ! diff -rq "$from" "$to" >/dev/null 2>&1; then
    mv "$to" "$to.bak-$stamp"
    echo "   moved old $to to $to.bak-$stamp"
  fi
  rm -rf "$to"
  cp -rp "$from" "$to"   # keep timestamps: unchanged files don't trigger rebuilds
  grep -qxF "$to" "$manifest" || echo "$to" >>"$manifest"
  echo "   $from -> $to"
}

echo ":: copying"
mkdir -p ~/.config ~/.local/bin
chmod +x "$src"/xmonad/bin/xm-* "$src/xmonad/build"
chmod +x "$cfg/autorandr/postswitch"
mkdir -p ~/.config/xmonad
put "$src/xmonad/xmonad.hs" ~/.config/xmonad/xmonad.hs
put "$src/xmonad/build"     ~/.config/xmonad/build
put "$src/xmonad/xmobar"    ~/.config/xmobar
for d in dunst picom gammastep; do
  put "$cfg/$d" ~/.config/"$d"
done
mkdir -p ~/.config/gtk-3.0 ~/.config/gtk-4.0 ~/.config/autorandr ~/.config/autostart ~/.icons/default
put "$cfg/autostart/picom.desktop" ~/.config/autostart/picom.desktop
put "$cfg/gtk-3.0/settings.ini"   ~/.config/gtk-3.0/settings.ini
put "$cfg/gtk-4.0/settings.ini"   ~/.config/gtk-4.0/settings.ini
put "$cfg/autorandr/postswitch"   ~/.config/autorandr/postswitch
put "$cfg/x11/Xresources"         ~/.Xresources
put "$cfg/x11/xsessionrc"         ~/.xsessionrc
put "$cfg/x11/xinputrc"          ~/.xinputrc
mkdir -p ~/.config/terminator
put "$cfg/terminator/config" ~/.config/terminator/config
mkdir -p ~/.config/xdg-desktop-portal
put "$cfg/xdg-desktop-portal/xmonad-portals.conf" ~/.config/xdg-desktop-portal/xmonad-portals.conf
put "$cfg/x11/cursor-index.theme" ~/.icons/default/index.theme
for f in "$src"/xmonad/bin/xm-*; do
  put "$f" ~/.local/bin/"$(basename "$f")"
done
# scripts this script put there before and the repo no longer has (xm-keys)
while read -r path; do
  if [[ $path == "$HOME"/.local/bin/xm-* && ! -e $src/xmonad/bin/${path##*/} ]]; then
    rm -f "$path"
    grep -vxF "$path" "$manifest" >"$manifest.tmp"; mv "$manifest.tmp" "$manifest"
    echo "   removed $path (gone from the repo)"
  fi
done < <(cat "$manifest")

# xmonad prefers ~/.xmonad over ~/.config/xmonad whenever that folder exists.
if [[ -d ~/.xmonad ]]; then
  if rmdir ~/.xmonad 2>/dev/null; then
    echo "   removed empty ~/.xmonad (it would hide ~/.config/xmonad)"
  else
    echo "!! ~/.xmonad is not empty and hides ~/.config/xmonad: move it away"
  fi
fi

mkdir -p ~/Pictures/Screenshots ~/Pictures/Wallpapers

# the login screen's image (does nothing until the sudo part made its folder)
~/.local/bin/xm-login-image || echo "!! the login screen's image could not be made"

echo ":: compiling xmonad"
if xmonad --recompile; then
  echo "   ok"
else
  echo "!! xmonad.hs did not build (or xmonad is not installed): fix it before logging in" >&2
  exit 1
fi

if git -C "$src" rev-parse --git-dir >/dev/null 2>&1; then
  echo ":: git hooks"
  chmod +x "$src"/hooks/*
  git -C "$src" config core.hooksPath hooks
  echo "   pre-push runs tests/run (skip once: git push --no-verify)"
fi

echo
echo "Version $(cat "$src/VERSION") (what changed: CHANGELOG.md)."
cat <<'EOF'
Done. Log out, pick "XMonad" on the login screen (gear icon), log in.
Wallpaper: put images in ~/Pictures/Wallpapers, then Super+S.
Shortcuts: Alt+/ (again to close). Net panel: Alt+Ctrl+/. Programs: Super+letter. Keyboard layout: Super+Space (last used first). Window layouts: Alt+Space.
Monitors: Alt+Shift+D. Save a layout there and autorandr reapplies it on plug-in.
EOF
