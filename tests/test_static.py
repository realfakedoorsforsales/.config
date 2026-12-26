"""Checks that need no screen: the scripts, the key bindings as xmonad.hs
really builds them, the README, and settings you chose on purpose."""
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import shoot_help
from xmtest import Sandbox, BIN, MODS, REPO, bindings, cheat_sheet, key_dump, xmonad_source

SHELL_SCRIPTS = sorted(
    p for p in [*BIN.glob("xm-*"), REPO / "xmonad/build", REPO / "config/autorandr/postswitch",
                REPO / "install.sh", REPO / "get.sh", REPO / "config/x11/xsessionrc", REPO / "tests/run",
                REPO / "hooks/pre-push", REPO / "config/bash/history.bash", REPO / "config/system/sbin/xm-netwatch-feed",
                REPO / "config/settings.example"]
    if re.match(r"#!.*\b(ba)?sh\b", p.read_text().split("\n", 1)[0]) or p.name in ("xsessionrc", "history.bash", "settings.example"))
PY_SCRIPTS = sorted(p for p in BIN.glob("xm-*") if "python3" in p.read_text().split("\n", 1)[0])


def text(path):
    return (REPO / path).read_text()


class Scripts(unittest.TestCase):
    def test_shell_scripts_pass_shellcheck(self):
        check = ["shellcheck", "-S", "warning", "-f", "gcc"]
        scripts = [str(p) for p in SHELL_SCRIPTS if p.name != "xsessionrc"]
        out = subprocess.run(check + scripts, capture_output=True, text=True).stdout
        # xsessionrc has no #! line: Xsession sources it with sh
        out += subprocess.run(check + ["--shell=sh", str(REPO / "config/x11/xsessionrc")],
                              capture_output=True, text=True).stdout
        self.assertEqual(out, "", "shellcheck warnings")

    def test_python_scripts_compile(self):
        for p in PY_SCRIPTS + sorted((REPO / "tests").glob("*.py")):
            with self.subTest(script=p.name):
                compile(p.read_text(), str(p), "exec")

    def test_python_scripts_pass_pyflakes(self):
        """What shellcheck is for the bash scripts: a misspelt name or a
        missing import in a branch that rarely runs (an error path) only
        failed when it ran."""
        files = [str(p) for p in PY_SCRIPTS + sorted((REPO / "tests").glob("*.py"))]
        r = subprocess.run([sys.executable, "-m", "pyflakes", *files], capture_output=True, text=True)
        self.assertEqual(r.stdout + r.stderr, "", "pyflakes warnings")

    def test_no_test_can_reach_the_real_backlight(self):
        """xm-dim writes the backlight itself, past the brightnessctl stub: a
        sandbox without a fake /sys once turned the real screen black."""
        sb = Sandbox()
        self.addCleanup(sb.cleanup)
        self.assertTrue(sb.env["XM_SYS"].startswith(str(sb.root)))
        self.assertIn("file=${XM_SYS:-/sys}/", text("xmonad/bin/xm-dim"))

    def test_every_script_is_executable_in_the_repo(self):
        for p in sorted(BIN.glob("xm-*")):
            with self.subTest(script=p.name):
                self.assertTrue(os.access(p, os.X_OK))

    def test_python_imports_are_installed_by_install_sh(self):
        """xm-wallpaper-fade, xm-lock-image and xm-login-image need Pillow."""
        uses_pil = [p.name for p in PY_SCRIPTS if re.search(r"^from PIL|^import PIL", p.read_text(), re.M)]
        self.assertTrue(uses_pil)
        self.assertIn("python3-pil", install_packages(), f"{uses_pil} import PIL")

    def test_version_and_changelog_agree(self):
        """VERSION is X.Y.Z, and CHANGELOG.md's newest entry is for it."""
        version = text("VERSION").strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        newest = re.search(r"(?m)^## (\S+)", text("CHANGELOG.md"))
        self.assertTrue(newest, "no entry in CHANGELOG.md")
        self.assertEqual(newest.group(1), version, "VERSION changed without a CHANGELOG.md entry")
        self.assertIn('$src/VERSION', text("install.sh"))

    def test_a_licence_and_no_settings_of_yours_in_git(self):
        self.assertIn("BSD 3-Clause License", text("LICENSE"))
        self.assertIn("/config/settings\n", text(".gitignore"))
        for name in ("LAYOUTS", "LAYOUT_VARIANTS", "XKB_OPTIONS", "LOCATION", "THEME", "PROGRAMS", "EXTRAS"):
            self.assertRegex(text("config/settings.example"), rf"(?m)^{name}=")
        self.assertRegex(text("config/settings.example"), r"(?m)^EXTRAS=\(\)$", "a plain install adds a risky part")

    def test_install_sh_installs_what_the_tests_need(self):
        for pkg in ("xvfb", "shellcheck", "python3-pyflakes"):
            self.assertIn(pkg, install_packages())

    def test_install_sh_turns_on_the_pre_push_tests(self):
        self.assertIn('config core.hooksPath hooks', text("install.sh"))
        self.assertTrue(os.access(REPO / "hooks/pre-push", os.X_OK))

    def test_install_sh_loads_amdgpu_in_the_initramfs(self):
        """Loaded only after the disk unlock, amdgpu once found the panel link
        dead: black screen. Ubuntu builds the initramfs with dracut, so it goes
        in dracut.conf.d (initramfs-tools' modules file is ignored), and
        installing it must rebuild every kernel's initramfs."""
        conf = text("config/system/dracut/xm-amdgpu.conf")
        self.assertIn('force_drivers+=" amdgpu "', conf)
        sh = text("install.sh")
        self.assertIn('"$root/etc/dracut.conf.d/xm-amdgpu.conf"', sh)
        self.assertIn("sudo update-initramfs -u -k all", sh)
        self.assertNotIn("/etc/initramfs-tools/modules", sh)

    def test_the_keyboard_light_at_the_disk_password(self):
        """Its driver loaded only after the unlock: the password was typed
        blind. The rule may act in the initramfs only: in the running system
        it would undo the level you chose."""
        conf = text("config/system/dracut/xm-kbdlight.conf")
        self.assertIn('force_drivers+=" asus_nb_wmi "', conf)
        self.assertIn('install_items+=" /etc/udev/rules.d/89-xm-kbdlight.rules "', conf)
        rules = [l for l in text("config/system/dracut/89-xm-kbdlight.rules").splitlines() if not l.startswith("#")]
        self.assertEqual(len(rules), 1)
        self.assertIn('TEST=="/etc/initrd-release"', rules[0])
        self.assertIn('ATTR{brightness}="1"', rules[0], "33%: level 1 of 3")

    def test_install_sh_sets_up_the_login_screen(self):
        """GDM shows the file xm-login-image writes; GDM compiles its settings
        from /usr/share/gdm/dconf, so ours is linked in there after Debian's
        (90-), and the folder is the user's so wallpaper changes need no sudo."""
        conf = text("config/system/gdm/xm-login-screen")
        folder = re.search(r'"XM_LOGIN_DIR", "([^"]+)"', text("xmonad/bin/xm-login-image")).group(1)
        self.assertIn(f"background-picture-uri='file://{folder}/background.png'", conf)
        self.assertIn("[com/ubuntu/login-screen]", conf)
        self.assertIn("accent-color='pink'", conf, "the desktop's Yaru-magenta")
        sh = text("install.sh")
        self.assertIn('"$root/etc/gdm3/xm-login-screen.dconf"', sh)
        self.assertIn("link=$root/usr/share/gdm/dconf/95-xm-login-screen", sh)
        self.assertIn('sudo "$root/usr/share/gdm/generate-config"', sh)
        self.assertIn(f"login_dir=$root{folder}\n", sh)
        self.assertIn('sudo install -d -o "$USER" -g "$(id -gn)" -m 755 "$login_dir"', sh)

    def test_login_screen_logo_is_see_through(self):
        """Ubuntu's ink-splash logo at the bottom of the login screen: white
        ink on see-through (the white of the picture it came from gone),
        small enough for GDM's bottom strip, installed where the setting points."""
        from PIL import Image
        conf = text("config/system/gdm/xm-login-screen")
        self.assertIn("[org/gnome/login-screen]\nlogo='/etc/gdm3/xm-login-logo.png'", conf)
        self.assertIn('"$root/etc/gdm3/xm-login-logo.png" 644', text("install.sh"))
        img = Image.open(REPO / "config/system/gdm/xm-login-logo.png")
        self.assertEqual(img.mode, "RGBA")
        self.assertLessEqual(img.height, 200)
        self.assertEqual(img.getpixel((0, 0))[3], 0, "the corner is see-through")
        colours = {(r, g, b) for r, g, b, a in img.get_flattened_data() if a}
        self.assertEqual(colours, {(255, 255, 255)}, "white ink only")

