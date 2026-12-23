#!/usr/bin/env python3
"""Build images/<key>.png (512x512, transparent) for every station in logo-map.json.

Sources are downloaded from the GTA Wiki (Fandom) or read from scripts/custom/.
Every logo is: background removed (if configured) -> trimmed -> scaled to fit
512x512 (SVGs are rendered crisp, small rasters are upscaled with smoothing +
sharpening) -> centered on a transparent canvas.

logo-map.json values:
  "File.png"                                  wiki file
  {"file": "File.png", "bg": "black"}         wiki file + remove background
  {"custom": "scripts/custom/x.png", ...}     local source file
  bg: "black" | "head"  (flood-fill from the border, see remove_bg), tol: black threshold (default 40)
  badge: true  adds the game's logo (images/games/<game>.png) on a small white card in the
               bottom-right corner, kept away from the edges;
               used for stations whose logo is identical in two games

Usage: pip install pillow cairosvg numpy scipy opencv-python-headless
       python3 scripts/fetch_logos.py [--cache DIR] [--only 6/,games/6]
--only rebuilds just the keys with these prefixes and keeps all other images and manifest entries.
"""
import io, json, os, sys, time, urllib.parse, urllib.request

import cairosvg
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as ndi

SIZE = 512      # output is SIZE x SIZE
PAD = 16        # transparent margin around the logo
SS = 2          # supersampling factor for upscaling
API = "https://gta.fandom.com/api.php"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
UA = {"User-Agent": "gta-radio-images-fetch/1.0"}


def http(url):
    for i in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        except Exception:
            if i == 3:
                raise
            time.sleep(1 + i)


def image_urls(titles):
    out = {}
    for i in range(0, len(titles), 40):
        chunk = titles[i:i + 40]
        q = urllib.parse.urlencode({
            "action": "query", "prop": "imageinfo", "iiprop": "url",
            "titles": "|".join("File:" + t for t in chunk), "format": "json", "redirects": 1})
        d = json.loads(http(API + "?" + q))
        redirects = {r["to"]: r["from"] for r in d["query"].get("redirects", [])}
        norm = {n["to"]: n["from"] for n in d["query"].get("normalized", [])}
        for p in d["query"]["pages"].values():
            src = redirects.get(p["title"], p["title"])
            src = norm.get(src, src)
            if "imageinfo" in p:
                out[src[len("File:"):]] = p["imageinfo"][0]["url"]
    return out


# ---------------------------------------------------------------- background
def _flood_mask(cand):
    """Pixels of `cand` that are connected to the image border."""
    lab, _ = ndi.label(cand)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    return np.isin(lab, list(border))


def _cut_lettering(img, size=1024):
    """Lettering with a white contour and a dark outer stroke on a busy background
    (6/mudclub): keep the white contour, fill it, grow it by the stroke width."""
    big = cv2.resize(np.array(img.convert("RGB")), (size, size), interpolation=cv2.INTER_LANCZOS4)
    hsv = cv2.cvtColor(big, cv2.COLOR_RGB2HSV)
    white = (hsv[..., 1] < 110) & (hsv[..., 2] > 185)
    lab, n = ndi.label(white)
    keep = np.isin(lab, 1 + np.flatnonzero(ndi.sum(white, lab, range(1, n + 1)) > 300))
    ellipse = lambda d: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d))
    m = cv2.morphologyEx(keep.astype(np.uint8), cv2.MORPH_CLOSE, ellipse(17))
    m = cv2.dilate(ndi.binary_fill_holes(m).astype(np.uint8), ellipse(25))
    alpha = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.2)
    alpha = np.clip((alpha - 0.5) * 1.8 + 0.5, 0, 1)
    return Image.fromarray(np.dstack([big, (alpha * 255).astype(np.uint8)]), "RGBA")


