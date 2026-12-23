"""Workspace switch zoom (picom.conf, animations): coming back to a
workspace, its windows grow from 96% to full size; a new window opens at
full size at once (it has the frost instead). Changing or resetting the
layout zooms the same way (xmonad marks the windows _XM_LAYOUT for picom's
rule). Fullscreen video grows out of its tile and shrinks back into it;
other tile changes stay instant. Through a real picom on the hidden X
server, with only picom.conf's animations and rules (frost.glsl needs glx)."""
import re
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PIL import ImageGrab

from test_xmonad import XmonadCase
from xmtest import wait_for

CONF = (Path(__file__).resolve().parent.parent / "config/picom/picom.conf").read_text()
ANIMATIONS = re.search(r"(?ms)^animations = \(\{.*?^\}\);", CONF)
RULES = re.search(r"(?ms)^rules = \(.*?^\);", CONF)
MAGENTA = (255, 0, 255)


def near(pixel, colour):
    """The colour, also when drawn at the layout zoom's frost opacity (0.90
    and up): xrender here has no frost.glsl, so it is a little see-through."""
    return all(abs(p - c) <= 30 for p, c in zip(pixel[:3], colour))


class Settings(unittest.TestCase):
    def test_only_on_show_and_no_fade(self):
        self.assertIsNotNone(ANIMATIONS, "no animations block")
        block = ANIMATIONS.group(0)
        # not open (frost) nor hide (puff); geometry only for fullscreen (below)
        self.assertEqual(re.findall(r"triggers = (.*);", block), ['[ "show" ]', '[ "geometry" ]'])
        show, geometry = block.split("}, {", 1)
        self.assertNotRegex(show, r"(?m)^\s*opacity\s*=", "0.90-0.99 is frost: a fade would flash it")
        # fullscreen's frost: in the band and out, never below
        # it (see-through) nor at 1 part-way (a flash of the sharp picture)
        self.assertIn('opacity = "var-frost-in + var-frost-out";', geometry)
        self.assertIn('start = "1 - 0.01 * var-old";', geometry)   # 0.99: none
        self.assertIn('end = "1 - 0.10 * var-old";', geometry)     # 0.90: full
        self.assertIn('end = "0.09 * var-old";', geometry)         # back to 0.99

    def test_layout_change_zooms_as_a_workspace_switch_does(self):
        self.assertIsNotNone(RULES, "no rules block")
        rule = re.search(r'(?ms)^  \{ match = "_XM_LAYOUT@ = 1";.*?^  \}', RULES.group(0))
        self.assertIsNotNone(rule, "no _XM_LAYOUT rule")
        self.assertEqual(re.findall(r"triggers = (.*);", rule.group(0)), ['[ "geometry" ]'])
        zoom = lambda block: re.search(r"(?ms)^\s*scale-x = \{.*?^\s*shadow-offset-y = .*?;", block).group(0).split()
        self.assertEqual(zoom(rule.group(0)), zoom(ANIMATIONS.group(0)), "not the same zoom")
        # frosted while it redraws: from frost.glsl's full frost to none,
        # then a normal window; not its old picture (stretched out of shape)
        shader = (Path(__file__).resolve().parent.parent / "config/picom/frost.glsl").read_text()
        full, none = re.search(r"FULL = ([\d.]+), NONE = ([\d.]+);", shader).groups()
        frost = re.findall(r"(?m)^\s*opacity = \{.*start = ([\d.]+); end = ([\d.]+); \};", rule.group(0))
        self.assertEqual(frost, [(full, none)])
        self.assertNotIn("saved-image-blend", rule.group(0))