def install_packages():
    block = re.search(r"^packages=\((.*?)^\)", text("install.sh"), re.S | re.M).group(1)
    return {w for line in block.splitlines() for w in line.split("#")[0].split()}


def help_window_layout():
    """xm-keys-hold's functions that turn the sheet into rows of keycaps and
    columns (the part between its markers; the rest needs held keys and GTK)."""
    src = (BIN / "xm-keys-hold").read_text()
    part = src[src.index("# --- sheet -> rows"):src.index("\nCSS = b")]
    ns = {}
    exec(compile(part, "xm-keys-hold", "exec"), ns)
    return ns


class KeyBindings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.final, cls.named, cls.count = key_dump()
        cls.hw = help_window_layout()
        cls.sections = cls.hw["sections"](cheat_sheet())

    def rows(self):
        return [(title, alts, desc) for title, rows in self.sections for alts, desc in rows]

    def test_help_window_draws_every_key_as_keycaps(self):
        """No "<XF86AudioMute>" or "<Return>" left: a key it can't draw
        needs a line in KEYCAPS."""
        for _, alts, desc in self.rows():
            for caps in alts:
                with self.subTest(key=caps, desc=desc):
                    for cap in caps:
                        self.assertNotRegex(cap, r"[<>]|XF86", "not in KEYCAPS")
                        self.assertLessEqual(len(cap), 6, "too long for a keycap")

    def test_help_window_shows_the_swipe_with_the_workspace_keys(self):
        """xm-gestures' three-finger swipe isn't a key: sheetLines adds it,
        fingers right (back) first, as Previous / next."""
        self.assertIn(("Workspaces", [["\U000F073F"], ["\U000F073E"]], "Previous / next, 3 fingers"),
                      self.rows())

    def test_help_window_puts_modifiers_in_one_order(self):
        order = self.hw["MOD_ORDER"]
        for _, alts, _ in self.rows():
            for caps in alts:
                mods = [c for c in caps if c in order]
                self.assertEqual(mods, sorted(mods, key=order.index), caps)
        caps = self.hw["caps"]
        self.assertEqual(caps("Alt+Shift+Ctrl+<L>"), ["Ctrl", "Alt", "Shift", "←"])
        self.assertEqual(caps("<XF86AudioRaiseVolume>"), ["Fn", "F3"])
        self.assertEqual(caps("Super+t"), ["Super", "T"])

    def test_help_window_pairs_share_a_line(self):
        """Keys next to each other with one description: one row, the
        modifiers drawn once ("Super [ / ]")."""
        rows = {desc: alts for _, alts, desc in self.rows()}
        shared = self.hw["shared"]
        self.assertEqual(shared(rows["Previous / next wallpaper"]), (["Super"], [["["], ["]"]]))
        self.assertEqual(shared(rows["Focus monitor 1 / 2 / 3"]), (["Alt"], [["W"], ["E"], ["R"]]))
        self.assertEqual(shared(rows["Next / previous window"]), (["Alt"], [["Tab"], ["Shift", "Tab"]]))
        self.assertEqual(shared(rows["Volume down / up"]), (["Fn"], [["F2"], ["F3"]]))
        for title, sec_rows in self.sections:
            descs = [d for _, d in sec_rows]
            self.assertEqual(len(descs), len(set(descs)), f"{title}: a pair not next to each other")

    def test_help_window_columns_are_balanced(self):
        cols = self.hw["columns"](self.sections)
        self.assertEqual(len(cols), 3)
        self.assertEqual([s for col in cols for s in col], self.sections, "sections out of order")
        heights = [sum(len(rows) + 2 for _, rows in col) for col in cols]
        tallest_section = max(len(rows) + 2 for _, rows in self.sections)
        self.assertLessEqual(max(heights) - min(heights), tallest_section, heights)

    def test_xmonad_grabs_only_the_keys_in_xmonad_hs(self):
        """Not xmonad's built-in defaults: Alt+H kept shrinking after its
        binding was removed, and Alt+? opened xmonad's own help."""
        self.assertEqual(self.final - set(self.named), set())

    def test_no_key_is_bound_twice(self):
        self.assertEqual(len(self.named), self.count, "a key appears twice in myKeys")

    def test_no_key_string_is_silently_dropped(self):
        """EZConfig skips key names it can't read; every one in xmonad.hs must
        reach xmonad (+ the help window, 3 monitors x2)."""
        self.assertEqual(self.count, len(bindings()) + 1 + 6)

    def test_removed_and_requested_keys(self):
        alt, sup, shift, ctrl = MODS["Alt"], MODS["Super"], MODS["Shift"], MODS["Ctrl"]
        removed = [(alt, "h"), (alt, "question"), (alt, "j"), (alt, "k"), (alt, "m"),
                   (alt | shift, "j"), (alt | shift, "k"), (alt, "x"), (alt, "F1"),
                   (alt | shift, "slash"), (ctrl | shift, "slash")]
        removed += [(m, str(n)) for m in (alt, alt | shift) for n in range(1, 10)]
        for key in removed:
            with self.subTest(key=key):
                self.assertNotIn(key, self.final)
        self.assertIn("Lock screen", self.named[(alt, "l")])
        self.assertIn("These shortcuts", self.named[(alt, "slash")])
        self.assertIn("Previous / next wallpaper", self.named[(sup, "bracketright")])
        self.assertIn("Previous / next wallpaper", self.named[(sup, "bracketleft")])
        self.assertIn("Next / previous window", self.named[(alt, "Tab")])   # windows, not workspaces
        self.assertIn("Next / previous window", self.named[(alt | shift, "Tab")])
        self.assertIn("Do not disturb", self.named[(alt | shift, "n")])

    def test_super_space_is_the_last_used_layout(self):
        """xm-kbd does it, not XKB's own toggle (which only cycles)."""
        self.assertIn("last used", self.named[(MODS["Super"], "space")])
        conf = text("config/system/xorg.conf.d/00-keyboard.conf")
        self.assertNotIn("grp:win_space_toggle", conf)
        self.assertIn('"gb,by,ru"', conf)

    def test_the_lock_screen_s_fn_keys_are_xmonad_s(self):
        """i3lock has the keyboard, so xm-lock-keys runs them there itself."""
        section = re.search(r'section "Sound and light"\n(.*?)\n\s*\]', xmonad_source(), re.S)[1]
        ours = dict(re.findall(r'\("<(XF86\w+)>",\s*run "[^"]*"\s*"([^"]*)"', section))
        self.assertGreater(len(ours), 5)
        block = re.search(r"^KEYS = \{\n(.*?)^\}", text("xmonad/bin/xm-lock-keys"), re.S | re.M)[1]
        self.assertEqual(dict(re.findall(r'"(XF86\w+)": "([^"]*)"', block)), ours)

    def test_no_two_keys_do_the_same(self):
        seen = {}
        for key, name, kind, what in bindings():
            seen.setdefault(what, []).append(key)
        for what, keys in seen.items():
            with self.subTest(action=what):
                self.assertEqual(len(keys), 1, f"{keys} all do {what}")

    def test_every_command_exists(self):
        """Not the programs between the two marks: those are yours to choose
        (PROGRAMS in config/settings), and install.sh names a missing one."""
        block = re.search(r"-- programs: install\.sh.*?\n(.*?)-- end of programs\n", xmonad_source(), re.S).group(1)
        chosen = set(re.findall(r'\("(M4-\w)"', block))
        self.assertEqual(len(chosen), 4)
        path = os.pathsep.join([str(BIN), os.environ.get("PATH", ""),
                                str(Path.home() / ".local/bin"), "/snap/bin"])
        for key, name, kind, cmd in bindings():
            if kind == "run" and key not in chosen:
                prog = cmd.split()[0]
                with self.subTest(key=key, program=prog):
                    self.assertTrue(shutil.which(prog, path=path), f"{key} runs {prog}: not installed")

    def test_readme_picture_shows_the_keys_xmonad_has(self):
        """The README shows the help window instead of a key table: a new or
        changed key needs a new picture (python3 tests/shoot_help.py)."""
        self.assertIn("](docs/help-window.png)", text("README.md"))
        self.assertEqual(shoot_help.shot_hash(), shoot_help.sheet_hash(cheat_sheet()),
                         "keys changed: run python3 tests/shoot_help.py")


