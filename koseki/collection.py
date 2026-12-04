"""Add koseki registers from plain scans: no workbook or translation needed.

    python -m koseki.collection add <register> <scan.pdf | page images...> [--pages 3-10] [--family <name>]
    python -m koseki.collection list
    python -m koseki.collection remove <register>

A register is one household's koseki (often several pages). Give it a short name of your own,
like `yamada_taichi_1`; the part before the first `_` is the family (override with --family).
A PDF from a scanning app holds one page scan per PDF page; `--pages 3-10` takes just those PDF
pages (a family PDF often holds several registers: add each with its own page range). Photos
(.jpg / .png) are added in the order given.

Pages become `<register>-1`, `<register>-2` ... in collection/ (private: it holds the scans):
  collection/registers.json         register -> family, pages, image files, source
  collection/scans/<page_id>.orig.<ext>  each page scan as given (PDF pages extracted without re-encoding)
  collection/scans/<page_id>.png         the same, cropped to the register's ruled frame (what is read;
                                         `--no-crop` keeps the whole scan)
Then the reading inputs are built for each new page: the page views (koseki.views) and, for each
OCR engine installed under .venvs/ (ndl, yomitoku, paddle), its text as hints. Engines that are not
installed are skipped; the readers work without them, a little less accurately (docs/hillclimb.md).
After adding, `python -m koseki.pipeline update` reads the new registers and rebuilds the tree.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from koseki.preprocess import COLLECTION, ROOT, make_variant, pages

SCANS = COLLECTION / "scans"
REGISTERS = COLLECTION / "registers.json"
OCR_ENGINES = [("ndl", "hires_decolor"), ("yomitoku", "hires_decolor"), ("paddle", "hires_decolor")]
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}


def load() -> dict:
    return json.loads(REGISTERS.read_text()) if REGISTERS.exists() else {}


def frame_box(path: Path, pad_x: float = 0.015, pad_y: float = 0.03, gap: float = 0.04) -> list[int] | None:
    """The register's ruled frame on a scan, padded a little: the stretch of the page that holds
    long ruled lines (a lone line past an empty gap, like the copy's paper edge, is left out).
    None when no clear frame is found. Against the 37 hand-cropped originals: mean overlap 0.93,
    lowest 0.86; what it leaves out is margin (security paper, the city's certification stamp)."""
    import cv2
    import numpy as np
    im = cv2.imread(str(path))
    if im is None:
        return None
    g = im.max(axis=2)  # decolour: the security paper goes white, ink stays dark
    H, W = g.shape
    ink = (g < 150).astype(np.uint8) * 255
    hor = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (W // 10, 1)))
    ver = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, H // 10)))
    lines = cv2.bitwise_or(hor, ver)
    m = int(0.02 * min(W, H))  # ignore the scan's own edges
    lines[:m, :] = 0
    lines[-m:, :] = 0
    lines[:, :m] = 0
    lines[:, -m:] = 0

    def main_run(counts, max_gap):
        idx = np.nonzero(counts)[0]
        if len(idx) < 2:
            return None
        parts = np.split(idx, np.nonzero(np.diff(idx) > max_gap)[0] + 1)
        best = max(parts, key=lambda q: counts[q].sum())
        return int(best[0]), int(best[-1])

    xr = main_run((lines > 0).sum(axis=0), int(gap * W))
    if not xr:
        return None
    yr = main_run((lines[:, xr[0]:xr[1] + 1] > 0).sum(axis=1), int(gap * H))  # within the frame's columns
    if not yr or (xr[1] - xr[0]) * (yr[1] - yr[0]) < 0.3 * W * H:
        return None
    # Handwriting can break a frame's short rulings (the name boxes along the bottom), leaving the
    # rest of the frame past a gap. Grow the top and bottom while the next band is as inky as
    # register content (about 0.10-0.18 of pixels; the margin's security paper stays under 0.05).
    dark = (g < 150)[:, xr[0]:xr[1] + 1]
    band = max(1, H // 100)
    y0, y1 = yr
    while y0 - band >= 0 and dark[y0 - band:y0].mean() >= 0.08:
        y0 -= band
    while y1 + band <= H and dark[y1:y1 + band].mean() >= 0.08:
        y1 += band
    yr = (y0, y1)
    px, py = int(pad_x * W), int(pad_y * H)
    return [max(0, xr[0] - px), max(0, yr[0] - py), min(W, xr[1] + px), min(H, yr[1] + py)]


def _crop_to_frame(src: Path, dest: Path) -> bool:
    """Write the scan cropped to its register frame (lossless PNG). False if no frame was found."""
    box = frame_box(src)
    if not box:
        return False
    from PIL import Image
    with Image.open(src) as im:
        im.convert("RGB").crop(tuple(box)).save(dest)
    return True


def _page_range(spec: str | None) -> tuple[int, int] | None:
    if not spec:
        return None
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", spec.strip())
    if not m:
        raise SystemExit(f"--pages wants a range like 3-10, not {spec!r}")
    a = int(m.group(1))
    return a, int(m.group(2) or a)


def _pdf_pages(pdf: Path, rng: tuple[int, int] | None, tmp: Path) -> list[Path]:
    """One image per PDF page: the embedded scan as is when the page holds exactly one image,
    else the page rendered at 300 dpi."""
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    n = int(re.search(r"^Pages:\s+(\d+)", info, re.M).group(1))
    first, last = rng or (1, n)
    if not (1 <= first <= last <= n):
        raise SystemExit(f"{pdf.name} has {n} pages; --pages {first}-{last} is outside that")
    listing = subprocess.run(["pdfimages", "-list", "-f", str(first), "-l", str(last), str(pdf)],
                             capture_output=True, text=True, check=True).stdout.splitlines()[2:]
    per_page: dict[int, int] = {}
    for line in listing:
        cols = line.split()
        if len(cols) > 2 and cols[2] == "image":
            per_page[int(cols[0])] = per_page.get(int(cols[0]), 0) + 1
    out = []
    for pg in range(first, last + 1):
        prefix = tmp / f"p{pg:04d}"
        if per_page.get(pg) == 1:
            subprocess.run(["pdfimages", "-all", "-f", str(pg), "-l", str(pg), str(pdf), str(prefix)], check=True)
        else:
            subprocess.run(["pdftoppm", "-r", "300", "-png", "-f", str(pg), "-l", str(pg), str(pdf), str(prefix)], check=True)
        got = sorted(tmp.glob(f"p{pg:04d}*"))
        if len(got) != 1:
            raise SystemExit(f"could not extract PDF page {pg} of {pdf.name}")
        out.append(got[0])
    return out


def add(register: str, files: list[str], page_range: str | None = None, family: str | None = None,
        prepare_inputs: bool = True, crop: bool = True) -> list[str]:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", register):
        raise SystemExit("use a register name of lower-case letters, digits, - and _ (e.g. yamada_taichi_1)")
    regs = load()
    if register in regs or register in {r["register_id"] for r in pages() if r["split"] != "collection"}:
        raise SystemExit(f"a register named {register} already exists")
    paths = [Path(f).expanduser().resolve() for f in files]
    for p in paths:
        if not p.exists():
            raise SystemExit(f"no such file: {p}")
    SCANS.mkdir(parents=True, exist_ok=True)
    new_pages, images = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        sources = []
        for p in paths:
            if p.suffix.lower() == ".pdf":
                sources += _pdf_pages(p, _page_range(page_range), Path(tmp))
            elif p.suffix.lower() in IMAGE_EXT:
                sources.append(p)
            else:
                raise SystemExit(f"{p.name}: add PDFs or page images (.jpg, .png, .tif)")
        originals, cropped = {}, 0
        for k, src in enumerate(sources, 1):
            pid = f"{register}-{k}"
            ext = ".jpg" if src.suffix.lower() in (".jpg", ".jpeg") else src.suffix.lower()
            orig = SCANS / f"{pid}.orig{ext}"
            shutil.copy(src, orig)
            originals[pid] = str(orig)
            # read from the register's frame: wide margins shrink the text in every view the
            # readers get (on one test page the uncropped scan lost 6 of 20 fields)
            work = SCANS / f"{pid}.png"
            if crop and _crop_to_frame(orig, work):
                images[pid] = str(work)
                cropped += 1
            else:
                images[pid] = str(orig)
            new_pages.append(pid)
    regs[register] = {"family": family or register.split("_")[0], "pages": new_pages, "images": images,
                      "originals": originals,
                      "source": [p.name for p in paths] + ([f"pages {page_range}"] if page_range else [])}
    REGISTERS.write_text(json.dumps(regs, ensure_ascii=False, indent=1))
    print(f"added {register}: {len(new_pages)} page(s) {new_pages[0]} .. {new_pages[-1]}, "
          f"{cropped} cropped to the register frame")
    if prepare_inputs:
        build_inputs(new_pages)
    return new_pages


def build_inputs(page_ids: list[str]) -> None:
    """Views and OCR hints for these pages (what the readers are given)."""
    from koseki.views import build_hints, build_views
    from koseki.zoom import grid_view
    for pid in page_ids:
        build_views(pid)
        grid_view(pid)
    for engine, variant in OCR_ENGINES:
        py = ROOT / ".venvs" / engine / "bin" / "python"
        if os.environ.get("KOSEKI_NO_OCR"):  # tests: views only
            print(f"  OCR {engine}: skipped (KOSEKI_NO_OCR)")
            continue
        if not py.exists():
            print(f"  OCR {engine}: not installed, skipped")
            continue
        for pid in page_ids:
            make_variant(pid, variant)
        p = subprocess.run([str(py), str(ROOT / "scripts" / "ocr" / "run_engine.py"), engine, variant, *page_ids],
                           cwd=ROOT, capture_output=True, text=True)
        if p.returncode:
            print(f"  OCR {engine}: failed ({p.stderr.strip()[-200:]}); the readers will do without it")
            continue
        n = sum(build_hints(pid, engine, variant) is not None for pid in page_ids)
        print(f"  OCR {engine}: hints for {n} of {len(page_ids)} page(s)")


def remove(register: str) -> None:
    """Take a register out of the collection (its scans too). Pages already read stay in library/."""
    regs = load()
    if register not in regs:
        raise SystemExit(f"no register named {register} in the collection")
    for img in [*regs[register]["images"].values(), *regs[register].get("originals", {}).values()]:
        Path(img).unlink(missing_ok=True)
    del regs[register]
    REGISTERS.write_text(json.dumps(regs, ensure_ascii=False, indent=1))
    print(f"removed {register}")


def show() -> None:
    for reg, info in load().items():
        print(f"{reg:32s} {len(info['pages']):2d} page(s)  family {info['family']:12s} from {', '.join(info['source'])}")


if __name__ == "__main__":
    a = sys.argv[1:]
    opt = lambda flag: a[a.index(flag) + 1] if flag in a else None  # noqa: E731
    rest = [x for i, x in enumerate(a) if x not in ("--pages", "--family") and (i == 0 or a[i - 1] not in ("--pages", "--family"))]
    if rest[:1] == ["add"] and len(rest) >= 3:
        add(rest[1], [x for x in rest[2:] if x != "--no-crop"], opt("--pages"), opt("--family"), crop="--no-crop" not in a)
    elif rest[:1] == ["remove"] and len(rest) == 2:
        remove(rest[1])
    elif rest[:1] == ["list"]:
        show()
    else:
        print(__doc__)
        sys.exit(2)