def remove_bg(img, mode, tol=40):
    if mode == "lettering":
        return _cut_lettering(img)
    if mode == "ink":        # black artwork on a bright gradient (6/vault)
        value = np.array(img.convert("RGB")).max(axis=2).astype(np.float32)
        alpha = (np.clip((150 - value) / 90, 0, 1) * 255).astype(np.uint8)
        black = np.zeros(value.shape + (3,), np.uint8)
        return Image.fromarray(np.dstack([black, alpha]), "RGBA")
    a = np.array(img.convert("RGB")).astype(np.int32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    if mode == "black":
        cand = a.max(axis=2) <= tol
    elif mode == "head":     # bluish background + light glow around dark teal letters
        cand = (b > g + 8) | (a.min(axis=2) > 170)
    else:
        raise ValueError(mode)
    bg = _flood_mask(cand)
    alpha = Image.fromarray(((~bg) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
    alpha = np.array(alpha)
    alpha[bg & (alpha < 255)] = np.minimum(alpha[bg & (alpha < 255)], 128)
    out = np.dstack([a.astype(np.uint8), alpha])
    return Image.fromarray(out, "RGBA")


# ------------------------------------------------------------------- scaling
def _trim(img):
    bbox = img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    return img.crop(bbox) if bbox else img


def _upscale(img, scale):
    """Smooth upscale of a small raster logo: Lanczos, bilateral smoothing,
    unsharp mask and a crisper alpha edge, computed at SS x the target size."""
    arr = np.array(img)
    a = arr[..., 3]
    opaque = a >= 128
    rgb = arr[..., :3]
    if opaque.sum() > 16 and (~opaque).any():  # colors of (semi-)transparent px are unreliable: take the nearest solid color
        idx = ndi.distance_transform_edt(~opaque, return_distances=False, return_indices=True)
        rgb = rgb[idx[0], idx[1]]
    s = scale * SS
    size = (max(1, round(img.width * s)), max(1, round(img.height * s)))
    rgb_big = np.array(Image.fromarray(rgb).resize(size, Image.LANCZOS))
    a_big = np.array(Image.fromarray(a).resize(size, Image.BICUBIC)).astype(np.float32) / 255

    sig = max(1.0, s * 0.9)
    rgb_big = cv2.bilateralFilter(rgb_big, d=0, sigmaColor=28, sigmaSpace=sig)
    blur = cv2.GaussianBlur(rgb_big, (0, 0), sig * 0.7)
    rgb_big = np.clip(rgb_big.astype(np.float32) * 1.6 - blur.astype(np.float32) * 0.6, 0, 255).astype(np.uint8)

    a_big = cv2.GaussianBlur(a_big, (0, 0), max(0.6, s * 0.25))
    a_big = np.clip((a_big - 0.5) * 1.8 + 0.5, 0, 1)
    out = np.dstack([rgb_big, (a_big * 255).astype(np.uint8)])
    return Image.fromarray(out, "RGBA")


def to_square_png(data, is_svg, bg=None, tol=40):
    box = SIZE - 2 * PAD
    if is_svg:      # render large, the final downscale keeps it crisp
        img = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=data, output_width=SIZE * 3))).convert("RGBA")
        img = _trim(img)
    else:
        img = Image.open(io.BytesIO(data)).convert("RGBA")
        if bg:
            img = remove_bg(img, bg, tol)
        img = _trim(img)
        scale = min(box / img.width, box / img.height)
        if scale > 1:                       # small source: smooth upscale (result is SS x target)
            img = _upscale(img, scale)
    fit = min(box / img.width, box / img.height)
    img = img.resize((max(1, round(img.width * fit)), max(1, round(img.height * fit))), Image.LANCZOS)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.paste(img, ((SIZE - img.width) // 2, (SIZE - img.height) // 2), img)
    return canvas


# ------------------------------------------------------- visible on white
OUTLINE = 5                   # px, dark stroke added to logos whose edge disappears on white
OUTLINE_RGB = (20, 20, 24)


def _on_white_min(arr):
    al = arr[..., 3:4] / 255.0
    return (arr[..., :3] * al + 255 * (1 - al)).min(axis=2) / 255.0, al[..., 0]


def edge_faint_share(img):
    """Share of the outer silhouette that is almost white on a white page."""
    arr = np.array(img).astype(float)
    lum, al = _on_white_min(arr)
    outside = al < 0.08
    lab, _ = ndi.label(outside)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    outer = np.isin(lab, list(border))
    boundary = (al > 0.5) & ndi.binary_dilation(outer, iterations=2)
    return float((boundary & (lum > 0.72)).sum()) / max(int(boundary.sum()), 1)


def make_visible_on_white(img):
    """1) translucent parts (alpha < 0.5) become solid, 2) logos whose edge is nearly
    white get a thin dark outline (like the black outline of the GTA logos)."""
    arr = np.array(img).astype(float)
    al = arr[..., 3] / 255.0
    present = al > 0.08
    if present.any() and ((al < 0.5) & present).sum() / present.sum() > 0.10:
        arr[..., 3] = np.clip(al * 3.0, 0, 1) * 255
        img = Image.fromarray(arr.astype(np.uint8), "RGBA")
    if edge_faint_share(img) <= 0.20:
        return img
    arr = np.array(img).astype(float)
    a = arr[..., 3] / 255.0
    d = ndi.distance_transform_edt(a < 0.5)                  # distance to the logo
    oa = np.clip(OUTLINE + 0.5 - d, 0, 1)                    # anti-aliased ring around it
    out_a = a + oa * (1 - a)
    ol = np.array(OUTLINE_RGB, float)
    rgb = (arr[..., :3] * a[..., None] + ol * (oa * (1 - a))[..., None]) / np.maximum(out_a, 1e-6)[..., None]
    return Image.fromarray(np.dstack([rgb, out_a * 255]).astype(np.uint8), "RGBA")


BADGE = 0.36        # card size relative to the canvas
BADGE_MARGIN = 36   # px between card and canvas edge, so rounded or cropped tiles never cut it


def add_game_badge(img, game_img):
    """Put the game logo on a white rounded card near the bottom-right corner,
    slightly over the station logo and well away from the edges."""
    S, k = img.width, 4                                   # k: supersampling for smooth corners
    c = round(S * BADGE); x0 = y0 = S - c - BADGE_MARGIN; r = round(c * 0.16)
    out = img.copy()
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x0, y0 + 4, x0 + c, y0 + c + 4], r, fill=(0, 0, 0, 72))
    out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5)))
    card = Image.new("RGBA", (c * k, c * k), (0, 0, 0, 0)); d = ImageDraw.Draw(card)
    d.rounded_rectangle([0, 0, c * k - 1, c * k - 1], r * k, fill=(0, 0, 0, 30))           # thin edge
    d.rounded_rectangle([3 * k, 3 * k, c * k - 1 - 3 * k, c * k - 1 - 3 * k], (r - 3) * k, fill=(255, 255, 255, 255))
    card = card.resize((c, c), Image.LANCZOS)
    pad = round(c * 0.065)
    g = game_img.convert("RGBA").resize((c - 2 * pad, c - 2 * pad), Image.LANCZOS)
    card.alpha_composite(g, (pad, pad))
    out.alpha_composite(card, (x0, y0))
    return out