def luminance(hex_colour):
    """WCAG relative luminance of "#rrggbb"."""
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class ChosenSettings(unittest.TestCase):
    """Settings asked for in earlier chats, so a later edit can't undo them."""

    def test_picom(self):
        conf = text("config/picom/picom.conf")
        setting = lambda k: re.search(rf"^{k}\s*=\s*(.*?);", conf, re.M).group(1)
        self.assertEqual(setting("unredir-if-possible"), "false")   # smooth fullscreen video
        self.assertEqual(setting("no-ewmh-fullscreen"), "true")     # Claude/Terminator keep shadows
        self.assertEqual(setting("vsync"), "true")
        # in a virtual machine the help window never showed with OpenGL (tried in QEMU)
        self.assertIn("$(systemd-detect-virt -qv && echo --backend xrender)", xmonad_source())
        no_shadow = re.findall(r'\{ match = "(.*?)"; shadow = false; \}', conf)
        self.assertTrue(any(m.startswith("argb && (window_type = 'popup_menu'") for m in no_shadow))   # menus' own shadow only
        self.assertIn("window_type = 'dock'", no_shadow)              # no shadow under the bar
        self.assertIn("fullscreen", no_shadow)
        # picom ignores these once there are rules: they belong in rules
        self.assertNotRegex(conf, r"(?m)^(shadow-exclude|blur-background-exclude|opacity-rule|inactive-opacity|wintypes)\b")

    def test_bar_and_tray_match(self):
        bar, tray = text("xmonad/xmobar/xmobarrc"), text("xmonad/bin/xm-tray")
        alpha = int(re.search(r"alpha\s*=\s*(\d+)", bar).group(1))
        tray_alpha = int(re.search(r"--alpha (\d+)", tray).group(1))
        self.assertEqual(alpha + tray_alpha, 255, "the tray counts alpha the other way round")
        self.assertEqual(alpha, 217)   # 85% black: hides the icons' own black squares
        self.assertIn('bgColor      = "#000000"', bar)
        self.assertIn("--tint 0x000000", tray)
        # same height and 6 px margins: one floating strip
        h, left, right, _, bottom = map(int, re.search(r"BottomHM (\d+) (\d+) (\d+) (\d+) (\d+)", bar).groups())
        self.assertEqual((h, left, right, bottom), (24, 6, 6, 6))
        self.assertIn("--height 24", tray)
        self.assertIn("--margin 6 --distance 6", tray)

    def test_bar_fields_that_wait_for_changes(self):
        """Volume, mic, do not disturb and the power profile come from root
        window properties their scripts set when they change, not from
        scripts the bar runs every second or few (a quarter of its cost)."""
        bar = text("xmonad/xmobar/xmobarrc")
        template = re.search(r"template\s*=(.*?)\n\s*}", bar, re.S).group(1)
        for prop, script in (("_XM_VOL", "xm-volume"), ("_XM_MIC", "xm-volume"),
                             ("_XM_DND", "xm-dnd"), ("_XM_POWER", "xm-power")):
            with self.subTest(prop=prop):
                self.assertIn(f'Run XPropertyLog "{prop}"', bar)
                self.assertEqual(template.count(f"%{prop}%"), 1)
                self.assertIn(f"publish {prop} ", text(f"xmonad/bin/{script}"))
                self.assertNotRegex(bar, rf'Run Com "{script}"', "asked for on a timer again")
        events = text("xmonad/bin/xm-events")
        for refresh in ("xm-volume refresh", "xm-dnd refresh", "xm-power refresh", "xm-power notify"):
            self.assertIn(refresh, events)

    def test_keyboard_layout_sits_next_to_the_clock(self):
        template = re.search(r"template\s*=(.*?)\n\s*}", text("xmonad/xmobar/xmobarrc"), re.S).group(1)
        self.assertEqual(template.count("%kbd%"), 1)
        between = template[template.index("%kbd%") + len("%kbd%"):template.index("%date%")]
        self.assertNotRegex(between, r"%\w+%", "a field between the layout and the clock")
        self.assertLess(template.rindex("|"), template.index("%kbd%"), "after the last separator")

    def test_frosted_placeholder_settings_agree(self):
        """xmonad.hs starts a new window at plain frost (opacity 0.896), the
        watcher takes it to 0.90 and fades it through 0.99 to none, frost.glsl draws that band as
        frost, and picom draws every window through frost.glsl."""
        conf, hs, watcher = text("config/picom/picom.conf"), text("xmonad/xmonad.hs"), text("xmonad/bin/xm-loading")
        shader = text("config/picom/frost.glsl")
        full, none = (float(v) for v in re.search(r"FULL = ([\d.]+), NONE = ([\d.]+);", shader).groups())
        self.assertEqual(tuple(map(float, re.search(r"FULL, NONE = ([\d.]+), ([\d.]+)", watcher).groups())), (full, none))
        cover = float(re.search(r"COVER = ([\d.]+);", shader).group(1))
        self.assertEqual(float(re.search(r"(?m)^COVER = ([\d.]+)", watcher).group(1)), cover)
        self.assertIn("Bar -> (1, 0)", hs)   # hidden: its pane shows instead
        self.assertIn(f"Cover -> (3, {int(cover * 0xffffffff)})", hs)
        self.assertIn(f"Program -> (4, {int(cover * 0xffffffff)})", hs)
        self.assertIn(f"Page -> (5, {int(cover * 0xffffffff)})", hs)
        self.assertGreater(cover, full - 0.005, "below the band frost.glsl draws")
        # the glass windows' fade in stays below the frost band, or they'd frost
        top = float(re.search(r"^GLASS_TOP = ([\d.]+)", watcher, re.M).group(1))
        self.assertLess(top, full - 0.005)
        self.assertRegex(conf, r'(?m)^window-shader-fg = "frost.glsl";')
        # a rule's opacity overrides _NET_WM_WINDOW_OPACITY: nothing would frost
        self.assertNotRegex(conf, r"(?m)^opacity-rule")
        # (an animation's opacity is fine: it lasts the animation, and the
        # fullscreen one keeps it in the frost band on purpose)
        rules = re.search(r"(?ms)^rules = \(.*?^\);", conf).group(0)
        self.assertNotRegex(rules, r'(?m)^ {0,4}(\{ match = .*; )?opacity\s*=', "a rule sets opacity")
        # blur only behind the closing puff (by its class, fixed at its creation)
        # and the two glass windows (NetPanel checks those)
        self.assertRegex(conf, r'(?m)^  \{ match = "class_g != \'xm-puff\' && .*"; blur-background = false; \},$')
        self.assertNotRegex(conf, r"(?m)^blur-background-fixed", "the puff's blur must fade with it")
        self.assertIn("\"class_g = 'xm-puff'\"", conf)   # no shadow
        puff_start = float(re.search(r"PUFF_START = ([\d.]+)", watcher).group(1))
        self.assertLess(puff_start, full - 0.005, "the puff would be drawn as solid frost")
        self.assertIn('XClassHint(b"xm-puff", b"xm-puff")', watcher)
        # the place of a closed window, and the bar's space, are held as long as the puff
        puff = re.search(r"(?m)^PUFF = ([\d.]+)", watcher).group(1)
        self.assertIn(f'puffSeconds = "{puff}"', hs)
        self.assertRegex(text("xmonad/bin/xm-bar"), rf"(?m)^PUFF={re.escape(puff)}\b")
        self.assertIn("handleEventHook    = closingSlot <> ", hs)
        # a jump's opacity (it only starts picom's zoom) looks like none
        jump = re.search(r"propModeReplace \[(4\d+)\]", hs).group(1)
        self.assertGreater(int(jump) / 0xffffffff, none + 0.005, "a jump would frost the window")
        # first, before docks' part shows the bar (a later mark stuck)
        self.assertIn("manageHook = markLoading <> manageHook c", hs)
        self.assertRegex(hs, r"(?m)^myConfig = markFirst \. zoomJumps \. ")
        for prop in ("_XM_LOADING", "_NET_WM_WINDOW_OPACITY", "_XM_LOADING_WATCHER"):
            self.assertIn(prop, watcher)
        # on every xmonad (re)start, so Alt+Q brings back a watcher that died
        self.assertRegex(hs, r'(?m)^  spawn "xm-loading"$')
        self.assertNotIn("xm-loading", text("xmonad/bin/xm-events"))

    def test_btop_opens_with_the_role_its_frost_goes_by(self):
        """In a Terminator of its own (-u): one already open would keep the
        role for windows opened from it later, and frost those for 4 s."""
        starts = re.findall(r"<action=`(terminator [^`]*btop)`>", text("xmonad/xmobar/xmobarrc"))
        self.assertEqual(starts, ["terminator -u -r btop -x btop"] * 2)
        self.assertIn('program <- role =? "btop"', text("xmonad/xmonad.hs"))

    def test_the_bar_and_tray_wait_for_the_welcome_screen_s_own_lock(self):
        hs = text("xmonad/xmonad.hs")
        for source in (hs, text("xmonad/bin/xm-tray"), text("xmonad/bin/xm-splash")):
            self.assertIn("xm-splash.lock", source)
        self.assertIn('statusBarProp (afterWelcome ++ "pkill -x xmobar; rc=$(xm-bar config); exec xmobar ', hs)

    def test_xmonad_and_the_goodbye_screen_agree_on_the_logout(self):
        self.assertIn('getAtom "_XM_LOGOUT"', text("xmonad/xmonad.hs"))
        self.assertIn('b"_XM_LOGOUT"', text("xmonad/bin/xm-splash"))

    def test_frost_shader_draws_other_windows_as_picom_does(self):
        """Every window goes through frost.glsl: outside the frost band it
        must hand over to picom's own drawing."""
        shader = text("config/picom/frost.glsl")
        self.assertIn("return default_post_processing(texture2D(tex, texcoord / size, 0));", shader)
        bands = re.findall(r"if \(opacity >= (\w+) - [\d.]+ && opacity <= (\w+) \+ [\d.]+\)", shader)
        self.assertEqual(bands, [("FULL", "NONE")], "only the frost band is drawn differently")

    def test_terminator_is_light_and_readable(self):
        """A light theme in the desktop's palette (asked for: "bright"), and
        every colour readable on its background: the bar's own pale
        #7ee787 / #f2cc60 wouldn't be."""
        conf = text("config/terminator/config")
        get = lambda k: re.search(rf'^\s*{k} = "(.*?)"', conf, re.M).group(1)
        bg, fg = get("background_color"), get("foreground_color")
        self.assertGreater(luminance(bg), 0.85, "not a light background")
        self.assertGreaterEqual(contrast(fg, bg), 7, "text")
        self.assertEqual(get("cursor_bg_color"), "#8f4e8b")       # the theme's mid purple
        self.assertEqual(get("title_transmit_bg_color"), "#5e5086")
        palette = get("palette").split(":")
        self.assertEqual(len(palette), 16)
        for i, colour in enumerate(palette):
            if i in (7, 15):   # "white": greys, only needs to show at all
                need = 3
            else:
                need = 4.5
            with self.subTest(colour=i, value=colour):
                self.assertGreaterEqual(contrast(colour, bg), need, "too pale on the background")

    def test_idle_goes_through_the_video_check_before_it_locks(self):
        """The one line that keeps a video from being dimmed or locked:
        xss-lock asks xm-dim idle (which skips during video) at 5 min, and
        locks 60 s later only if nothing reset the timer. Dropping -n there
        passed every test."""
        line = next(l for l in xmonad_source().splitlines() if "xss-lock" in l and "spawn" in l)
        self.assertIn("xset s 300 60", line)
        self.assertRegex(line, r"xss-lock -n 'xm-dim idle' .*-- xm-lock")
        self.assertIn("--transfer-sleep-lock", line)
        dim = text("xmonad/bin/xm-dim")
        self.assertIn("xset s reset", dim)
        self.assertRegex(dim, r"trap restore [^\n]*TERM")   # xss-lock ends it with TERM on activity

    def test_claude_popups_stay_30_seconds(self):
        conf = text("config/dunst/dunstrc")
        rule = re.search(r"^\[claude\]\n((?:[ \t]+.*\n?)+)", conf, re.M)
        self.assertTrue(rule, "no [claude] rule in dunstrc")
        self.assertIn("appname = Claude", rule.group(1))
        self.assertIn("timeout = 30", rule.group(1))

    def test_no_ibus_and_desktop_named_xmonad(self):
        self.assertIn("run_im none", text("config/x11/xinputrc"))
        self.assertIn("XDG_CURRENT_DESKTOP=xmonad", text("config/x11/xsessionrc"))

    def test_fullscreen_rules_in_xmonad_hs(self):
        src = xmonad_source()
        self.assertRegex(src, r'tileInsteadOfFullscreen = \["Terminator", "com.anthropic.Claude"\]')
        self.assertIn("hideBehindFullscreen", src)


