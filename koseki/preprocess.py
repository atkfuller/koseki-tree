"""Image variants for OCR and for the vision model, cached under cache/images/<variant>/.

Variants:
  orig        the dataset scan unchanged
  decolor     per-pixel max(R,G,B): erases the cyan security paper, mascot and watermark,
              keeps the (achromatic) ink. docs/findings.md §3: helps brush pages.
  decolor_x2  decolor, then 2x Lanczos upscale. The workbook scans are ~1100 px wide
              (~1/3 of a 300 dpi render), so body characters are ~10 px tall.
  decolor_x3  same at 3x.

    python -m koseki.preprocess            # build every variant for every page
"""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent  # code, prompts, configs
# where the data lives: scans, cache, runs, library, tree. A family's workspace sets KOSEKI_HOME;
# agents inherit it, so their tools read the same workspace.
DATA = Path(os.environ.get("KOSEKI_HOME") or ROOT).resolve()
WORKSPACES = ROOT / "workspaces"
DATASET = DATA / "dataset"
CACHE = DATA / "cache" / "images"
HIRES_PAGES = DATA / "cache" / "hires" / "pages"
VARIANTS = ["orig", "decolor", "decolor_x2", "decolor_x3", "hires_orig", "hires_decolor"]
# Default image source for every tool: the high-resolution original (koseki-pictures/*.pdf,
# matched and aligned by koseki.hires) where one exists, else the workbook image. Agents call
# the tools without environment variables, so the default must be the one runs should use.
SOURCE = os.environ.get("KOSEKI_SOURCE", "hires")


COLLECTION = DATA / "collection"  # registers added from plain scans (koseki.collection); private


def collection_pages() -> list[dict]:
    """Rows for pages added from plain scans, in the manifest's shape (split "collection")."""
    reg_file = COLLECTION / "registers.json"
    if not reg_file.exists():
        return []
    rows = []
    for reg, info in json.loads(reg_file.read_text()).items():
        for pid in info["pages"]:
            rows.append({"page_id": pid, "register_id": reg, "split": "collection", "kind": "koseki",
                         "family": info["family"], "script": "", "primary_image": info["images"][pid]})
    return rows


def pages(split: str | None = None) -> list[dict]:
    """Koseki pages (optionally one split): the workbook dataset's, if present, then the collection's."""
    rows = []
    if (DATASET / "manifest.csv").exists():
        with open(DATASET / "manifest.csv", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["kind"] == "koseki"]
    rows += collection_pages()
    return [r for r in rows if split is None or r["split"] == split]


def workbook_image(page_id: str) -> Path:
    """The page's own image: the workbook scan, or the scan added to the collection."""
    for r in pages():
        if r["page_id"] == page_id:
            return Path(r["primary_image"]) if r["split"] == "collection" else DATASET / r["primary_image"]
    raise KeyError(page_id)


def has_hires(page_id: str) -> bool:
    return (HIRES_PAGES / f"{page_id}.png").exists()


def source_image(page_id: str, source: str | None = None) -> Path:
    """The page image to read: the aligned high-res original if available and requested."""
    if (source or SOURCE) == "hires" and has_hires(page_id):
        return HIRES_PAGES / f"{page_id}.png"
    return workbook_image(page_id)


def decolor(im: Image.Image) -> Image.Image:
    a = np.asarray(im.convert("RGB"))
    return Image.fromarray(a.max(axis=2).astype(np.uint8), mode="L")


def make_variant(page_id: str, variant: str) -> Path:
    out = CACHE / variant / f"{page_id}.png"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    source = "hires" if variant.startswith("hires_") else "workbook"
    base = variant[len("hires_"):] if source == "hires" else variant
    im = Image.open(source_image(page_id, source))
    variant = base
    if variant == "orig":
        im = im.convert("RGB")
    elif variant.startswith("decolor"):
        im = decolor(im)
        if variant.endswith(("_x2", "_x3")):
            k = int(variant[-1])
            im = im.resize((im.width * k, im.height * k), Image.LANCZOS)
    else:
        raise ValueError(variant)
    im.save(out)
    return out


def main(argv: list[str]) -> int:
    variants = argv or VARIANTS
    for r in pages():
        for v in variants:
            make_variant(r["page_id"], v)
    print(f"built {len(pages())} pages x {variants} -> {CACHE}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
