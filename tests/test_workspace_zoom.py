"""Workspace switch zoom (picom.conf, animations): coming back to a
workspace, its windows grow from 96% to full size; a new window opens at
full size at once (it has the frost instead). Fullscreen video grows out of
its tile and shrinks back into it; other tile changes stay instant. Through
a real picom on the hidden X server, with only picom.conf's animations
(frost.glsl needs glx)."""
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
MAGENTA = (255, 0, 255)


class Settings(unittest.TestCase):
    def test_only_on_show_and_no_fade(self):
        self.assertIsNotNone(ANIMATIONS, "no animations block")
        block = ANIMATIONS.group(0)
        # not open (frost) nor hide (puff); geometry only for fullscreen (below)
        self.assertEqual(re.findall(r"triggers = (.*);", block), ['[ "show" ]', '[ "geometry" ]'])
        self.assertNotRegex(block, r"(?m)^\s*opacity\s*=", "0.90-0.99 is frost: a fade would flash it")


class ThroughPicom(XmonadCase):
    def setUp(self):
        super().setUp()
        conf = tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False)
        self.addCleanup(Path(conf.name).unlink)
        conf.write('backend = "xrender";\nshadow = false;\n' + ANIMATIONS.group(0) + "\n")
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
            return next((x for x in range(im.width) if im.getpixel((x, 0)) == colour), None)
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


class GrowIntoFullscreen(ThroughPicom):
    """The video window grows from its tile to the whole screen and shrinks
    back, instead of jumping; a tile that changes size (a new window next to
    it) still jumps at once."""
    def widths(self, seen, colour):
        """How far each grab's colour reaches across the screen's middle line."""
        out = []
        for im in seen:
            row = im.convert("RGB").load()
            out.append(sum(row[x, 0] == colour for x in range(im.width)))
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

    def test_a_tile_resizing_does_not_grow(self):
        w = self.window(cls="big", colour="ff00ff")
        alone = w.info()["width"]
        seen = self.widths(self.frames(lambda: self.window(cls="new", colour="00ff00"), self.middle(), 0.5), MAGENTA)
        half = w.info()["width"]
        self.assertLess(half, alone - 400)
        between = [x for x in seen if half + 20 < x < alone - 20]
        self.assertEqual(between, [], "a tile animated its resize")


if __name__ == "__main__":
    unittest.main()