class ThroughPicom(XmonadCase):
    def setUp(self):
        super().setUp()
        conf = tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False)
        self.addCleanup(Path(conf.name).unlink)
        conf.write('backend = "xrender";\nshadow = false;\n' + ANIMATIONS.group(0) + "\n" + RULES.group(0) + "\n")
        conf.close()
        picom = subprocess.Popen(["/usr/bin/picom", "--config", conf.name], env=self.sb.env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(picom.wait, 5)
        self.addCleanup(picom.terminate)
        time.sleep(0.5)
        self.assertIsNone(picom.poll(), "picom did not start")

    def frames(self, act, box, secs=0.4):
        """Grabs of box while act() happens and for secs after."""
        seen, stop = [], threading.Event()

        def grab():
            while not stop.is_set():
                seen.append(ImageGrab.grab(bbox=box, xdisplay=self.x.display))
        t = threading.Thread(target=grab)
        t.start()
        act()
        time.sleep(secs)
        stop.set()
        t.join()
        return seen


class ZoomThroughPicom(ThroughPicom):
    def grown(self, seen, colour):
        """Grabs where the window is drawn but not yet out to its edge: its
        first pixel in the strip is past the strip's start. picom draws only
        ~30 frames a second here, so the 0.15 s zoom shows in 2-4 of them
        (the edge e.g. 32, 12, 3 px in); counting only 5-30 px in missed
        them about half the time."""
        def edge(im):
            return next((x for x in range(im.width) if near(im.getpixel((x, 0)), colour)), None)
        return sum(edge(im) not in (None, 0) for im in seen)

    def test_coming_back_zooms_and_a_new_window_does_not(self):
        w = self.window(cls="big", colour="ff00ff")
        i = w.info()
        y = i["y"] + i["height"] // 2
        edge = (i["x"] + i["border"], y, i["x"] + i["border"] + 40, y + 1)   # inside the border
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1)
        time.sleep(0.3)
        seen = self.frames(lambda: self.x.key("ctrl+alt+Left"), edge)
        # one grab every 40 ms or sooner: 3+ inside the 0.15 s zoom, so the
        # new window below can't zoom unseen (20+ failed beside the other
        # timing checks, GrowIntoFullscreen grabbing whole lines meanwhile)
        self.assertGreaterEqual(len(seen), 10, "screen grabs too slow to see the zoom")
        self.assertGreater(self.grown(seen, MAGENTA), 0, "no grab caught it smaller than full size")
        self.assertEqual(seen[-1].getpixel((5, 0)), MAGENTA, "never reached full size")

        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1)
        time.sleep(0.3)
        seen = self.frames(lambda: self.window(cls="new", colour="00ff00"), edge, 0.5)
        self.assertEqual(self.grown(seen, (0, 255, 0)), 0, "a new window zoomed")
        self.assertEqual(seen[-1].getpixel((5, 0)), (0, 255, 0))


    def test_changing_and_resetting_the_layout_zoom(self):
        """Alt+Space (tall to wide), then Alt+Shift+Space (back to tall): the
        main window grows where it lands, and the mark goes after."""
        self.window(cls="other", colour="00ff00")
        main = self.window(cls="big", colour="ff00ff")   # a new window is the main one
        i = main.info()
        self.assertEqual((i["x"], i["height"]), (12, 1050))   # left half, full height
        left = i["x"] + i["border"]
        # a strip inside the main window's left edge where it lands: the
        # top quarter in wide, the bottom quarter in tall (green before)
        for key, y in (("alt+space", 1080 // 4), ("alt+shift+space", 1080 * 3 // 4)):
            with self.subTest(key=key):
                seen = self.frames(lambda: self.x.key(key), (left, y, left + 40, y + 1))
                self.assertGreaterEqual(len(seen), 10, "screen grabs too slow to see the zoom")
                self.assertGreater(self.grown(seen, MAGENTA), 0, "no grab caught it smaller than full size")
                self.assertEqual(seen[-1].getpixel((5, 0)), MAGENTA, "never reached full size")
                wait_for(lambda: self.x.prop(main.id, "_XM_LAYOUT") is None, 2,
                         what="the mark to go")
        self.assertEqual((main.info()["x"], main.info()["y"]), (i["x"], i["y"]))


class GrowIntoFullscreen(ThroughPicom):
    """The video window grows from its tile to the whole screen and shrinks
    back, instead of jumping, frosted meanwhile; a tile that changes size (a
    new window next to it) still jumps at once, sharp."""
    def widths(self, seen, colour):
        """How far each grab's colour reaches across the screen's middle line."""
        out = []
        for im in seen:
            row = im.convert("RGB").load()
            out.append(sum(near(row[x, 0], colour) for x in range(im.width)))
        return out

    def middle(self):
        return (0, 540, 1920, 541)

    def test_going_in_and_out_grows_and_shrinks(self):
        self.window(cls="librewolf", colour="ffffff")
        video = self.window(cls="librewolf", colour="ff00ff")
        tile = video.info()["width"]
        self.assertLess(tile, 1900)
        # 0.6 s: the grabs of the whole line are slower than the zoom test's
        seen = self.widths(self.frames(lambda: video.fullscreen(True), self.middle(), 0.6), MAGENTA)
        self.assertEqual(seen[-1], 1920, "never filled the screen")
        between = [w for w in seen if tile + 20 < w < 1900]
        self.assertTrue(between, f"jumped: {sorted(set(seen))}")

        seen = self.widths(self.frames(lambda: video.fullscreen(False), self.middle(), 0.6), MAGENTA)
        self.assertLessEqual(seen[-1], tile + 6, "never went back to its tile")
        between = [w for w in seen if tile + 20 < w < 1900]
        self.assertTrue(between, f"jumped back: {sorted(set(seen))}")

    # Five points across the window's middle, in the tile and in the
    # fullscreen window alike.
    POINTS = (200, 350, 500, 650, 800)

    def opacities(self, seen):
        """The window's opacity in each grab, magenta over the black root
        (xrender here draws the frost band as see-through): the middle value
        of the five points. One point alone failed now and then on a 3 px
        purple line at 0.7 (the border's red, 0xC6, under 0.9 frost): busy,
        picom took both of xmonad's steps out of fullscreen (border back,
        then the tile) as one, and stretched the picture already tiled, its
        right border inside the window, for one frame. A thin line, not the
        window see-through; a see-through frame still has all five low."""
        x0 = self.POINTS[0]
        return [sorted(round(row[x - x0, 0][0] / 255, 2) for x in self.POINTS)[len(self.POINTS) // 2]
                for row in (im.convert("RGB").load() for im in seen)]

    def test_frosted_while_it_changes_then_sharp(self):
        self.window(cls="librewolf", colour="ffffff")
        video = self.window(cls="librewolf", colour="ff00ff")
        inside = (self.POINTS[0], 540, self.POINTS[-1] + 1, 541)
        for on in (True, False):
            seen = self.opacities(self.frames(lambda: video.fullscreen(on), inside, 0.9))
            frosted = [o for o in seen if o < 1]
            self.assertTrue(frosted, f"never frosted: {seen}")
            self.assertGreaterEqual(min(frosted), 0.89, f"see-through, below the frost band: {seen}")
            self.assertLessEqual(min(frosted), 0.91, "never full frost")
            self.assertEqual(seen[-1], 1, "still frosted")
            first, last = seen.index(min(frosted)), len(seen) - 1 - seen[::-1].index(min(frosted))
            self.assertNotIn(1, seen[first:last], "sharp for a moment in the middle")

    def test_a_tile_resizing_does_not_grow(self):
        w = self.window(cls="big", colour="ff00ff")
        alone = w.info()["width"]
        seen = self.widths(self.frames(lambda: self.window(cls="new", colour="00ff00"), self.middle(), 0.5), MAGENTA)
        half = w.info()["width"]
        self.assertLess(half, alone - 400)
        between = [x for x in seen if half + 20 < x < alone - 20]
        self.assertEqual(between, [], "a tile animated its resize")
        # sharp all along: see-through would mix the pure test colours
        seen = self.frames(lambda: self.window(cls="new2", colour="0000ff"), (100, 540, 101, 541), 0.5)
        mixed = {im.convert("RGB").getpixel((0, 0)) for im in seen} - {(0, 0, 0)}
        self.assertTrue(all(set(p) <= {0, 255} for p in mixed), f"a tile frosted: {mixed}")


if __name__ == "__main__":
    unittest.main()