def main():
    cache = None
    if "--cache" in sys.argv:
        cache = sys.argv[sys.argv.index("--cache") + 1]
        os.makedirs(cache, exist_ok=True)
    mapping = json.load(open(os.path.join(HERE, "logo-map.json")))
    norm = {k: (v if isinstance(v, dict) else {"file": v}) for k, v in mapping.items()}
    manifest, missing = {}, []
    if "--only" in sys.argv:
        only = tuple(sys.argv[sys.argv.index("--only") + 1].split(","))
        norm = {k: v for k, v in norm.items() if k.startswith(only)}
        manifest = json.load(open(os.path.join(ROOT, "images", "manifest.json")))
    urls = image_urls(sorted({v["file"] for v in norm.values() if "file" in v}))
    for key, cfg in norm.items():
        if "custom" in cfg:
            data = open(os.path.join(ROOT, cfg["custom"]), "rb").read()
            fname, source = cfg["custom"], "custom"
        else:
            fname = cfg["file"]
            url = urls.get(fname) or urls.get(fname.replace("_", " "))
            if not url:
                missing.append(key)
                continue
            cp = os.path.join(cache, key.replace("/", "__") + "_" + fname.replace(" ", "_")) if cache else None
            if cp and os.path.exists(cp):
                data = open(cp, "rb").read()
            else:
                data = http(url)
                if cp:
                    open(cp, "wb").write(data)
            source = "https://gta.fandom.com/wiki/File:" + urllib.parse.quote(fname.replace(" ", "_"))
        rel = f"images/{key}.png"
        dest = os.path.join(ROOT, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        img = to_square_png(data, fname.lower().endswith(".svg"), cfg.get("bg"), cfg.get("tol", 40))
        make_visible_on_white(img).save(dest, optimize=True)
        manifest[key] = {"path": rel, "source": source}
    for key, cfg in norm.items():                         # after all games/* logos exist
        if cfg.get("badge") and key in manifest:
            game = key.split("/")[0]
            dest = os.path.join(ROOT, manifest[key]["path"])
            gimg = Image.open(os.path.join(ROOT, "images", "games", game + ".png"))
            add_game_badge(Image.open(dest).convert("RGBA"), gimg).save(dest, optimize=True)
            manifest[key]["badge"] = f"images/games/{game}.png"
    json.dump(manifest, open(os.path.join(ROOT, "images", "manifest.json"), "w"), indent=2, sort_keys=True)
    print(f"ok: {len(manifest)}  missing: {missing}")


if __name__ == "__main__":
    sys.exit(main())
