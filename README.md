# GTA-Radio-Images

Radio station logos for the GTA radio website, one image per station.
Keys are identical to the station ids of the radio API (`<game>/<station>`).

```
images/3/chat.png
images/4/liberty_rock.png
images/sa/k-dst.png
images/games/3.png     # game logos: 3, vc, sa, lcs, vcs, 4, 5, 6
images/manifest.json   # key -> { path, source }
```

All images are PNG, exactly 512x512 px (1:1), logo scaled proportionally and centered on a transparent background.

## Use on the website

```js
const BASE = 'https://raw.githubusercontent.com/fanxy13/gta-radio-images/main/images/';
const logoUrl = (id) => `${BASE}${id}.png`;   // logoUrl('3/chat')
```

(For production traffic prefer jsDelivr: `https://cdn.jsdelivr.net/gh/fanxy13/gta-radio-images@main/images/<id>.png`)

## Notes

- All logos are transparent PNGs. SVG sources are rendered crisp, small raster sources are upscaled with smoothing and sharpening.
- Every logo is clearly visible on a white background: translucent parts are solidified, and logos whose outer edge is almost white (e.g. `5/los-santos-rock-radio`, `sa/radio-x`, `vc/flash`) get a thin dark outline (`make_visible_on_white` in `scripts/fetch_logos.py`).
- `3/head` is the in-game building texture (background removed).
- `lcs/kjah` keeps its black square: it is part of the badge (leaves and stripes).
- `4/the_vibe` is a hand-made image: its source is `scripts/custom/the_vibe.png`.
- `5/*` are the GTA V / GTA Online stations, rendered from the wiki's SVG logos (`5/media-player` is a hand-drawn vector copy of the 128 px HUD icon; `5/music-locker-radio` is the square tile).
- `6/*` are the GTA VI stations. `6/vault` and `6/mudclub` are cut out of their square tiles (`6/mudclub` comes from a 256 px wiki file and is softer); `6/sniper` keeps its picture, because it is a cover artwork without a separate logo.
- `games/*` are the game logos (`games/lcs` is cut out of the wiki's cover art with `scripts/extract_lcs_logo.py`; `games/vc` and `games/vcs` come from small wiki files and are a bit softer).
- `lcs/lips` and `vcs/flash|vcpr|vrock|wave` reuse the logo of the same station from the earlier game. Because those logos are identical in two games, both versions (`3/lips`, `lcs/lips`, `vc|vcs/flash`, `vcpr`, `vrock`, `wave`) carry the game's logo on a small white card in the bottom-right corner (`"badge": true` in `scripts/logo-map.json`; `manifest.json` lists it as `badge`).

## Regenerating

```bash
pip install pillow cairosvg numpy scipy opencv-python-headless
python3 scripts/fetch_logos.py
python3 scripts/fetch_logos.py --only 6/,games/6   # rebuild a part, keep the rest
```

This downloads everything listed in `scripts/logo-map.json` from the GTA Wiki (plus local files from `scripts/custom/`), removes backgrounds where configured, and writes 512x512 PNGs and `images/manifest.json`. `source` in the manifest links each file's wiki page.

## Copyright

The logos are trademarks / copyrighted material of Rockstar Games / Take-Two. They are collected from the GTA Wiki for a non-commercial fan project and are not covered by any license of this repo.