if __name__ == "__main__":
    unittest.main()


def netwatch_feed_part():
    """xm-netwatch's part that turns the root half's lines into rows (no GTK)."""
    src = (BIN / "xm-netwatch").read_text()
    part = src[src.index("# --- feed -> rows"):src.index("# --- end of feed")]
    ns = {}
    exec(compile("import collections, ipaddress, json, os, re, time\n" + part, "xm-netwatch", "exec"), ns)
    return ns


def toggle_part(script):
    src = (BIN / script).read_text()
    return src[src.index("# --- toggle:"):src.index("# --- end of toggle")]


# What the root half streams, as the real tools print it (pid 1 is always
# there: its name comes from /proc, so the name ss gives is not used)
FEED = [
    "N\tAdding local address: 192.168.1.5",
    "S-",
    'S\ttcp ESTAB 0 0 192.168.1.5:52614 140.82.121.4:443 users:(("Socket Process",pid=1,fd=88))',
    'S\ttcp ESTAB 0 0 192.168.1.5:52616 140.82.121.4:443 users:(("Socket Process",pid=1,fd=89))',
    'S\tudp ESTAB 0 0 [2a02::5]:40000 [2a00:1450::5]:443 users:(("Socket Process",pid=1,fd=9))',
    'S\ttcp SYN-SENT 0 1 192.168.1.5:40100 203.0.113.9:8443 users:(("Socket Process",pid=1,fd=10))',
    'S\ttcp ESTAB 0 0 [::ffff:127.0.0.1]:631 [::ffff:127.0.0.1]:5000 users:(("cupsd",pid=1,fd=7))',
    "S\ttcp TIME-WAIT 0 0 192.168.1.5:1 1.1.1.1:443",
    'S\ttcp LISTEN 0 4096 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=999999999,fd=3))',
    'S\ttcp LISTEN 0 4096 127.0.0.53%lo:53 0.0.0.0:* users:(("systemd-resolve",pid=2,fd=3))',
    'S\ttcp LISTEN 0 4096 [::1]:631 [::]:* users:(("cupsd",pid=2,fd=3))',
    'S\tudp UNCONN 0 0 0.0.0.0:5353 0.0.0.0:* users:(("avahi-daemon",pid=999999998,fd=12))',
    "S.",
    "N\tRefreshing:",
    "N\t/usr/lib/librewolf/librewolf -contentproc/1/1000\t2.5\t1200.0",
    "N\tunknown TCP/0/0\t0.1\t0.2",
    "N\tRefreshing:",
    'D\t{"ready":true}',
    'D\t{"state":"success","question":[{"class":1,"type":1,"name":"github.com"}],'
    '"answer":[{"rr":{"key":{"class":1,"type":1,"name":"github.com"},"address":[140,82,121,4]},"raw":"x"}]}',
    'D\t{"state":"success","question":[{"class":1,"type":28,"name":"github.com"}],"answer":[]}',
    'D\t{"state":"success","question":[{"class":1,"type":28,"name":"fonts.gstatic.com"}],'
    '"answer":[{"rr":{"key":{"class":1,"type":5,"name":"fonts.gstatic.com"},"name":"gstatic.l.google.com"}},'
    '{"rr":{"key":{"class":1,"type":28,"name":"gstatic.l.google.com"},'
    '"address":[42,0,20,80,0,0,0,0,0,0,0,0,0,0,0,5]}}]}',
    "D\t\u2192 Q: example.org IN AAAA",
    "D\t\u2190 A: example.org IN A 93.184.215.14",
]


