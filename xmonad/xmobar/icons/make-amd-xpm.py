#!/usr/bin/env python3
"""Draws the AMD corner-arrow logo as a 16 px XPM for the xmobar GPU segment.

No AMD logo ships with the system or the Nerd Font, so it is drawn from its
shapes: an arrow along the top and right edges with 45-degree ends, and a
smaller block in the inner corner. Drawn large, scaled down, on the bar's
black. Run it again (python3 make-amd-xpm.py) to regenerate amd.xpm.
"""
from pathlib import Path
from PIL import Image, ImageDraw

RED = (237, 28, 36)          # AMD red
BIG, SIZE = 160, 16
s = BIG / 100                # shapes below are on a 100 x 100 grid

img = Image.new("RGB", (BIG, BIG), (0, 0, 0))
d = ImageDraw.Draw(img)
pts = lambda *p: [(x * s, y * s) for x, y in p]
# arrow: top bar + right bar, both ends cut at 45 degrees
d.polygon(pts((0, 0), (100, 0), (100, 100), (72, 72), (72, 28), (28, 28)), fill=RED)
# inner block, its outer corner cut on the same diagonal
d.polygon(pts((28, 42), (58, 42), (58, 72), (44, 72), (28, 56)), fill=RED)

icon = img.resize((SIZE, SIZE), Image.LANCZOS).quantize(colors=32)
pal = icon.getpalette()
px = [icon.getpixel((x, y)) for y in range(SIZE) for x in range(SIZE)]
used = sorted(set(px))
chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
key = {c: chars[i] for i, c in enumerate(used)}

lines = ["/* XPM */", "static char *amd[] = {",
         "/* AMD logo for the xmobar GPU segment, 16 px, on black (make-amd-xpm.py) */",
         f'"{SIZE} {SIZE} {len(used)} 1",']
for c in used:
    r, g, b = pal[3 * c:3 * c + 3]
    lines.append(f'"{key[c]} c #{r:02x}{g:02x}{b:02x}",')
rows = ["".join(key[px[y * SIZE + x]] for x in range(SIZE)) for y in range(SIZE)]
lines += [f'"{r}",' for r in rows[:-1]] + [f'"{rows[-1]}"', "};"]

out = Path(__file__).with_name("amd.xpm")
out.write_text("\n".join(lines) + "\n")
print(f"wrote {out} ({len(used)} colours)")
