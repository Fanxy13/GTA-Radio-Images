#!/usr/bin/env python3
"""Cut the Liberty City Stories logo out of the wiki cover art (File:CoverArt-GTALCS.png)
-> scripts/custom/lcs_logo.png. The white letters and the red tagline are found by color,
the black outline is redrawn uniformly around them.

Usage: python3 scripts/extract_lcs_logo.py CoverArt-GTALCS.png scripts/custom/lcs_logo.png
"""
import sys
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage as ndi

src, dst, R = sys.argv[1], sys.argv[2], 15          # R = outline width in px
a = np.array(Image.open(src).convert("RGB")).astype(int)
H, W = a.shape[:2]
r, g, b = a[..., 0], a[..., 1], a[..., 2]
yy = np.arange(H)[:, None] * np.ones((1, W), int)
reg = np.zeros((H, W), bool)
reg[150:980, 80:1200] = True                        # logo area on the 1280x1580 cover


def keep_big(mask, minsize):
    lab, n = ndi.label(mask)
    sizes = ndi.sum(mask, lab, range(1, n + 1))
    return np.isin(lab, [i + 1 for i, s in enumerate(sizes) if s >= minsize])


white = keep_big((a.min(axis=2) >= 238) & reg, 2500)
red = keep_big((r > 140) & (g < 85) & (b < 85) & reg & (yy > 760), 600)
dark_red = (r > 80) & (g < 60) & (b < 60) & reg & (yy > 760) & (ndi.distance_transform_edt(~red) < 12)
core = ndi.binary_closing(white | red | dark_red, iterations=2)
y, x = np.ogrid[-R:R + 1, -R:R + 1]
mask = ndi.binary_fill_holes(ndi.binary_dilation(core, structure=(x * x + y * y) <= R * R))
color = np.zeros_like(a)
color[core] = a[core]
alpha = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.0))
img = Image.fromarray(np.dstack([color.astype(np.uint8), np.array(alpha)]), "RGBA")
img.crop(img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()).save(dst, optimize=True)
