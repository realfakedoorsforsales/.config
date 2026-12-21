"""Checks that need no screen: the scripts, the key bindings as xmonad.hs
really builds them, the README, and settings you chose on purpose."""
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

import shoot_help
from xmtest import BIN, MODS, REPO, bindings, cheat_sheet, key_dump, xmonad_source

SHELL_SCRIPTS = sorted(
    p for p in [*BIN.glob("xm-*"), REPO / "xmonad/build", REPO / "config/autorandr/postswitch",
                REPO / "install.sh", REPO / "config/x11/xsessionrc", REPO / "tests/run",
                REPO / "hooks/pre-push"]
    if re.match(r"#!.*\b(ba)?sh\b", p.read_text().split("\n", 1)[0]) or p.name == "xsessionrc")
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

    def test_every_script_is_executable_in_the_repo(self):
        for p in sorted(BIN.glob("xm-*")):
            with self.subTest(script=p.name):
                self.assertTrue(os.access(p, os.X_OK))

    def test_python_imports_are_installed_by_install_sh(self):
        """xm-wallpaper-fade and xm-lock-image need Pillow."""
        uses_pil = [p.name for p in PY_SCRIPTS if re.search(r"^from PIL|^import PIL", p.read_text(), re.M)]
        self.assertTrue(uses_pil)
        self.assertIn("python3-pil", install_packages(), f"{uses_pil} import PIL")

    def test_install_sh_installs_what_the_tests_need(self):
        for pkg in ("xvfb", "shellcheck"):
            self.assertIn(pkg, install_packages())

    def test_install_sh_turns_on_the_pre_push_tests(self):
        self.assertIn('config core.hooksPath hooks', text("install.sh"))
        self.assertTrue(os.access(REPO / "hooks/pre-push", os.X_OK))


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

    def test_no_two_keys_do_the_same(self):
        seen = {}
        for key, name, kind, what in bindings():
            seen.setdefault(what, []).append(key)
        for what, keys in seen.items():
            with self.subTest(action=what):
                self.assertEqual(len(keys), 1, f"{keys} all do {what}")

    def test_every_command_exists(self):
        path = os.pathsep.join([str(BIN), os.environ.get("PATH", ""),
                                str(Path.home() / ".local/bin"), "/snap/bin"])
        for key, name, kind, cmd in bindings():
            if kind == "run":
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
        excluded = re.search(r"shadow-exclude\s*=\s*\[(.*?)\]", conf, re.S).group(1)
        self.assertIn("argb && (window_type = 'popup_menu'", excluded)   # menus' own shadow only
        self.assertIn("window_type = 'dock'", excluded)              # no shadow under the bar
        self.assertIn('"fullscreen"', excluded)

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

    def test_keyboard_layout_sits_next_to_the_clock(self):
        template = re.search(r"template\s*=(.*?)\n\s*}", text("xmonad/xmobar/xmobarrc"), re.S).group(1)
        self.assertEqual(template.count("%kbd%"), 1)
        between = template[template.index("%kbd%") + len("%kbd%"):template.index("%date%")]
        self.assertNotRegex(between, r"%\w+%", "a field between the layout and the clock")
        self.assertLess(template.rindex("|"), template.index("%kbd%"), "after the last separator")

    def test_frosted_placeholder_settings_agree(self):
        """xmonad.hs starts a new window at full frost (opacity 0.90), the
        watcher fades it through 0.99 to none, frost.glsl draws that band as
        frost, and picom draws every window through frost.glsl."""
        conf, hs, watcher = text("config/picom/picom.conf"), text("xmonad/xmonad.hs"), text("xmonad/bin/xm-loading")
        shader = text("config/picom/frost.glsl")
        full, none = (float(v) for v in re.search(r"FULL = ([\d.]+), NONE = ([\d.]+);", shader).groups())
        self.assertEqual(tuple(map(float, re.search(r"FULL, NONE = ([\d.]+), ([\d.]+)", watcher).groups())), (full, none))
        self.assertIn(f"[{int(full * 0xffffffff)}]", hs)
        self.assertRegex(conf, r'(?m)^window-shader-fg = "frost.glsl";')
        self.assertNotRegex(conf, r"(?m)^opacity-rule", "picom reads rules once: it would stick")
        # blur only behind the closing puff, matched by its class (fixed at its creation)
        self.assertRegex(conf, r'(?m)^blur-background-exclude = \[ "class_g != \'xm-puff\'" \];')
        self.assertNotRegex(conf, r"(?m)^blur-background-fixed", "the puff's blur must fade with it")
        self.assertIn("\"class_g = 'xm-puff'\"", conf)   # no shadow
        puff_start = float(re.search(r"PUFF_START = ([\d.]+)", watcher).group(1))
        self.assertLess(puff_start, full - 0.005, "the puff would be drawn as solid frost")
        self.assertIn('XClassHint(b"xm-puff", b"xm-puff")', watcher)
        self.assertIn("markLoading <> myManageHook", hs)
        for prop in ("_XM_LOADING", "_NET_WM_WINDOW_OPACITY", "_XM_LOADING_WATCHER"):
            self.assertIn(prop, watcher)
        # on every xmonad (re)start, so Alt+Q brings back a watcher that died
        self.assertRegex(hs, r'(?m)^  spawn "xm-loading"$')
        self.assertNotIn("xm-loading", text("xmonad/bin/xm-events"))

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
