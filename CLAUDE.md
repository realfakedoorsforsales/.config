# .config — light xmonad/xmobar setup

Asus Zenbook UM535QE (AMD + NVIDIA, PRIME on-demand), Ubuntu 26.04, X11.
Light on purpose: ~/dev/dotfiles is reference only, don't port its weight.

## Keys
- Alt = xmonad/system (windows, layouts, resize, workspaces); Super+letter = programs.
  Never mix Mod+Shift into the program scheme.
- Super+Space = keyboard layout (gb/by/ru); Alt+Space = window layout.
  Volume, brightness and keyboard light are on the Fn keys.
- New or changed binding: check it collides with nothing, then update README's key
  table and the cheat sheet.

## Behaviour rules
- Every user-visible state change shows a dunst pop-up (top-right).
- Never dim or lock while a video plays.
- No confirmation dialogs (the power key acts at once).
- Bar fields keep a fixed width (nothing jumps when the net speed changes).

## Workflow
- Edit in this repo, never in ~/.config or ~/.local/bin directly.
- Deploy with `./install.sh --no-apt` (copy + recompile, no sudo). Anything needing
  sudo (`./install.sh`, apt): give the user the command and wait for "done".
- Never leave xmonad.hs uncompiled (a broken build gives a black screen at login).
  Before calling a change done, run `python3 -m unittest discover -s tests` and
  name what only real hardware can confirm.
- Don't commit or push unless asked.
- Asked for propositions: give numbered, independent items the user can pick from.
- Ambiguous target (bar vs window highlight, etc.): ask one question first.
  When changing a visual value, state the old one so a revert is cheap.
- "Why…?" questions: explain first; fix only when asked.
- After an interrupted session, re-read files before resuming.
