"""Inputs for the LLM stage: zoomed image views and reading-ordered OCR hints.

    python -m koseki.views            # build views + hints for every koseki page

cache/views/<page_id>/
  full.png         decolored page at original size (cyan security paper removed)
  color.jpg        original colour scan (stamps and X marks are easier to see in colour)
  q_tr/q_tl/q_br/q_bl.png
                   quadrants (top-right, top-left, bottom-right, bottom-left), 12% overlap,
                   decolored and upscaled 2x so the ~10 px body characters become legible
cache/hints/<engine>-<variant>/<page_id>.txt
                   OCR lines in vertical reading order (columns right->left, top->bottom),
                   each with its position in ORIGINAL-image pixels
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

from koseki.preprocess import DATA, ROOT, SOURCE, decolor, has_hires, make_variant, pages, source_image

# Workbook-image views keep their original location (earlier runs reference them).
VIEWS = DATA / "cache" / ("views_hires" if SOURCE == "hires" else "views")
HINTS = DATA / "cache" / "hints"
OCR = DATA / "cache" / "ocr"
QUADRANTS = {"q_tr": (1, 0), "q_tl": (0, 0), "q_br": (1, 1), "q_bl": (0, 1)}
OVERLAP = 0.12
ZOOM = 2


def build_views(page_id: str) -> Path:
    out = VIEWS / page_id
    if (out / "q_bl.png").exists():
        return out
    out.mkdir(parents=True, exist_ok=True)
    src = Image.open(source_image(page_id)).convert("RGB")
    dec = decolor(src)
    # Quadrants of a high-res scan are already ~1000-1300 px; small scans (the ~1100 px workbook
    # images, phone photos sent at low size) are upscaled 2x.
    zoom = 1 if src.width >= 1500 else ZOOM
    dec.save(out / "full.png")
    src.save(out / "color.jpg", quality=90)
    W, H = dec.size
    hw, hh = W / 2, H / 2
    for name, (cx, cy) in QUADRANTS.items():
        x0 = max(0, int(cx * hw - OVERLAP * W)) if cx else 0
        x1 = W if cx else min(W, int(hw + OVERLAP * W))
        y0 = max(0, int(cy * hh - OVERLAP * H)) if cy else 0
        y1 = H if cy else min(H, int(hh + OVERLAP * H))
        crop = dec.crop((x0, y0, x1, y1))
        if zoom != 1:
            crop = crop.resize((crop.width * zoom, crop.height * zoom), Image.LANCZOS)
        crop.save(out / f"{name}.png")
        (out / f"{name}.json").write_text(json.dumps({"origin": [x0, y0], "zoom": zoom, "size": [x1 - x0, y1 - y0]}))
    return out


def reading_order(lines: list[dict], col_tol: float) -> list[dict]:
    """Vertical Japanese: cluster by x-centre into columns, right to left; top to bottom inside."""
    items = sorted(lines, key=lambda l: -(l["box"][0] + l["box"][2]) / 2)
    cols: list[list[dict]] = []
    for l in items:
        xc = (l["box"][0] + l["box"][2]) / 2
        if cols and abs(cols[-1][0]["_xc"] - xc) <= col_tol:
            cols[-1].append(l)
        else:
            cols.append([l])
        l["_xc"] = xc
    out = []
    for c in cols:
        out += sorted(c, key=lambda l: l["box"][1])
    return out


def build_hints(page_id: str, engine: str, variant: str) -> Path | None:
    src = OCR / engine / variant / f"{page_id}.json"
    if not src.exists():
        return None
    data = json.loads(src.read_text())
    with Image.open(source_image(page_id)) as im:
        W, _ = im.size  # hints are in the coordinates of the image the agents see
    scale = data["image"][0] / W
    lines = [{**l, "box": [v / scale for v in l["box"]]} for l in data["lines"]]
    ordered = reading_order(lines, col_tol=W * 0.012)
    out = HINTS / f"{engine}-{variant}" / f"{page_id}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = [f"# {engine} OCR of {page_id} ({variant}). Vertical reading order: columns right->left.",
            "# [x y] = top-left of the line in the ORIGINAL scan's pixels; s = engine confidence (unreliable).",
            "# OCR on these brush pages is noisy: treat every line as a hint to check against the image."]
    for l in ordered:
        x0, y0 = int(l["box"][0]), int(l["box"][1])
        rows.append(f"[{x0:4d} {y0:4d}] s={l['score']:.2f} {l['text']}")
    out.write_text("\n".join(rows) + "\n")
    return out


def main(argv: list[str]) -> int:
    engines = ([("yomitoku", "hires_decolor"), ("paddle", "hires_decolor"), ("ndl", "hires_decolor")]
               if SOURCE == "hires" else [("yomitoku", "decolor_x2"), ("paddle", "decolor_x2")])
    n_hints = 0
    for r in pages():
        build_views(r["page_id"])
        for e, v in engines:
            n_hints += build_hints(r["page_id"], e, v) is not None
    print(f"views for {len(pages())} pages, {n_hints} hint files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
