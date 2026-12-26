# frostmonad — a light, frosted-glass xmonad desktop (this folder: ~/dev/.config)

Asus Zenbook UM535QE (AMD + NVIDIA, PRIME on-demand), Ubuntu 26.04, X11.
Light on purpose: ~/dev/dotfiles is reference only, don't port its weight.

## Keys
- Alt = xmonad/system (windows, layouts, resize, workspaces); Super+letter = programs;
  Super alone (a tap) = the overview of all workspaces.
  Never mix Mod+Shift into the program scheme.
- Super+Space = keyboard layout, last used first (xm-kbd; not XKB's grp: toggle);
  Alt+Space = window layout. Alt+/ = help window, Alt+Ctrl+/ = net panel, Alt+Ctrl+Z = night
  light panel, Alt+Ctrl+T = theme panel (all toggle; Claude takes Ctrl+Shift+/).
  Volume, brightness and keyboard light are on the Fn keys.
- Removed on purpose, don't bring back: Alt+1..9, Alt+Shift+1..9, Alt+J/K/M,
  Alt+Shift+J/K, Alt+X, Alt+F1 / Alt+Shift+/ (terminal cheat sheet).
- New or changed binding: check it collides with nothing, give it a short
  description in xmonad.hs (a pair of keys next to each other with the same
  description shares one line: "Previous / next wallpaper"; a key name the help
  window can't draw goes in KEYCAPS in xm-keys-hold), then redraw the README's
  picture (`python3 tests/shoot_help.py`; test_static fails until you do).

## Behaviour rules
- Every user-visible state change shows a dunst pop-up (top-right).
- Never dim or lock while a video plays.
- Everything that opens or closes on screen (programs, the bar and tray, any
  new window of ours) appears and disappears as programs do: frosted while it
  opens, a frost puff where it closed (xm-loading; the bar and tray, nearly
  black, open through such a puff too: frosted they were grey); the space it frees is
  taken only once its puff is gone (closingSlot in xmonad.hs). Only glass windows (help,
  net panel, night light, theme, workspaces) and the welcome/goodbye screens (xm-splash: a blur over the whole
  screen, like the lock) fade in and out instead. Hidden is not closed: a workspace
  switch or fullscreen video hiding something shows no effect either way
  (only Alt+Tab does: the window grows over the video and shrinks away).
- The sign: wherever something takes its time (login, log out, reboot, shut
  down, a program slow to start) the Haskell logo is drawn, with a GHCi prompt
  under it. One look, all of it in xm-logo; never a second logo, spinner or
  caption style:
  - One size: letters 1/45 of the monitor's height (24 px at 1080), the logo
    exactly as wide as its prompt, cursor included. No size of its own anywhere.
  - The prompt is `λ> :command thing` with a blinking block cursor, a command
    GHCi has (:load, :reload, :quit), a thing of one word: `:load xmonad` (login),
    `:quit xmonad` (log out), `:reload system` (reboot), `:quit system` (shut
    down), `:load Claude` (a program, by its name: NAMES). New ones go in
    PROMPTS. Pop-ups keep plain words ("Shutting down").
  - Login, log out, reboot, shut down: the logo is drawn (undrawn) by the pen,
    never just shown. Over a program, experimental: its three colours light up
    in turn (LOADING = "lit" in xm-logo); keep the other look, drawn and undrawn
    by the pen ("drawn"). Once the program is there the frost goes at once, but
    the logo finishes its round, or its stroke, before it fades. Light letters
    on the dark screens, dark purple on frost.
  - Over a program only after 0.8 s of frost (SIGN_AFTER): most starts never
    show it. At once, with the frost, over a "ghost": a program whose window
    looks loaded and isn't. Both stay till it really shows something (8 s at
    most). Ghosts are learned from xm-loading's log, never listed by name.
  - Never over a browser's private window: no logo, no hold, nothing in the log.
  - Experimental, off, keep it: every program at once (SIGN_ALL in xm-loading).
- No confirmation dialogs (the power key acts at once).
- Windows open on the current workspace: no per-program workspace rules, and
  programs' own requests to move (_NET_WM_DESKTOP) are ignored.
- Bar fields keep a fixed width (nothing jumps when the net speed changes).

## Layout
- xmonad/ = the XMonad environment (xmonad.hs, build, xmobar/, bin/xm-*);
  config/ = other programs' settings, config/system/ = files installed with sudo
  (into /etc, and the net panel's root helper into /usr/local/sbin; GDM's
  login-screen file is linked from /etc/gdm3 into /usr/share/gdm/dconf);
  tests/; hooks/ (git core.hooksPath); .claude/ = Claude's review agents, the
  adversarial-diff-review skill and reviews/ (one record per review);
  .github/ = GitHub's workflows (tests, release). At the top: install.sh, get.sh
  (the README's one command), VERSION, CHANGELOG.md, README.md, LICENSE. A new
  file goes in one of these.
- Other people install this too. What is personal (layouts, place, programs)
  goes in config/settings (git ignores it; its shared form is
  config/settings.example) and install.sh puts it into the files, never
  straight into a tracked file. What changes the system beyond this desktop is
  an EXTRAS part, off by default. Whatever install.sh adds, --uninstall takes out.
  What a newcomer must choose is a question in install.sh (questions), with the
  answer ready, so that Enter all the way gives a working desktop.
- Colours of the theme are written "#rrggbb" and only as the four purples (or
  their shades, SHADES in xm-theme): xm-theme swaps those for THEME, for install.sh and for
  its panel. A new file with colours: add it to paint in install.sh.
- The bar must fit from 1280 px: a new field says in xm-bar config from which width
  it shows. Glass windows fit the monitor (fitted in xm-keys-hold).

## Workflow
- Edit in this repo, never in ~/.config or ~/.local/bin directly.
- Deploy with `./install.sh --no-apt` (copy + recompile, no sudo). Anything needing
  sudo (`./install.sh`, apt): give the user the command and wait for "done".
- Never leave xmonad.hs uncompiled (a broken build gives a black screen at login).
  Before calling a change done, run `tests/run` and name what only real hardware
  can confirm.
- Tests run in parallel: `tests/run` (one process per test class, half the cores),
  never `unittest discover`, which takes them one after another. While working, run
  only the classes a change touches, independent ones side by side. So every
  test stands alone: its own Sandbox and Xvfb, nothing shared, no fixed display, port
  or file. A class over ~20 s: split it or add it to PER_TEST in tests/run. One that
  counts frames or CPU: QUIET there (those run last), and a limit well clear of what
  measuring itself takes. One `tests/run` at a time (a second waits).
- Testing on the real machine (anything outside Xvfb that touches the live screen,
  sound, power, network or settings): first note the current settings, then show a
  dunst pop-up saying what is being tested and the clock time the settings will be
  back ("Testing the dim, settings back at 14:35"). Put them back after the test,
  also when it fails or is interrupted; if it runs late, show a new time.
- Don't commit or push unless asked.
- Ask before deleting anything big or slow to get back (an OS image, a virtual
  machine's disk, a dataset, a build cache of gigabytes), also when Claude
  downloaded or made it, and at a task's clean-up: say its size and what getting it
  back takes. The clean Ubuntu for testing install.sh stays in ~/.cache/xm-vm-test/.
- Versions: VERSION (X.Y.Z: last for fixes, middle for features or keys, first
  for big changes) with a CHANGELOG.md entry; when asked to release, commit
  and tag vX.Y.Z (annotated). A full review ends with a stamp: a record in
  .claude/reviews/YYYY-MM-DD.md and a review/YYYY-MM-DD tag on the fixed
  commit; the next review starts from the latest review/* tag.
- Asked for propositions: give numbered, independent items the user can pick from.
- Ambiguous target (bar vs window highlight, etc.): ask one question first.
  When changing a visual value, state the old one so a revert is cheap.
- "Why…?" questions: explain first; fix only when asked.
- After an interrupted session, re-read files before resuming.
