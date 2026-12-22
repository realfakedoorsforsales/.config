"""Workspace switch zoom (picom.conf, animations): coming back to a
workspace, its windows grow from 96% to full size; a new window opens at
full size at once (it has the frost instead). Through a real picom on the
hidden X server, with only picom.conf's animations (frost.glsl needs glx)."""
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
        self.assertIn('triggers = [ "show" ];', block)   # not open (frost) nor hide (puff)
        self.assertNotRegex(block, r"(?m)^\s*opacity\s*=", "0.90-0.99 is frost: a fade would flash it")
        self.assertEqual(block.count("triggers"), 1)


class ZoomThroughPicom(XmonadCase):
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

    def grown(self, seen, colour):
        """Grabs where the window is drawn but not yet out to its edge."""
        return sum(im.getpixel((30, 0)) == colour and im.getpixel((5, 0)) != colour for im in seen)

    def test_coming_back_zooms_and_a_new_window_does_not(self):
        w = self.window(cls="big", colour="ff00ff")
        i = w.info()
        y = i["y"] + i["height"] // 2
        edge = (i["x"] + i["border"], y, i["x"] + i["border"] + 40, y + 1)   # inside the border
        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1)
        time.sleep(0.3)
        seen = self.frames(lambda: self.x.key("ctrl+alt+Left"), edge)
        self.assertGreater(len(seen), 20, "screen grabs too slow to see the zoom")
        self.assertGreater(self.grown(seen, MAGENTA), 0, "no grab caught it smaller than full size")
        self.assertEqual(seen[-1].getpixel((5, 0)), MAGENTA, "never reached full size")

        self.x.key("ctrl+alt+Right")
        wait_for(lambda: self.x.current_ws() == 1)
        time.sleep(0.3)
        seen = self.frames(lambda: self.window(cls="new", colour="00ff00"), edge, 0.5)
        self.assertEqual(self.grown(seen, (0, 255, 0)), 0, "a new window zoomed")
        self.assertEqual(seen[-1].getpixel((5, 0)), (0, 255, 0))


if __name__ == "__main__":
    unittest.main()
