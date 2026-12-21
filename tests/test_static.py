"""Checks that need no screen: the scripts, the key bindings as xmonad.hs
really builds them, the README, and settings you chose on purpose."""
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from xmtest import BIN, MODS, REPO, bindings, key_dump, xmonad_source

SHELL_SCRIPTS = sorted(
    p for p in [*BIN.glob("xm-*"), REPO / "xmonad/build", REPO / "autorandr/postswitch",
                REPO / "install.sh", REPO / "x11/xsessionrc", REPO / "tests/run",
                REPO / "githooks/pre-push"]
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
        out += subprocess.run(check + ["--shell=sh", str(REPO / "x11/xsessionrc")],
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
        self.assertIn('config core.hooksPath githooks', text("install.sh"))
        self.assertTrue(os.access(REPO / "githooks/pre-push", os.X_OK))


def install_packages():
    block = re.search(r"^packages=\((.*?)^\)", text("install.sh"), re.S | re.M).group(1)
    return {w for line in block.splitlines() for w in line.split("#")[0].split()}


class KeyBindings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.final, cls.named, cls.count = key_dump()

    def test_xmonad_grabs_only_the_keys_in_xmonad_hs(self):
        """Not xmonad's built-in defaults: Alt+H kept shrinking after its
        binding was removed, and Alt+? opened xmonad's own help."""
        extra = self.final - set(self.named) - {(MODS["Alt"] | MODS["Shift"], "slash")}   # cheat sheet
        self.assertEqual(extra, set())

    def test_no_key_is_bound_twice(self):
        self.assertEqual(len(self.named), self.count, "a key appears twice in myKeys")

    def test_no_key_string_is_silently_dropped(self):
        """EZConfig skips key names it can't read; every one in xmonad.hs must
        reach xmonad (+ cheat sheets, 9 workspaces x2, 3 monitors x2)."""
        self.assertEqual(self.count, len(bindings()) + 2 + 18 + 6)

    def test_removed_and_requested_keys(self):
        alt, sup = MODS["Alt"], MODS["Super"]
        self.assertNotIn((alt, "h"), self.final)          # resize duplicates removed
        self.assertNotIn((alt, "question"), self.final)
        self.assertIn("Lock screen now", self.named[(alt, "l")])
        self.assertIn("Next wallpaper", self.named[(sup, "bracketright")])
        self.assertIn("Previous wallpaper", self.named[(sup, "bracketleft")])
        self.assertIn("Focus next window", self.named[(alt, "Tab")])          # windows, not workspaces
        self.assertIn("Focus previous window", self.named[(alt | MODS["Shift"], "Tab")])
        self.assertIn("Do not disturb", self.named[(alt | MODS["Shift"], "n")])

    def test_super_space_is_for_the_keyboard_layout(self):
        self.assertNotIn((MODS["Super"], "space"), self.final)
        self.assertIn("grp:win_space_toggle", text("x11/xorg.conf.d/00-keyboard.conf"))

    def test_no_two_keys_do_the_same(self):
        """Alt+Tab / Alt+Shift+Tab repeat Alt+J / Alt+K on purpose."""
        allowed = {"(windows W.focusDown)": 2, "(windows W.focusUp)": 2}
        seen = {}
        for key, name, kind, what in bindings():
            seen.setdefault(what, []).append(key)
        for what, keys in seen.items():
            with self.subTest(action=what):
                self.assertLessEqual(len(keys), allowed.get(what, 1), f"{keys} all do {what}")

    def test_every_command_exists(self):
        path = os.pathsep.join([str(BIN), os.environ.get("PATH", ""),
                                str(Path.home() / ".local/bin"), "/snap/bin"])
        for key, name, kind, cmd in bindings():
            if kind == "run":
                prog = cmd.split()[0]
                with self.subTest(key=key, program=prog):
                    self.assertTrue(shutil.which(prog, path=path), f"{key} runs {prog}: not installed")

    def test_readme_keys_are_all_bound(self):
        """Every key the README's Keys table lists does something (it listed
        Alt+h / Alt+l after they changed)."""
        missing = [k for k in readme_keys() if readme_key_to_x(k) not in self.final]
        self.assertEqual(missing, [])

    def test_every_bound_key_is_in_the_readme(self):
        """The other way round: a new key gets a row in the README's table
        (a dozen were missing). Hardware keys (XF86...) are described there
        by what they're labelled with (Fn+F1, Media keys, Power key)."""
        listed = {readme_key_to_x(k) for k in readme_keys()}
        missing = sorted(k for k in self.final if k not in listed and not k[1].startswith("XF86"))
        self.assertEqual(missing, [])


SKIP_README = ("Fn+", "Power key", "Media keys", "Super+Space")   # hardware keys; Super+Space is XKB's
README_NAMES = {"[": "bracketleft", "]": "bracketright", ";": "semicolon", "'": "apostrophe",
                "`": "grave", ",": "comma", ".": "period", "/": "slash", "Space": "space"}


def readme_keys():
    """Keys from the README's Keys table, "Super+t / c / w" spelt out."""
    table = re.search(r"^## Keys\n(.*?)(?=^## )", text("README.md"), re.S | re.M).group(1)
    keys = []
    rows = [r for r in table.splitlines() if r.startswith("|")]
    for row in rows[2:]:   # after the heading and the |---| line
        cell = re.sub(r"\(.*?\)", "", row.split("|")[1]).replace("\\`", "`").strip()
        if cell.startswith(SKIP_README):
            continue
        prefix = ""
        for part in cell.split(" / "):
            part = part.strip()
            if "+" in part.rstrip("+"):
                prefix = part[:part.rindex("+", 0, len(part) - 1) + 1]
                key = part
            else:
                key = prefix + part
            m = re.match(r"(.*\+)(\d)…(\d)$", key)
            keys += [m.group(1) + str(n) for n in range(int(m.group(2)), int(m.group(3)) + 1)] if m else [key]
    return keys


def readme_key_to_x(key):
    *mods, k = re.split(r"\+(?!$)", key)
    mask = sum(MODS[m] for m in mods)
    name = README_NAMES.get(k, k if len(k) > 1 else k.lower())
    return mask, name


class ChosenSettings(unittest.TestCase):
    """Settings asked for in earlier chats, so a later edit can't undo them."""

    def test_picom(self):
        conf = text("picom/picom.conf")
        setting = lambda k: re.search(rf"^{k}\s*=\s*(.*?);", conf, re.M).group(1)
        self.assertEqual(setting("unredir-if-possible"), "false")   # smooth fullscreen video
        self.assertEqual(setting("no-ewmh-fullscreen"), "true")     # Claude/Terminator keep shadows
        self.assertEqual(setting("vsync"), "true")
        excluded = re.search(r"shadow-exclude\s*=\s*\[(.*?)\]", conf, re.S).group(1)
        self.assertIn("window_type = 'dock'", excluded)              # no shadow under the bar
        self.assertIn('"fullscreen"', excluded)

    def test_bar_and_tray_match(self):
        bar, tray = text("xmobar/xmobarrc"), text("bin/xm-tray")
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

    def test_claude_popups_stay_30_seconds(self):
        conf = text("dunst/dunstrc")
        rule = re.search(r"^\[claude\]\n((?:[ \t]+.*\n?)+)", conf, re.M)
        self.assertTrue(rule, "no [claude] rule in dunstrc")
        self.assertIn("appname = Claude", rule.group(1))
        self.assertIn("timeout = 30", rule.group(1))

    def test_no_ibus_and_desktop_named_xmonad(self):
        self.assertIn("run_im none", text("x11/xinputrc"))
        self.assertIn("XDG_CURRENT_DESKTOP=xmonad", text("x11/xsessionrc"))

    def test_fullscreen_rules_in_xmonad_hs(self):
        src = xmonad_source()
        self.assertRegex(src, r'tileInsteadOfFullscreen = \["Terminator", "com.anthropic.Claude"\]')
        self.assertIn("hideBehindFullscreen", src)


if __name__ == "__main__":
    unittest.main()