class NetPanel(unittest.TestCase):
    """xm-netwatch (Alt+Ctrl+/) and its root half. The real tools need root
    and real traffic: tests/live_screen.py looks at them on your laptop."""

    @classmethod
    def setUpClass(cls):
        cls.ns = netwatch_feed_part()
        cls.net = cls.ns["Net"](clock=lambda: 1000.0)
        for line in FEED:
            cls.net.feed(line)
        cls.init = cls.ns["program"](1)

    def test_connections_are_named_by_the_lookup_and_grouped(self):
        conns = self.net.connections()
        self.assertIn((self.init, "github.com", "443", 2, ""), conns)          # two sockets, one row
        self.assertIn((self.init, "fonts.gstatic.com", "quic", 1, ""), conns)  # the name asked, not the CNAME
        self.assertIn((self.init, "203.0.113.9", "8443", 1, "SYN-SENT"), conns)  # no lookup: the address
        hosts = [h for _, h, *_ in conns]
        self.assertEqual(hosts[-1], "203.0.113.9", "a bare address before a looked-up name")
        self.assertFalse([h for h in hosts if h.startswith("127.") or h == "1.1.1.1"],
                         "loopback or a closed (TIME-WAIT) socket listed")

    def test_programs_busiest_first(self):
        progs = self.net.programs()
        self.assertEqual(progs[0][:3], (self.init, 2.5, 1200.0))
        self.assertIn("unknown", [p[0] for p in progs])
        self.assertEqual(self.ns["rate"](1200.0), "1.2M")
        self.assertEqual(self.ns["rate"](0.5), "512B")
        self.assertEqual(self.ns["rate"](0), "0")

    def test_open_to_the_outside_leaves_out_loopback(self):
        self.assertEqual(self.net.listening(), [("tcp", "22", "sshd"), ("udp", "5353", "avahi-daemon")])

    def test_lookups_newest_first_a_and_aaaa_count_once(self):
        self.assertEqual([n for _, n, _ in self.net.lookups()],
                         ["example.org", "fonts.gstatic.com", "github.com"])
        self.assertEqual(dict((n, c) for _, n, c in self.net.lookups())["github.com"], 1)
        self.assertEqual(self.net.names["93.184.215.14"], "example.org")   # the text form too

    def test_a_block_with_no_traffic_clears_the_speeds(self):
        net = self.ns["Net"]()
        for line in ["N\tRefreshing:", "N\tfoo/1/0\t1\t1", "N\tRefreshing:", "N\tRefreshing:"]:
            net.feed(line)
        self.assertEqual(net.rates, {})

    def test_no_change_keeps_the_last_snapshot(self):
        # the root half sends "S=" instead of a snapshot when no socket changed
        net = self.ns["Net"]()
        for line in FEED:
            net.feed(line)
        before = net.connections()
        for _ in range(3):
            net.feed("S=")
        self.assertEqual(net.connections(), before)
        self.assertTrue(before)
        feed = text("config/system/sbin/xm-netwatch-feed")
        self.assertIn("echo 'S='", feed)
        self.assertIn("round % 15 == 0", feed, "no full snapshot every 30 s")

    def test_toggle_code_is_the_same_in_every_window(self):
        for other in ("xm-netwatch", "xm-nightlight-panel", "xm-theme-panel"):
            self.assertEqual(toggle_part("xm-keys-hold"), toggle_part(other), other)

    def test_every_window_of_ours_is_glass(self):
        conf = text("config/picom/picom.conf")
        exclude = re.search(r'\{ match = "(.*?)"; blur-background = false; \}', conf).group(1)
        scripts = [p.name for p in sorted((REPO / "xmonad/bin").glob("xm-*"))
                   if "\ndef glass(win):" in p.read_text(errors="replace")]   # a new one too
        self.assertEqual(scripts, ["xm-keys-hold", "xm-netwatch", "xm-nightlight-panel", "xm-overview", "xm-theme-panel"])
        for script in scripts:
            with self.subTest(script=script):
                src = text(f"xmonad/bin/{script}")
                name = re.search(r'^NAME = "([^"]+)"', src, re.M).group(1)
                self.assertIn("GLib.set_prgname(NAME)", src)
                self.assertIn(f"class_i != '{name}'", exclude, "picom doesn't blur behind it")
                self.assertRegex(src, r"window\s+\{ background: rgba\(0, 0, 0, 0\.65\)")
                self.assertIn("    glass(win)\n", src)
                self.assertIn(f'resource =? "{name}"', text("xmonad/xmonad.hs"))   # floats, hidden till drawn
                self.assertIn(f'b"{name}"', text("xmonad/bin/xm-loading"))        # fades in, no puff

    def test_root_half_is_installed_and_allowed_alone(self):
        """sudoers allows exactly the path the panel runs; install.sh puts the
        helper there owned by root and checks sudoers with visudo first."""
        panel, install = text("xmonad/bin/xm-netwatch"), text("install.sh")
        feed = re.search(r'^FEED = "([^"]+)"', panel, re.M).group(1)
        rules = [l for l in text("config/system/sudoers.d/xm-netwatch").splitlines()
                 if l.strip() and not l.startswith("#")]
        self.assertEqual(rules, [f"%sudo ALL=(root) NOPASSWD: {feed}"])
        self.assertIn(f'"$root{feed}" 755', install)
        self.assertIn('"$root/etc/sudoers.d/xm-netwatch" 440', install)
        self.assertLess(install.index("sudo visudo -c -f"), install.index('sudo install -D -o root -g root -m "$perm"'))
        self.assertIn("nethogs", install_packages())
        self.assertIn('"sudo", "-n", FEED', panel)

    def test_root_half_refuses_arguments(self):
        r = subprocess.run([str(REPO / "config/system/sbin/xm-netwatch-feed"), "--anything"],
                           capture_output=True, text=True, timeout=5)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")

    def test_a_click_on_the_net_speeds_opens_it(self):
        self.assertIn("<action=`xm-netwatch`>%net%</action>", text("xmonad/xmobar/xmobarrc"))
