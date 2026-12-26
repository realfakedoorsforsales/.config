#!/usr/bin/env bash
# Installs the packages and copies this folder into place:
#   xmonad/xmonad.hs, build                -> ~/.config/xmonad/
#   xmonad/xmobar/                         -> ~/.config/xmobar/
#   xmonad/bin/xm-*                        -> ~/.local/bin/
#   config/dunst/ picom/ gammastep/        -> ~/.config/
#   config/terminator/config               -> ~/.config/terminator/ (colours: the desktop's)
#   config/gtk-3.0/ gtk-4.0/ settings.ini  -> ~/.config/gtk-*/ (other files there kept)
#   config/autorandr/postswitch            -> ~/.config/autorandr/ (saved profiles kept)
#   config/bash/history.bash               -> ~/.config/bash/ (loaded by a line added to ~/.bashrc)
#   config/x11/Xresources, cursor theme    -> ~/.Xresources, ~/.icons/default/
#   config/x11/xsessionrc                  -> ~/.xsessionrc (names the session "xmonad")
#   config/x11/xinputrc                    -> ~/.xinputrc (no IBus in X sessions)
#   config/xdg-desktop-portal/*.conf       -> ~/.config/xdg-desktop-portal/ (GTK portal)
#   config/wallpapers/*.jpg                -> ~/Pictures/Wallpapers/ (only new ones: yours, and what you
#                                             deleted, stay as they are)
#   (unpainted copies of what has colours  -> ~/.local/share/xm-theme/, for the theme panel)
#   config/system/xorg.conf.d/*            -> /etc/X11/xorg.conf.d/ (touchpad, layouts; sudo)
#   config/system/udev/*                   -> /etc/udev/rules.d/ (keyboard light, charge limit; sudo)
#   hooks/                                 this repo's git hooks: tests before every push
# and, only when asked for (EXTRAS in config/settings, or the option):
#   --battery-off   config/system/upower/*.conf   -> /etc/UPower/UPower.conf.d/ (off at 1% battery)
#   --net-panel     config/system/sbin/*          -> /usr/local/sbin/ (net panel's root half)
#                   config/system/sudoers.d/*     -> /etc/sudoers.d/ (runs it without a password)
#   --amd           config/system/dracut/*amdgpu* -> /etc/dracut.conf.d/ (amdgpu from boot on)
#   --kbd-light     config/system/dracut/*kbd*    -> /etc/dracut.conf.d/, /etc/udev/rules.d/ (keyboard
#                                                    light on at the disk password)
#   --login-screen  config/system/gdm/*           -> /etc/gdm3/, linked into GDM's settings (login
#                                                    screen: blurred wallpaper, logo), /var/lib/xm-login/
# What is yours (layouts, place, programs, extras) comes from config/settings,
# made from config/settings.example the first time.
# An existing, different file or folder is moved to NAME.bak-DATE first.
# Edit here, in the repo, then run again to update the copies.
#   ./install.sh              packages + copy + recompile; the first time, in a terminal,
#                             it asks a few questions (config/settings) and says what it will do
#   ./install.sh --setup      ask them again
#   ./install.sh --font       also get the icon font, if it is missing
#   ./install.sh --session    also make XMonad the session you log in to
#   ./install.sh --no-apt     copy + recompile only (no sudo)
#   ./install.sh --check      only say which installed files differ from this folder
#                             and which of the session's programs aren't running
#   ./install.sh --uninstall  take it all out again and put the .bak-DATE files back
#                             (with --no-apt: only what is in your home, no sudo)
#   --force                   on another system than Ubuntu 26.04, or uninstalling from
#                             inside the session: try anyway
set -euo pipefail
export PERL_BADLANG=0   # a language that isn't installed: perl needn't say so, over and over

src=$(cd "$(dirname "$0")" && pwd)
cfg=$src/config
stamp=$(date +%Y%m%d-%H%M%S)
root=${XM_ROOT:-}        # the tests' fake / for everything outside your home
sysfs=${XM_SYS:-/sys}    # and their fake /sys
manifest=~/.config/.xm-installed   # paths this script installed: replaced without a backup

usage() {
  echo "usage: ./install.sh [--setup] [--font] [--session] [--no-apt] [--amd] [--kbd-light] [--login-screen] [--net-panel] [--battery-off] [--force]
       ./install.sh --check
       ./install.sh --uninstall [--no-apt] [--force]"
}
stop() { echo "!! $1" >&2; exit "${2:-1}"; }

mode=install apt=1 force=0 asked=() setup=0 font=0 session=0
for arg; do
  case $arg in
    --no-apt) apt=0 ;;
    --check) mode=check ;;
    --uninstall) mode=uninstall ;;
    --amd|--kbd-light|--login-screen|--net-panel|--battery-off) asked+=("${arg#--}") ;;
    --setup) setup=1 ;;
    --font) font=1 ;;
    --session) session=1 ;;
    --force) force=1 ;;
    -h|--help) usage; exit ;;
    *) usage >&2; exit 2 ;;
  esac
