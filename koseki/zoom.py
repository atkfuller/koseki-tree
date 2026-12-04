"""Zoom tool for reader agents: crop any region of a page and upscale it.

    python -m koseki.zoom <page_id> <x0> <y0> <x1> <y1> [scale] [--color]

Coordinates are in full.png pixels (the gridded view full_grid.png shows them).
Writes cache/zoom/<page_id>/<x0>_<y0>_<x1>_<y1>_s<scale>[_c].png and prints its path,
which the agent then views with the Read tool. Default scale 3; --color uses the
colour scan instead of the decoloured one.
"""
from __future__ import annotations

import sys

from PIL import Image, ImageDraw

from koseki.preprocess import DATA, ROOT, SOURCE, decolor, source_image

ZOOM_DIR = DATA / "cache" / ("zoom_hires" if SOURCE == "hires" else "zoom")
MAX_SIDE = 1500  # keep crops within what the vision model sees without downscaling


def zoom(page_id: str, x0: int, y0: int, x1: int, y1: int, scale: float = 3, color: bool = False) -> str:
    src = Image.open(source_image(page_id)).convert("RGB")
    im = src if color else decolor(src)
    W, H = im.size
    x0, x1 = sorted((max(0, min(W, x0)), max(0, min(W, x1))))
    y0, y1 = sorted((max(0, min(H, y0)), max(0, min(H, y1))))
    if x1 - x0 < 4 or y1 - y0 < 4:
        raise SystemExit(f"region too small after clipping to the {W}x{H} page")
    crop = im.crop((x0, y0, x1, y1))
    scale = min(scale, MAX_SIDE / max(crop.size))
    crop = crop.resize((max(1, int(crop.width * scale)), max(1, int(crop.height * scale))), Image.LANCZOS)
    out = ZOOM_DIR / page_id / f"{x0}_{y0}_{x1}_{y1}_s{scale:.1f}{'_c' if color else ''}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    crop.save(out)
    return str(out)


def grid_view(page_id: str) -> str:
    """full.png with a labelled 100 px coordinate grid, for aiming zooms."""
    from koseki.views import VIEWS
    out = VIEWS / page_id / "full_grid.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        return str(out)
    im = decolor(Image.open(source_image(page_id))).convert("RGB")
    d = ImageDraw.Draw(im)
    W, H = im.size
    for x in range(0, W, 100):
        d.line([(x, 0), (x, H)], fill=(255, 0, 0), width=1)
        d.text((x + 2, 2), str(x), fill=(255, 0, 0))
        d.text((x + 2, H - 12), str(x), fill=(255, 0, 0))
    for y in range(0, H, 100):
        d.line([(0, y), (W, y)], fill=(0, 0, 255), width=1)
        d.text((2, y + 2), str(y), fill=(0, 0, 255))
        d.text((W - 30, y + 2), str(y), fill=(0, 0, 255))
    im.save(out)
    return str(out)


def main(argv: list[str]) -> int:
    color = "--color" in argv
    args = [a for a in argv if a != "--color"]
    if len(args) not in (5, 6):
        print(__doc__)
        return 2
    page_id, *nums = args
    x0, y0, x1, y1 = (int(float(v)) for v in nums[:4])
    scale = float(nums[4]) if len(nums) == 5 else 3
    print(zoom(page_id, x0, y0, x1, y1, scale, color))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