done
if ((${#asked[@]})) && { ((!apt)) || [[ $mode != install ]]; }; then
  stop "--${asked[0]} needs sudo: leave out --no-apt, --check and --uninstall" 2
fi

packages=(
  xmonad libghc-xmonad-contrib-dev    # the window manager, and the GHC + libraries xmonad.hs builds with
  xserver-xorg-input-libinput         # keyboard + touchpad in X11 (Ubuntu ships Wayland-only)
  xmobar trayer dunst libnotify-bin   # bar, tray, pop-ups
  feh nsxiv flameshot                 # wallpaper (set, pick), screenshots
  xss-lock i3lock                     # idle dim/lock
  brightnessctl playerctl pulseaudio-utils x11-xserver-utils x11-utils xdotool
  btop
  fzf                                 # Ctrl+R in a terminal: search the bash history (config/bash/history.bash)
  suckless-tools terminator           # dmenu (launcher and every menu), the terminal (also python3-gi-cairo for the glass windows)
  nethogs                             # net panel (Alt+Ctrl+/): speed per program
  picom autorandr gammastep copyq     # no tearing, monitors, night light, clipboard
  udiskie                             # USB drives: auto-mount, eject from the tray
  mesa-va-drivers vainfo              # AMD hardware video decoding (VA-API), check tool
  python3-pil                         # wallpaper fade, lock and login images (xm-wallpaper-fade, xm-lock-image, xm-login-image)
  xvfb shellcheck python3-pyflakes    # tests/run: a hidden X screen, script checks (bash, Python)
)


# --- what is yours: config/settings -----------------------------------------

LAYOUTS='' LAYOUT_VARIANTS='' XKB_OPTIONS='' LOCATION='' THEME=purple PROGRAMS=() EXTRAS=()

theme=()   # its four colours

bad() { stop "config/settings: $1"; }

place_like='^-?[0-9]{1,2}(\.[0-9]+)?:-?[0-9]{1,3}(\.[0-9]+)?$'
settings() {
  local file=$cfg/settings e
  [[ -e $file ]] || file=$cfg/settings.example
  # shellcheck source=config/settings.example
  . "$file"

  if [[ -z $LAYOUTS ]]; then   # the system's
    LAYOUTS=$(system_keyboard XKBLAYOUT) LAYOUT_VARIANTS=$(system_keyboard XKBVARIANT)
    LAYOUTS=${LAYOUTS:-us}
  fi
  [[ $LAYOUTS =~ ^[a-z]+(,[a-z]+)*$ ]] || bad "LAYOUTS=$LAYOUTS isn't like us,de"
  [[ $LAYOUT_VARIANTS =~ ^[A-Za-z0-9_,-]*$ ]] || bad "LAYOUT_VARIANTS=$LAYOUT_VARIANTS isn't like ,nodeadkeys"
  [[ $XKB_OPTIONS =~ ^[A-Za-z0-9_:,-]*$ ]] || bad "XKB_OPTIONS=$XKB_OPTIONS isn't like grp_led:scroll,lv3:ralt_alt"
  [[ -n $LOCATION ]] || LOCATION=$(timezone_place)
  [[ $LOCATION =~ $place_like ]] || bad "LOCATION=$LOCATION isn't like 52.2:21.0"
  read_theme
  for e in "${EXTRAS[@]}"; do
    [[ $e =~ ^(amd|kbd-light|login-screen|net-panel|battery-off)$ ]] || bad "EXTRAS has no part called $e"
  done
}

xm_theme() { python3 "$src/xmonad/bin/xm-theme" "$@"; }   # the themes, and the painting
read_theme() {   # THEME -> theme
  local four
  four=$(xm_theme colours "$THEME" 2>/dev/null) ||
    bad "THEME=$THEME isn't purple, blue, green, red or four colours like #453a62"
  read -ra theme <<<"$four"
}

# A value from /etc/default/keyboard; nothing where there is no such file.
system_keyboard() {
  local file=$root/etc/default/keyboard
  [[ ! -r $file ]] || sed -n "s/^$1=\"\?\([^\"]*\)\"\?\$/\1/p" "$file" | tail -n 1
}

# The time zone's city, from the system's own table ("+5215+02100", degrees
# and minutes, sometimes seconds). Unknown (UTC): Greenwich.
timezone_place() {
  local zone table=/usr/share/zoneinfo/zone.tab
  zone=$(readlink -f "$root/etc/localtime" 2>/dev/null) || zone=
  awk -v zone="${zone#*/zoneinfo/}" '
    function degrees(s,   sign, d, m) {   # +DDMM[SS] or +DDDMM[SS]
      sign = substr(s, 1, 1) == "-" ? -1 : 1; s = substr(s, 2)
      d = length(s) % 2 ? 3 : 2; m = substr(s, d + 1, 2)
      return sprintf("%.1f", sign * (substr(s, 1, d) + m / 60))
    }
    $3 == zone && match(substr($2, 2), /[+-]/) {
      print degrees(substr($2, 1, RSTART)) ":" degrees(substr($2, RSTART + 1)); found = 1; exit
    }
    END { if (!found) print "51.5:0.0" }' "$table" 2>/dev/null || echo 51.5:0.0
}

# The files that hold something of yours are made here, laid out as in the
# repo; pick says which copy of a file to install.
made=
trap '[[ -z $made ]] || rm -rf "$made"' EXIT
pick() { if [[ -e $made/$1 ]]; then echo "$made/$1"; else echo "$src/$1"; fi; }

make_yours() {
  local f i layout variant kbd='' seen=' ' rows='' row key name cmd used=' ' sep='[' bat bats xmobarrc
  local -a layouts variants
  made=$(mktemp -d)
  mkdir -p "$made"/xmonad "$made"/config/{gammastep,system/xorg.conf.d}
  cp -rp "$src/xmonad/xmobar" "$made/xmonad/"

  # keyboard: X's layouts, and their names on the bar
  sed -e "s/\(Option \"XkbLayout\"\) .*/\1 \"$LAYOUTS\"/" \
      -e "s/\(Option \"XkbVariant\"\) .*/\1 \"$LAYOUT_VARIANTS\"/" \
      -e "s/\(Option \"XkbOptions\"\) .*/\1 \"$XKB_OPTIONS\"/" \
    "$cfg/system/xorg.conf.d/00-keyboard.conf" >"$made/config/system/xorg.conf.d/00-keyboard.conf"
  IFS=, read -ra layouts <<<"$LAYOUTS"
  IFS=, read -ra variants <<<"$LAYOUT_VARIANTS"
  for i in "${!layouts[@]}"; do
    layout=${layouts[i]} variant=${variants[i]:-}
    if [[ -n $variant ]]; then kbd+=", (\"$layout($variant)\", \"${layout^^}\")"; fi
    [[ $seen == *" $layout "* ]] || kbd+=", (\"$layout\", \"${layout^^}\")"
    seen+="$layout "
  done
  xmobarrc=$made/xmonad/xmobar/xmobarrc
  sed -i "s/Run Kbd \[.*\]/Run Kbd [${kbd#, }]/" "$xmobarrc"

  # the battery's own name; no battery, no field
  bats=("$sysfs"/class/power_supply/BAT*)
  if [[ -e ${bats[0]} ]]; then
    bat=${bats[0]##*/}
    sed -i "s/\"BAT0\"/\"$bat\"/" "$xmobarrc"
  elif [[ -d $sysfs/class/power_supply ]]; then
    sed -i '/<action=`xm-battery`/d' "$xmobarrc"
  fi

  # the night light's place
  sed -e "s/^lat=.*/lat=${LOCATION%:*}/" -e "s/^lon=.*/lon=${LOCATION#*:}/" \
    "$cfg/gammastep/config.ini" >"$made/config/gammastep/config.ini"

  # Super+key programs, between the two marks in xmonad.hs
  for row in "${PROGRAMS[@]}"; do
    [[ $row =~ ^\ *([a-z0-9])\ *\|\ *([^|\"\\]*[^|\"\\\ ])\ *\|\ *([^|\"\\]*[^|\"\\\ ])\ *$ ]] ||
      bad "PROGRAMS: \"$row\" isn't like \"w | Browser | x-www-browser\""
    key=${BASH_REMATCH[1]} name=${BASH_REMATCH[2]} cmd=${BASH_REMATCH[3]}
    [[ $key != s ]] || bad "PROGRAMS: Super+S is the wallpaper picker, pick another key for $name"
    [[ $used != *" $key "* ]] || bad "PROGRAMS: Super+$key is there twice"
    used+="$key "
    printf -v row '        %s ("M4-%s", run %-27s "%s")\n' "$sep" "$key" "\"$name\"" "$cmd"
    rows+=$row sep=,
    if [[ ! -x $src/xmonad/bin/${cmd%% *} ]] && ! command -v "${cmd%% *}" >/dev/null; then
      missing_programs+=("Super+${key^^} ($name): ${cmd%% *} isn't installed")
    fi
  done
  [[ -n $rows ]] || bad "PROGRAMS needs at least one program"
  ROWS=$rows awk '
    /^ *-- end of programs$/ { skip = 0 }
    !skip { print }
    /^ *-- programs: install.sh/ { printf "%s", ENVIRON["ROWS"]; skip = 1 }' \
    "$src/xmonad/xmonad.hs" >"$made/xmonad/xmonad.hs"

  paint

  # The repo's time where nothing changed, else the newer of the two: xmonad
  # rebuilds when its source is newer than the program.
  while IFS= read -r f; do
    if ! cmp -s "$made/$f" "$src/$f" && [[ $cfg/settings -nt $src/$f ]]; then
      touch -r "$cfg/settings" "$made/$f"
    else
      touch -r "$src/$f" "$made/$f"
    fi
  done < <(cd "$made" && find . -path ./plain -prune -o -type f -printf '%P\n')
}
missing_programs=()

# The theme's colours in every file that has the purples. Unpainted copies of
# those go to ~/.local/share/xm-theme: with them xm-theme (its panel is
# Alt+Ctrl+T) changes the colours later, without this folder.
paint() {
  local f
  mkdir -p "$made/xmonad/bin" "$made"/config/{dunst,terminator} "$made/plain"
  cp -p "$src"/xmonad/bin/xm-* "$made/xmonad/bin/"
  cp -p "$cfg"/dunst/* "$made/config/dunst/"
  cp -p "$cfg/terminator/config" "$made/config/terminator/"
  {
    printf '%s\t%s\n' "$made/xmonad/xmonad.hs" .config/xmonad/xmonad.hs \
      "$made/xmonad/xmobar/xmobarrc" .config/xmobar/xmobarrc \
      "$made/config/dunst/dunstrc" .config/dunst/dunstrc \
      "$made/config/terminator/config" .config/terminator/config
    for f in "$made"/xmonad/bin/xm-*; do printf '%s\t%s\n' "$f" ".local/bin/${f##*/}"; done
  } | xm_theme install "${theme[*]}" "$made/plain"
  echo "$src" >"$made/plain/repo"
}

# --- the questions of a first install ----------------------------------------

ask() { # question, what Enter means -> REPLY
  local a
  read -r -p "$1 [$2] " a || stop "no answer; nothing was changed"
  REPLY=${a:-$2}
}
yes_to() { # question, y or n (what Enter means)
  while :; do
    ask "$1" "$([[ $2 == y ]] && echo Y/n || echo y/N)"
    case ${REPLY,,} in
      y|yes) return 0 ;;
      n|no) return 1 ;;
      y/n) if [[ $2 == y ]]; then return 0; else return 1; fi ;;
    esac
  done
}

# "us,de(nodeadkeys)" <-> LAYOUTS=us,de LAYOUT_VARIANTS=,nodeadkeys
layouts_shown() {
  local -a names kinds
  local i out=
  IFS=, read -ra names <<<"$LAYOUTS"; IFS=, read -ra kinds <<<"$LAYOUT_VARIANTS"
  for i in "${!names[@]}"; do out+=,${names[i]}${kinds[i]:+(${kinds[i]})}; done
  echo "${out#,}"
}
layouts_read() { # fails, saying why, on one X doesn't have
  local one name kind all='' some='' known=/usr/share/X11/xkb/rules/base.lst
  local -a parts
  IFS=, read -ra parts <<<"${1// /}"
  for one in "${parts[@]}"; do
    [[ $one =~ ^([a-z]+)(\(([A-Za-z0-9_-]+)\))?$ ]] || { echo "   \"$one\" isn't like us or de(nodeadkeys)"; return 1; }
    name=${BASH_REMATCH[1]} kind=${BASH_REMATCH[3]}
    if [[ -r $known ]] && ! sed -n '/^! layout/,/^$/p' "$known" | grep -q "^  $name "; then
      echo "   X has no layout called $name (they are in $known)"; return 1
    fi
    all+=,$name some+=,$kind
  done
  [[ -n $all ]] || return 1
  LAYOUTS=${all#,} LAYOUT_VARIANTS=${some#,}
  [[ $LAYOUT_VARIANTS =~ [^,] ]] || LAYOUT_VARIANTS=
}

program_row() { # key, name, command: in PROGRAMS, in place of the key's own
  local i
  for i in "${!PROGRAMS[@]}"; do
    [[ ${PROGRAMS[i]} =~ ^\ *$1\ *\| ]] && { PROGRAMS[i]="$1 | $2 | $3"; return; }
  done
  PROGRAMS+=("$1 | $2 | $3")
}
has_key() { local r; for r in "${PROGRAMS[@]}"; do [[ $r =~ ^\ *$1\ *\| ]] && return 0; done; return 1; }

have_font() { [[ $(fc-list 2>/dev/null) == *'JetBrainsMono Nerd Font'* ]]; }

swatch() { # colours, as blocks on the terminal
  local c
  for c; do printf '\e[48;2;%d;%d;%dm   \e[0m' $((16#${c:1:2})) $((16#${c:3:2})) $((16#${c:5:2})); done
}

questions() {
  local place=$LOCATION e c n i zone extras=() had=$THEME mine=
  local -A about=(
    [net-panel]="The net panel (Alt+Ctrl+/) shows which program talks to whom. For that anyone in
   the group sudo may run one small reading program as root, without a password. Add it?"
    [login-screen]="Show your wallpaper, blurred, on the login screen (for everyone on this computer)?"
    [battery-off]="At 1% battery power off, rather than hibernate?"
    [amd]="Load the AMD graphics driver before the disk password? Only if you know a black
   screen there; it rebuilds the boot image."
    [kbd-light]="Light the keyboard while you type the disk password? It rebuilds the boot image.")
  zone=$(readlink -f "$root/etc/localtime" 2>/dev/null) || zone=
  cat <<EOF

This installs a light xmonad desktop beside Ubuntu's own, version $(cat "$src/VERSION").
A few questions first: Enter takes what is in the brackets. Nothing is changed
before you have seen the list at the end.

EOF
  while :; do
    ask "1. Keyboard layouts, the first one first, such as us,de(nodeadkeys)?" "$(layouts_shown)"
    layouts_read "$REPLY" && break
  done
  e=n; [[ $XKB_OPTIONS == *lv3:ralt_alt* ]] && e=y
  XKB_OPTIONS=${XKB_OPTIONS//,lv3:ralt_alt/}; XKB_OPTIONS=${XKB_OPTIONS//lv3:ralt_alt/}
  if yes_to "   Right Alt as a second Alt? No if you type letters with it (AltGr)." "$e"; then
    XKB_OPTIONS=${XKB_OPTIONS:+$XKB_OPTIONS,}lv3:ralt_alt
  fi
  while :; do
    ask "2. Where you are, latitude:longitude, for the night light (${zone#*/zoneinfo/})?" "$place"
    [[ ${REPLY// /} =~ $place_like ]] && { LOCATION=${REPLY// /}; break; }
    echo "   that isn't like 52.5:13.4"
  done

  local -a browsers=()
  for e in 'Firefox|firefox' 'LibreWolf|librewolf' 'Chromium|chromium' 'Chrome|google-chrome' 'Brave|brave-browser' 'Vivaldi|vivaldi'; do
    command -v "${e#*|}" >/dev/null && browsers+=("$e")
  done
  if ((${#browsers[@]} > 1)); then
    echo "3. Browser on Super+W?"
    for i in "${!browsers[@]}"; do echo "   $((i + 1)) ${browsers[i]%|*}"; done
    while :; do
      ask "  " 1
      [[ $REPLY =~ ^[1-9]$ ]] && ((REPLY <= ${#browsers[@]})) && break
    done
    c=${browsers[REPLY - 1]}
    program_row w "${c%|*}" "${c#*|}"
  elif ((${#browsers[@]} == 1)); then
    program_row w "${browsers[0]%|*}" "${browsers[0]#*|}"
    echo "3. Browser on Super+W: ${browsers[0]%|*}, the only one here"
  else
    echo "3. Browser on Super+W: none found, it stays x-www-browser"
  fi
  if ! has_key t && command -v telegram-desktop >/dev/null; then program_row t Telegram telegram-desktop; fi
  if ! has_key c && command -v claude-desktop >/dev/null; then program_row c Claude xm-claude; fi

  echo "4. Colours?"
  for e in purple blue green red; do THEME=$e; read_theme; printf '   %-7s %s\n' "$e" "$(swatch "${theme[@]}")"; done
  if [[ ! $had =~ ^(purple|blue|green|red)$ ]]; then   # four colours
    mine=$had had=yours; THEME=$mine; read_theme; printf '   %-7s %s\n' yours "$(swatch "${theme[@]}")"
  fi
  while :; do
    ask "  " "$had"
    if [[ $REPLY =~ ^(purple|blue|green|red)$ ]]; then THEME=$REPLY; read_theme; break
    elif [[ $REPLY == yours && -n $mine ]]; then THEME=$mine; read_theme; break; fi
  done

  echo "5. Optional, none of it needed:"
  for e in net-panel login-screen battery-off amd kbd-light; do
    fits "$e" || continue
    n=n; [[ " ${EXTRAS[*]} " != *" $e "* ]] || n=y
    if yes_to " - ${about[$e]}" "$n"; then extras+=("$e"); fi
  done
  EXTRAS=("${extras[@]}")

  if ! have_font && yes_to "6. Get the icon font (JetBrainsMono Nerd Font, 6 MB, from its GitHub releases)?" y; then font=1; fi
  if [[ $(session_now) != xmonad ]] && yes_to "7. Log in to this desktop from now on? (Ubuntu's own stays behind the gear on the login screen.)" y; then session=1; fi

  cat <<EOF

What it will do:
 - install ${#packages[@]} packages with apt, and what they need
 - copy the settings into ~/.config and ~/.local/bin, a line into ~/.bashrc and
   five photos into ~/Pictures/Wallpapers; a file of yours in the way is kept
   as NAME.bak-DATE
 - put the keyboard, touchpad and two device rules into /etc, and you into group video
EOF
  ((!${#EXTRAS[@]})) || echo " - add: ${EXTRAS[*]}"
  ((!font)) || echo " - get the icon font into ~/.local/share/fonts"
  ((!session)) || echo " - make XMonad the session you log in to"
  echo "./install.sh --uninstall takes all of it out again. Your answers are kept in config/settings."
  echo
  yes_to "Go on? sudo asks for your password next." y || stop "nothing was changed"

  # what the system says anyway stays empty: it follows a change there
  [[ $LOCATION != "$(timezone_place)" ]] || LOCATION=
  if [[ $LAYOUTS == "$(system_keyboard XKBLAYOUT)" && $LAYOUT_VARIANTS == "$(system_keyboard XKBVARIANT | sed 's/^,*$//')" ]]; then
    LAYOUTS='' LAYOUT_VARIANTS=''
  fi
  save_settings
  [[ -e $manifest ]] || first_login=1
}
first_login=0

# The answers into config/settings, its comments kept.
save_settings() {
  local file=$cfg/settings rows
  [[ -e $file ]] || cp "$cfg/settings.example" "$file"
  printf -v rows '  "%s"\n' "${PROGRAMS[@]}"
  Q_LAYOUTS=$LAYOUTS Q_LAYOUT_VARIANTS=$LAYOUT_VARIANTS Q_XKB_OPTIONS=$XKB_OPTIONS Q_LOCATION=$LOCATION \
  Q_THEME=$([[ $THEME == *" "* ]] && echo "\"$THEME\"" || echo "$THEME") Q_EXTRAS="(${EXTRAS[*]})" Q_ROWS=$rows perl -0pi -e '
    for my $k (qw(LAYOUTS LAYOUT_VARIANTS XKB_OPTIONS LOCATION THEME EXTRAS)) { s/^$k=.*$/$k=$ENV{"Q_$k"}/m }
    s/^PROGRAMS=\(\n.*?^\)$/PROGRAMS=(\n$ENV{Q_ROWS})/ms' "$file"
}

# Whether an optional part has anything to do on this machine.
fits() {
  case $1 in
    amd) [[ -e $sysfs/bus/pci/drivers/amdgpu ]] ;;
    kbd-light) [[ -e $sysfs/class/leds/asus::kbd_backlight ]] ;;
    login-screen) [[ -d $root/etc/gdm3 ]] ;;
    battery-off) compgen -G "$sysfs/class/power_supply/BAT*" >/dev/null ;;
  esac
}

# The icon font: this very file, or none.
font_url=https://github.com/ryanoasis/nerd-fonts/releases/download/v3.5.1/JetBrainsMono.tar.xz
font_sum=${XM_FONT_SUM:-04d5e8f903693f9dd13e16f867e994834e681eb3c72c0d337a770dcda09010cf}   # XM_: for the tests
get_font() {
  local dir=~/.local/share/fonts/JetBrainsMonoNerdFont tmp ok=0
  have_font && return 0
  echo ":: the icon font"
  tmp=$(mktemp -d)
  if command -v curl >/dev/null; then curl -fsSL --retry 2 -o "$tmp/font" "$font_url" && ok=1
  else wget -q -O "$tmp/font" "$font_url" && ok=1; fi
  if ((!ok)); then echo "!! could not get $font_url; ./install.sh --font tries again"
  elif ! echo "$font_sum  $tmp/font" | sha256sum -c --quiet 2>/dev/null; then
    echo "!! $font_url isn't the file it should be (its checksum differs): not installed"
  else
    mkdir -p "$dir"
    list "$dir"
    tar -xJf "$tmp/font" -C "$dir" --wildcards 'JetBrainsMonoNerdFont-Regular.ttf' 'JetBrainsMonoNerdFont-Bold.ttf' \
      'JetBrainsMonoNerdFont-Italic.ttf' 'JetBrainsMonoNerdFont-BoldItalic.ttf' 'OFL.txt' &&
      fc-cache -f "$dir" && echo "   $dir"
  fi
  rm -rf "$tmp"
}

# The session GDM starts for you: AccountsService keeps it. Yours to change
# without sudo. The one before is noted for --uninstall.
session_before=${XDG_STATE_HOME:-$HOME/.local/state}/xm-session-before
account() { busctl --system "$1" org.freedesktop.Accounts "/org/freedesktop/Accounts/User$EUID" org.freedesktop.Accounts.User "${@:2}" 2>/dev/null; }
session_now() { local s; s=$(account get-property Session) || true; s=${s#s \"}; echo "${s%\"}"; }
use_session() {
  local now
  now=$(session_now)
  [[ $now != xmonad ]] || return 0
  if account call SetSession s xmonad >/dev/null; then
    mkdir -p "${session_before%/*}"; echo "${now:-ubuntu}" >"$session_before"
    echo ":: XMonad is the session you log in to (the gear on the login screen has the others)"
  else
    echo "!! could not make XMonad your session: pick it with the gear on the login screen"
  fi
}

# --- files -------------------------------------------------------------------

# Every file or folder copied into your home: from, to.
copies() {
  local d f
  printf '%s\t%s\n' \
    "$(pick xmonad/xmonad.hs)" ~/.config/xmonad/xmonad.hs \
    "$src/xmonad/build" ~/.config/xmonad/build \
    "$(pick xmonad/xmobar)" ~/.config/xmobar \
    "$cfg/autostart/picom.desktop" ~/.config/autostart/picom.desktop \
    "$cfg/gtk-3.0/settings.ini" ~/.config/gtk-3.0/settings.ini \
    "$cfg/gtk-4.0/settings.ini" ~/.config/gtk-4.0/settings.ini \
    "$cfg/autorandr/postswitch" ~/.config/autorandr/postswitch \
    "$cfg/bash/history.bash" ~/.config/bash/history.bash \
    "$cfg/x11/Xresources" ~/.Xresources \
    "$cfg/x11/xsessionrc" ~/.xsessionrc \
    "$cfg/x11/xinputrc" ~/.xinputrc \
    "$(pick config/terminator/config)" ~/.config/terminator/config \
    "$cfg/xdg-desktop-portal/xmonad-portals.conf" ~/.config/xdg-desktop-portal/xmonad-portals.conf \
    "$cfg/x11/cursor-index.theme" ~/.icons/default/index.theme
  printf '%s\t%s\n' "$made/plain" ~/.local/share/xm-theme   # for xm-theme
  for d in dunst picom gammastep; do printf '%s\t%s\n' "$(pick config/$d)" ~/.config/"$d"; done
  for f in "$src"/xmonad/bin/xm-*; do printf '%s\t%s\n' "$(pick "xmonad/bin/${f##*/}")" ~/.local/bin/"${f##*/}"; done
}

# The photos that come with it: from, to. Not in copies: they are yours to delete.
wallpapers() {
  local f
  for f in "$cfg"/wallpapers/*.jpg; do printf '%s\t%s\n' "$f" ~/Pictures/Wallpapers/"${f##*/}"; done
}

# Every system file: the part it belongs to (base: always), from, to, its mode.
system_files() {
  local f
  for f in "$cfg"/system/xorg.conf.d/*.conf; do
    printf '%s\t' base "$(pick "config/system/xorg.conf.d/${f##*/}")" "$root/etc/X11/xorg.conf.d/${f##*/}"; echo 644
  done
  for f in "$cfg"/system/udev/*.rules; do
    printf '%s\t' base "$f" "$root/etc/udev/rules.d/${f##*/}"; echo 644
  done
  for f in "$cfg"/system/upower/*.conf; do
    printf '%s\t' battery-off "$f" "$root/etc/UPower/UPower.conf.d/${f##*/}"; echo 644
  done
  printf '%s\t%s\t%s\t%s\n' \
    amd "$cfg/system/dracut/xm-amdgpu.conf" "$root/etc/dracut.conf.d/xm-amdgpu.conf" 644 \
    kbd-light "$cfg/system/dracut/89-xm-kbdlight.rules" "$root/etc/udev/rules.d/89-xm-kbdlight.rules" 644 \
    kbd-light "$cfg/system/dracut/xm-kbdlight.conf" "$root/etc/dracut.conf.d/xm-kbdlight.conf" 644 \
    login-screen "$cfg/system/gdm/xm-login-logo.png" "$root/etc/gdm3/xm-login-logo.png" 644 \
    login-screen "$cfg/system/gdm/xm-login-screen" "$root/etc/gdm3/xm-login-screen.dconf" 644 \
    net-panel "$cfg/system/sbin/xm-netwatch-feed" "$root/usr/local/sbin/xm-netwatch-feed" 755 \
    net-panel "$cfg/system/sudoers.d/xm-netwatch" "$root/etc/sudoers.d/xm-netwatch" 440
}

wanted() { # part
  local p
  [[ $1 == base ]] && return 0
  for p in "${EXTRAS[@]}" "${asked[@]}"; do [[ $p == "$1" ]] && return 0; done
  return 1
}

listed() { grep -qsxF -- "$1" "$manifest"; }
list() { listed "$1" || echo "$1" >>"$manifest"; }

# The line in ~/.bashrc that loads the history settings.
# shellcheck disable=SC2016  # $HOME is for ~/.bashrc to fill in
bash_line='. "$HOME/.config/bash/history.bash"   # one history for every terminal, Ctrl+R (xmonad setup)'

# --- --check -----------------------------------------------------------------

# What differs from this repo, and what should be running and isn't.
# Changes nothing. Exits 1 if it found something.
check() {
  local from to part _ found=0 p
  echo ":: installed files (./install.sh --no-apt copies them again)"
  while IFS=$'\t' read -r from to; do
    if [[ ! -e $to ]]; then echo "   missing: $to"
    elif ! diff -rq "$from" "$to" >/dev/null 2>&1; then echo "   differs: $to"
    else continue; fi
    found=1
  done < <(copies)
  if ! grep -qsF .config/bash/history.bash ~/.bashrc; then
    echo "   ~/.bashrc doesn't load ~/.config/bash/history.bash"; found=1
  fi
  echo ":: system files (./install.sh copies them, with sudo)"
  while IFS=$'\t' read -r part from to _; do
    [[ $part == net-panel && $to == */sudoers.d/* ]] && continue   # only root can look
    if [[ ! -e $to ]]; then
      wanted "$part" || continue
      echo "   missing: $to"
    elif ! cmp -s "$from" "$to"; then echo "   differs: $to"
    else continue; fi
    found=1
  done < <(system_files)
  echo ":: programs xmonad starts (Alt+Q or a new login brings them back)"
  for p in xm-events xm-xwatch xm-loading xm-overview xm-gestures xm-wifi-agent \
           picom dunst xss-lock xmobar trayer copyq udiskie; do
    if ! pgrep -xu "$EUID" "$p" >/dev/null; then echo "   not running: $p"; found=1; fi
  done
  if ((found)); then return 1; fi
  echo "All as in the repo, version $(cat "$src/VERSION")."
}

# --- the system part (sudo) --------------------------------------------------

# A system file as this script puts it: noted in the manifest, or from a
# version before it noted them (they all name install.sh).
system_ours() { listed "$1" || sudo grep -qsF install.sh "$1"; }

install_system() {
  local part from to perm changed=' ' f p link=$root/usr/share/gdm/dconf/95-xm-login-screen
  local login_dir=$root/var/lib/xm-login
  mkdir -p ~/.config; touch "$manifest"

  # fd 3: sudo must not read the list
  while IFS=$'\t' read -r -u 3 part from to perm; do
    wanted "$part" || continue
    if [[ $part == amd && ! -e $sysfs/bus/pci/drivers/amdgpu ]]; then
      echo "!! amd: no card here uses the amdgpu driver, left out"; continue
    elif [[ $part == kbd-light && ! -e $sysfs/class/leds/asus::kbd_backlight ]]; then
      echo "!! kbd-light: no ASUS keyboard light here, left out"; continue
    elif [[ $part == login-screen && ! -d $root/etc/gdm3 ]]; then
      echo "!! login-screen: GDM isn't installed, left out"; continue
    fi
    if sudo cmp -s "$from" "$to"; then list "$to"; continue; fi
    # a file in sudoers.d that doesn't parse breaks sudo itself: check first
    if [[ $to == */sudoers.d/* ]] && ! sudo visudo -c -f "$from" >/dev/null; then
      echo "!! $from doesn't parse (visudo -c -f): not installed, the net panel can't read"; continue
    fi
    if sudo test -e "$to" && ! system_ours "$to"; then
      sudo mv "$to" "$to.bak-$stamp"
      echo "   moved old $to to $to.bak-$stamp"
    fi
    sudo install -D -o root -g root -m "$perm" "$from" "$to"
    list "$to"
    changed+="$part:${to##*/} "
    echo "   ${from/#"$made"/$src} -> $to"
  done 3< <(system_files)

  if [[ $changed =~ \ base:[^\ ]*\.rules ]]; then   # kbd-light's is for the initramfs only
    echo ':: keyboard light and battery charge limit: writable by group video'
    sudo udevadm control --reload
    sudo udevadm trigger --action=add --subsystem-match=leds --subsystem-match=power_supply
  fi
  # Brightness without sudo. Ubuntu's brightnessctl writes the files directly:
  # the screen backlight is writable by group video, the keyboard light by
  # group input. Joining input would let any program read raw keystrokes, so
  # the keyboard light is handed to video instead and only video is needed.
  if ! id -nG "$USER" | grep -qw video; then
    sudo usermod -aG video "$USER"
    echo '!! added you to group video: log out and back in for brightness keys'
  fi
  # Touchpad and keyboard layouts for X11 sessions (GNOME on Wayland keeps its own).
  if [[ $changed == *keyboard.conf* || $changed == *touchpad.conf* ]]; then
    echo '   touchpad and layouts apply at the next login'
  fi
  # UPower reads its drop-in folder at start
  if [[ $changed == *" battery-off:"* ]]; then sudo systemctl restart upower; fi

  # amdgpu, the keyboard light in the initramfs (see the files). Ubuntu builds it with dracut:
  # update-initramfs is dracut's wrapper and /etc/initramfs-tools is unused.
  if [[ $changed == *" amd:"* || $changed == *" kbd-light:"* ]]; then
    echo '   rebuilding the initramfs of every installed kernel'
    if ! sudo update-initramfs -u -k all; then
      for f in xm-amdgpu.conf xm-kbdlight.conf; do   # so the next run tries again
        [[ $changed != *":$f "* ]] || sudo rm -f "$root/etc/dracut.conf.d/$f"
      done
      stop "the initramfs rebuild failed (is /boot full?); run ./install.sh again"
    fi
  fi

  # Login screen: the wallpaper, blurred and darkened. GDM builds its
  # settings from /usr/share/gdm/dconf at every start; ours lives in /etc/gdm3
  # and is linked in there, as Debian's own 90-debian-settings is. The image
  # goes in a folder of yours that GDM can read, so xm-login-image can keep
  # it current without sudo.
  if wanted login-screen && [[ -d $root/etc/gdm3 ]]; then
    f=$root/etc/gdm3/xm-login-screen.dconf
    if [[ $changed == *xm-login-screen.dconf* || $(readlink "$link") != "$f" ]]; then
      sudo ln -sfn "$f" "$link"
      sudo "$root/usr/share/gdm/generate-config"
      echo "   the login screen changes the next time it shows"
    fi
    if [[ ! -O $login_dir ]]; then
      sudo install -d -o "$USER" -g "$(id -gn)" -m 755 "$login_dir"
      echo "   $login_dir: the login screen's image, yours, readable by GDM"
    fi
  fi

  for p in amd kbd-light login-screen net-panel battery-off; do
    wanted "$p" || echo "   left out (config/settings says what it does): --$p"
  done
}

# --- --uninstall -------------------------------------------------------------

# Puts back what was there before PATH was installed: the newest .bak-DATE.
# $2: sudo, for a system file.
restore() {
  local baks=("$1".bak-*)
  if [[ -e ${baks[-1]} || -L ${baks[-1]} ]]; then
    ${2:-} mv "${baks[-1]}" "$1"
    echo "   $1: yours is back (${baks[-1]##*/})"
  fi
}

uninstall_system() {
  local part from to _ gone=' ' link=$root/usr/share/gdm/dconf/95-xm-login-screen
  echo ":: system files"
  while IFS=$'\t' read -r -u 3 part from to _; do
    sudo test -e "$to" || continue
    if ! sudo cmp -s "$from" "$to" && ! system_ours "$to"; then
      echo "   kept, not from here: $to"; continue
    fi
    sudo rm -f "$to"
    echo "   removed $to"
    gone+="$part:${to##*/} "
    restore "$to" sudo
  done 3< <(system_files)
  if [[ $gone == *.rules* ]]; then sudo udevadm control --reload; fi
  if [[ $gone == *" battery-off:"* ]]; then sudo systemctl restart upower; fi
  if [[ $gone == *" amd:"* || $gone == *" kbd-light:"* ]]; then
    echo '   rebuilding the initramfs of every installed kernel'
    sudo update-initramfs -u -k all || echo "!! the initramfs rebuild failed (is /boot full?): sudo update-initramfs -u -k all" >&2
  fi
  if [[ -L $link && $(readlink "$link") == "$root/etc/gdm3/xm-login-screen.dconf" ]]; then
    sudo rm -f "$link"
    sudo "$root/usr/share/gdm/generate-config"
    echo "   the login screen is Ubuntu's again"
  fi
  if [[ -d $root/var/lib/xm-login ]]; then
    sudo rm -rf "$root/var/lib/xm-login"
    echo "   removed $root/var/lib/xm-login"
  fi
}

uninstall_home() {
  local from to path tmp bin
  local -A ours=()
  echo ":: your home"
  while IFS=$'\t' read -r from to; do ours[$to]=$from; done < <(copies; wallpapers)
  while IFS= read -r path; do
    [[ $path == "$HOME"/?* && $path != *..* ]] || continue   # system files: above
    if [[ -e $path || -L $path ]]; then
      if [[ -n ${ours[$path]:-} ]] && ! diff -rq "${ours[$path]}" "$path" >/dev/null 2>&1; then
        mv "$path" "$path.changed-$stamp"
        echo "   $path isn't as in the repo: kept as ${path##*/}.changed-$stamp"
      else
        rm -rf "$path"
        echo "   removed $path"
      fi
    fi
    restore "$path"
    case ${path%/*} in
      ~|~/.config|~/.local/bin) ;;
      *) rmdir --ignore-fail-on-non-empty "${path%/*}" 2>/dev/null || true ;;
    esac
  done <"$manifest"
  if grep -qsF .config/bash/history.bash ~/.bashrc; then
    tmp=$(mktemp)
    perl -0pe 's/\n?^[^\n]*\.config\/bash\/history\.bash[^\n]*\n//mg' ~/.bashrc >"$tmp"
    cat "$tmp" >~/.bashrc   # written in place: it may be a link
    rm -f "$tmp"
    echo "   ~/.bashrc: our line taken out"
  fi
  if [[ -r $session_before ]]; then
    if [[ $(session_now) == xmonad ]] && account call SetSession s "$(<"$session_before")" >/dev/null; then
      echo "   you log in to $(<"$session_before") again"
    fi
    rm -f "$session_before"
  fi
  rm -f ~/.local/state/xm-first-login
  # the compiled xmonad.hs would go on running without its source
  for bin in "${XDG_DATA_HOME:-$HOME/.local/share}" "${XDG_CACHE_HOME:-$HOME/.cache}"; do
    rm -f "$bin"/xmonad/xmonad-*-linux "$bin"/xmonad/xmonad.errors
  done
  rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/xmonad/build"
  rmdir "${XDG_DATA_HOME:-$HOME/.local/share}/xmonad" "${XDG_CACHE_HOME:-$HOME/.cache}/xmonad" 2>/dev/null || true
  rm -f "$manifest"
}

uninstall() {
  if [[ ${XDG_CURRENT_DESKTOP:-} == xmonad ]] && ((!force)); then
    stop "you are in the session this takes away (its log out would go too): log in to Ubuntu's own, then run it there (--force: do it anyway)"
  fi
  [[ -e $manifest ]] || stop "nothing here was installed by install.sh (no $manifest)"
  if ((apt)); then uninstall_system; fi
  uninstall_home
  if [[ $(git -C "$src" config --get core.hooksPath 2>/dev/null) == hooks ]]; then
    git -C "$src" config --unset core.hooksPath
  fi
  echo
  if ((!apt)); then echo "The system files are still there: ./install.sh --uninstall needs sudo for them."; fi
  cat <<EOF
Left as they are:
  the packages (sudo apt remove xmonad takes "XMonad" off the login screen;
    the list is in install.sh)
  your commands since: ~/.local/state/bash/history (~/.bash_history is as before)
  what the scripts remember: ~/.local/state/xm-*
  your account's membership of group video, and config/settings in this folder
EOF
  if ((!apt)); then touch "$manifest"; fi   # so that a second run can do the rest
}

# --- into place --------------------------------------------------------------

((EUID)) || stop "run it as yourself, without sudo: it asks for sudo where it needs it"

if [[ $mode == install ]] && ((!force)); then
  # shellcheck disable=SC1091
  system=$(. "$root/etc/os-release" 2>/dev/null; echo "${ID:-unknown} ${VERSION_ID:-}")
  [[ $system == 'ubuntu 26.04' ]] ||
    stop "this is $system; the setup is made for and tested on Ubuntu 26.04 only. Nothing was changed (--force: try anyway)"
fi

if [[ $mode == install ]] && ((!apt)) && ! command -v xmonad >/dev/null; then
  stop "xmonad isn't installed yet: run ./install.sh first, without --no-apt. Nothing was changed"
fi

settings
# A first install in a terminal, or --setup: the questions. Not with --no-apt,
# and never where nobody can answer (a script): config/settings.example then.
if [[ $mode == install ]] && ((apt)) &&
   { ((setup)) || { [[ ! -e $cfg/settings && -t 0 && -t 1 ]]; }; }; then
  questions
  settings
fi
make_yours
case $mode in
  check) check; exit ;;
  uninstall) uninstall; exit ;;
esac

if [[ ! -e $cfg/settings ]]; then
  cp "$cfg/settings.example" "$cfg/settings"
  echo ":: config/settings made from config/settings.example: your layouts, place, programs"
fi

if ((apt)); then
  echo ":: installing packages"
  sudo apt-get update || echo "!! apt-get update failed, going on with the package lists there are"
  sudo apt-get install -y "${packages[@]}"
  echo ":: system files"
  install_system
fi

mkdir -p ~/.config   # a fresh account has none yet
touch "$manifest"

put() { # source destination
  local from=$1 to=$2 new=0
  if [[ -f $to && -f $from ]] && ! cmp -s "$from" "$to"; then new=1; fi
  if listed "$to"; then
    :   # ours
  elif [[ -d $to && ! -L $to ]] && rmdir "$to" 2>/dev/null; then
    :   # was an empty folder
  elif [[ -L $to ]] || { [[ -e $to ]] && ! diff -rq "$from" "$to" >/dev/null 2>&1; }; then
    mv "$to" "$to.bak-$stamp"
    echo "   moved old $to to $to.bak-$stamp"
  fi
  rm -rf "$to"
  cp -rp "$from" "$to"   # keep timestamps: unchanged files don't trigger rebuilds
  # changed, but older than what was built from the one before (the first theme
  # again): xmonad kept the old colours
  ((!new)) || touch "$to"
  list "$to"
  # after the questions the list has been seen: no line for each of ~80 files
  ((first_login)) || echo "   ${from/#"$made"/$src} -> $to"
}

echo ":: copying"
mkdir -p ~/.config ~/.local/bin
chmod +x "$src"/xmonad/bin/xm-* "$src/xmonad/build"
chmod +x "$cfg/autorandr/postswitch"
while IFS=$'\t' read -r from to; do
  mkdir -p "$(dirname "$to")"
  put "$from" "$to"
done < <(copies)
# scripts this script put there before and the repo no longer has (xm-keys)
while read -r path; do
  if [[ $path == "$HOME"/.local/bin/xm-* && ! -e $src/xmonad/bin/${path##*/} ]]; then
    rm -f "$path"
    grep -vxF "$path" "$manifest" >"$manifest.tmp"; mv "$manifest.tmp" "$manifest"
    echo "   removed $path (gone from the repo)"
  fi
done < <(cat "$manifest")

# The shared bash history: starts with what ~/.bash_history has (left as it
# is), then ~/.bashrc loads it. Each old command gets time 0: bash needs a time
# before every command, or it reads the file line by line.
hist=~/.local/state/bash/history
if [[ ! -e $hist && -s ~/.bash_history ]]; then
  mkdir -p "${hist%/*}"
  (umask 077
   if [[ $(head -n 1 ~/.bash_history) =~ ^#[0-9]+$ ]]; then cat ~/.bash_history
   else sed '/^#[0-9]\+$/d; s/^/#0\n/' ~/.bash_history; fi >"$hist")
  echo "   ~/.bash_history copied into $hist"
fi
if ! grep -qsF .config/bash/history.bash ~/.bashrc; then
  printf '\n%s\n' "$bash_line" >>~/.bashrc
  echo "   ~/.bashrc: one line added at the end (open terminals: . ~/.bashrc)"
fi

# xmonad prefers ~/.xmonad over ~/.config/xmonad whenever that folder exists.
if [[ -d ~/.xmonad ]]; then
  if rmdir ~/.xmonad 2>/dev/null; then
    echo "   removed empty ~/.xmonad (it would hide ~/.config/xmonad)"
  else
    echo "!! ~/.xmonad is not empty and hides ~/.config/xmonad: move it away"
  fi
fi

mkdir -p ~/Pictures/Screenshots ~/Pictures/Wallpapers
while IFS=$'\t' read -r from to; do
  # noted before: it's there, or you deleted it and it stays away
  if listed "$to" || [[ -e $to ]]; then continue; fi
  cp -p "$from" "$to"
  list "$to"
  ((first_login)) || echo "   $from -> $to"
done < <(wallpapers)

# the login screen's image (does nothing until the sudo part made its folder)
~/.local/bin/xm-login-image || echo "!! the login screen's image could not be made"

# neither the bar nor the pop-ups have a picture without it
if ((font)); then get_font; fi
if ! have_font; then
  echo '!! The font "JetBrainsMono Nerd Font" is missing: the icons on the bar and in the pop-ups'
  echo '   would be empty boxes. ./install.sh --font gets it (6 MB, from its GitHub releases).'
fi
for p in "${missing_programs[@]}"; do echo "!! $p: install it, or change PROGRAMS in config/settings"; done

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
if ((session)); then use_session; fi
if ((first_login)); then
  mkdir -p ~/.local/state; touch ~/.local/state/xm-first-login   # xmonad opens the help window once
fi
if [[ $(session_now) == xmonad ]]; then echo "Done. Log out and in again."
else echo 'Done. Log out, pick "XMonad" on the login screen (gear icon), log in.'; fi
cat <<'EOF'
Wallpaper: Super+S picks one, Super+] is the next; put your own in ~/Pictures/Wallpapers.
Shortcuts: Alt+/ (again to close). Net panel: Alt+Ctrl+/. Programs: Super+letter. Keyboard layout: Super+Space (last used first). Window layouts: Alt+Space.
Monitors: Alt+Shift+D. Save a layout there and autorandr reapplies it on plug-in.
EOF
