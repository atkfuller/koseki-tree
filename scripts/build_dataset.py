#!/usr/bin/env python3
"""Split the koseki translation workbooks into an image / translation dataset.

Each source workbook has one sheet per koseki page. A sheet holds:
  * the original (untranslated) scan, embedded as a PNG picture,
  * red-bordered English text boxes laid over the scan, one per person name,
  * a cell table: title, address, head of household, and one row per person
    (Name / Birth / Relationship / Life Story).

This script separates those into:
  dataset/<split>/images/<page_id>.png            untranslated scan(s), byte-for-byte originals
  dataset/<split>/translations/<page_id>.json     the English translation + name-box positions
  dataset/other/...                               non-koseki sheets (land registry, photos)
  dataset/manifest.csv, dataset/people.csv        flat indexes
  dataset/QA_REPORT.md                            issues detected in the ground-truth translations

The source .xlsx files are only read, never modified. Re-running is safe: every
generated output is rebuilt from scratch; dataset/README.md is left alone.

Usage:  python scripts/build_dataset.py [--src DIR] [--out DIR] [--overlays DIR]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import posixpath
import re
import shutil
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
from lxml import etree
from PIL import Image, ImageDraw

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Short, stable names for each source workbook (used as the page-id prefix).
SOURCES = {
    "Kaneko Koseki Translation.xlsx": "kaneko",
    "Tagomori Koseki Translation.xlsx": "tagomori",
    "Takagi Koseki Translation(maternal side).xlsx": "takagi-maternal",
    "Takagi Koseki Translation(paternal side).xlsx": "takagi-paternal",
    "Yano Koseki Translation.xlsx": "yano",
}

# Held-out registers. A "register" is one koseki document (all pages of it),
# so no page of a test register is ever seen in training. Edit and re-run to
# change the split. Chosen so that every family appears in test and all held-
# out pages are handwritten (the hard case); ~20% of pages.
TEST_REGISTERS = {
    "kaneko_chotaro_1",
    "tagomori_tokichi_1",
    "takagi-paternal_jutaro_1",
    "yano_heishichi_1",
}

# Sheets whose names match this are not koseki pages.
OTHER_SHEET_RE = re.compile(r"land regist", re.I)

# Pages that are typed modern certificates (全部事項証明) rather than
# handwritten pre-computerisation registers (原戸籍). Determined by eye.
TYPED_PAGES = {"takagi-paternal_kiyota_1-1", "takagi-paternal_kiyota_1-2"}

# Outputs owned by this script (deleted and rewritten on every run).
GENERATED = ["train", "test", "other", "manifest.csv", "people.csv", "QA_REPORT.md"]

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}
R_ID = "{%s}id" % NS["r"]
R_EMBED = "{%s}embed" % NS["r"]

EMU_PER_PX = 9525
EMU_PER_PT = 12700
# Excel column widths are in "characters" of the workbook's default font; converting them to
# pixels needs that font's maximum digit width. Values checked against Excel's own absolute
# positions in the workbooks that have them (median error < 1 px).
MAX_DIGIT_WIDTH_PX = {"Calibri": 7, "游ゴシック": 8}
DEFAULT_MAX_DIGIT_WIDTH_PX = 7

FAMILYSEARCH_ID_RE = re.compile(r"\b[0-9A-Z]{4}-[0-9A-Z]{3}\b")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DATE_RE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})\s*,\s*(?:\d{1,2}\s*,\s*)?(\d{4})", re.I)


# ---------------------------------------------------------------------------
# OOXML helpers
# ---------------------------------------------------------------------------

def read_rels(z: zipfile.ZipFile, part: str) -> dict[str, tuple[str, str]]:
    """Return {rId: (relationship type, resolved target part)} for a package part."""
    d, b = posixpath.split(part)
    rels_part = posixpath.join(d, "_rels", b + ".rels")
    if rels_part not in z.namelist():
        return {}
    root = etree.fromstring(z.read(rels_part))
    out = {}
    for r in root.findall("rel:Relationship", NS):
        out[r.get("Id")] = (r.get("Type").rsplit("/", 1)[-1],
                            posixpath.normpath(posixpath.join(d, r.get("Target"))))
    return out


class SheetGeometry:
    """Converts cell anchors (col/row + offset) to absolute EMU positions."""

    def __init__(self, sheet_xml: bytes, max_digit_width: int = DEFAULT_MAX_DIGIT_WIDTH_PX):
        self.mdw = max_digit_width
        root = etree.fromstring(sheet_xml)
        fmt = root.find("m:sheetFormatPr", NS)
        default_w = float(fmt.get("defaultColWidth")) if fmt is not None and fmt.get("defaultColWidth") else None
        default_h = float(fmt.get("defaultRowHeight")) if fmt is not None and fmt.get("defaultRowHeight") else 15.0
        self.default_col_emu = self._col_width_emu(default_w) if default_w else 64 * EMU_PER_PX
        self.default_row_emu = default_h * EMU_PER_PT
        self.col_emu: dict[int, float] = {}
        for c in root.findall("m:cols/m:col", NS):
            w = 0 if c.get("hidden") in ("1", "true") else self._col_width_emu(float(c.get("width", 0)))
            for i in range(int(c.get("min")) - 1, int(c.get("max"))):
                self.col_emu[i] = w
        self.row_emu: dict[int, float] = {}
        for r in root.findall("m:sheetData/m:row", NS):
            idx = int(r.get("r")) - 1
            if r.get("hidden") in ("1", "true"):
                self.row_emu[idx] = 0
            elif r.get("ht"):
                self.row_emu[idx] = float(r.get("ht")) * EMU_PER_PT

    def _col_width_emu(self, width_chars: float) -> float:
        px = int(((256 * width_chars + int(128 / self.mdw)) / 256) * self.mdw)
        return px * EMU_PER_PX

    def x(self, col: int, off: int) -> float:
        return sum(self.col_emu.get(i, self.default_col_emu) for i in range(col)) + off

    def y(self, row: int, off: int) -> float:
        return sum(self.row_emu.get(i, self.default_row_emu) for i in range(row)) + off


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float
    exact: bool  # True when taken from an explicit <a:xfrm>, False when computed from cell anchors


def workbook_max_digit_width(z: zipfile.ZipFile) -> int:
    """Max digit width (px) of the workbook's default font (the first <font> in styles.xml)."""
    try:
        font = etree.fromstring(z.read("xl/styles.xml")).find("m:fonts/m:font/m:name", NS)
    except KeyError:
        return DEFAULT_MAX_DIGIT_WIDTH_PX
    name = font.get("val") if font is not None else ""
    return MAX_DIGIT_WIDTH_PX.get(name, DEFAULT_MAX_DIGIT_WIDTH_PX)


def anchor_xfrm(anchor) -> Box | None:
    """The explicit absolute position stored in the shape's <a:xfrm>, if any."""
    xfrm = anchor.find(".//xdr:spPr/a:xfrm", NS)
    if xfrm is None or xfrm.find("a:off", NS) is None or xfrm.find("a:ext", NS) is None:
        return None
    off, ext = xfrm.find("a:off", NS), xfrm.find("a:ext", NS)
    return Box(int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy")), True)


def anchor_cells(anchor, geom: SheetGeometry) -> Box:
    """Absolute position computed from the anchor's cell references (the authoritative placement)."""
    def pt(el):
        return (int(el.findtext("xdr:col", namespaces=NS)), int(el.findtext("xdr:colOff", namespaces=NS)),
                int(el.findtext("xdr:row", namespaces=NS)), int(el.findtext("xdr:rowOff", namespaces=NS)))

    kind = etree.QName(anchor).localname
    if kind == "absoluteAnchor":
        pos, ext = anchor.find("xdr:pos", NS), anchor.find("xdr:ext", NS)
        return Box(int(pos.get("x")), int(pos.get("y")), int(ext.get("cx")), int(ext.get("cy")), True)
    c, co, r, ro = pt(anchor.find("xdr:from", NS))
    x0, y0 = geom.x(c, co), geom.y(r, ro)
    if kind == "oneCellAnchor":
        ext = anchor.find("xdr:ext", NS)
        return Box(x0, y0, int(ext.get("cx")), int(ext.get("cy")), False)
    c, co, r, ro = pt(anchor.find("xdr:to", NS))
    return Box(x0, y0, geom.x(c, co) - x0, geom.y(r, ro) - y0, False)


def drawing_boxes(anchors: list, geom: SheetGeometry) -> list[Box]:
    """Positions for every anchor in one drawing, in a single consistent coordinate system.

    Excel writes an absolute <a:xfrm> on every object, and it is exact. Files re-saved by
    other tools (here: Yano, Takagi paternal) drop it from pictures but leave stale values
    on text boxes, so mixing the two would misplace boxes. Use xfrm only when every object
    in the drawing has one; otherwise compute everything from the cell anchors.
    """
    xfrms = [anchor_xfrm(a) for a in anchors]
    if all(x is not None for x in xfrms):
        return xfrms
    return [anchor_cells(a, geom) for a in anchors]


def shape_text(sp) -> str:
    paras = ["".join(t.text or "" for t in p.findall(".//a:t", NS)) for p in sp.findall(".//a:p", NS)]
    return "\n".join(p for p in paras).strip()


# ---------------------------------------------------------------------------
# Cell-table parsing
# ---------------------------------------------------------------------------

def fmt_cell_date(value: dt.datetime, number_format: str) -> str:
    """Render a date cell the way Excel displays it in these workbooks."""
    if "mmmm" in number_format:
        return f"{value:%B} {value.day}, {value.year}"
    return f"{value:%b} {value.day}, {value.year}"


def parse_date_text(text: str) -> str | None:
    m = DATE_RE.search(text or "")
    if not m:
        return None
    mon, day, year = MONTHS[m.group(1)[:3].lower()], int(m.group(2)), int(m.group(3))
    try:
        return dt.date(year, mon, day).isoformat()
    except ValueError:
        return None


def cell_text(cell) -> str | None:
    v = cell.value
    if v is None:
        return None
    if isinstance(v, (dt.datetime, dt.date)):
        return fmt_cell_date(v, cell.number_format or "")
    return str(v).strip()


def parse_koseki_table(ws) -> dict:
    """Extract title / address / head / person rows from a koseki sheet."""
    title = address = head = None
    header_row = None
    for row in ws.iter_rows(min_row=1, max_row=10):
        a = cell_text(row[0]) if row else None
        if not a:
            continue
        if a.startswith("Koseki"):
            title = a
        elif a == "Address":
            address = cell_text(row[1])
        elif a.startswith("Head:"):
            head = a.split(":", 1)[1].strip()
        elif a == "Name":
            header_row = row[0].row
            break
    if header_row is None:
        raise ValueError(f"no 'Name' header row in sheet {ws.title!r}")

    people = []
    for row in ws.iter_rows(min_row=header_row + 1, max_col=4):
        name_c, birth_c, rel_c, story_c = (list(row) + [None] * 4)[:4]
        name_raw = cell_text(name_c) if name_c is not None else None
        if not name_raw:
            if any(c is not None and c.value is not None for c in row):
                people.append({"row": row[0].row, "name": None, "unnamed_row": True,
                               "birth": cell_text(birth_c), "relationship": cell_text(rel_c),
                               "life_story": cell_text(story_c)})
            continue
        birth_text = cell_text(birth_c) if birth_c is not None else None
        birth_iso = None
        if birth_c is not None and isinstance(birth_c.value, (dt.datetime, dt.date)):
            birth_iso = birth_c.value.date().isoformat() if isinstance(birth_c.value, dt.datetime) else birth_c.value.isoformat()
        elif birth_text:
            birth_iso = parse_date_text(birth_text)
        rel = cell_text(rel_c) if rel_c is not None else None
        story = cell_text(story_c) if story_c is not None else None
        fs_ids = sorted(set(FAMILYSEARCH_ID_RE.findall(" ".join(x for x in (name_raw, rel, story) if x))))
        name = FAMILYSEARCH_ID_RE.sub("", name_raw.splitlines()[0]).strip()
        people.append({
            "row": name_c.row,
            "name": name,
            **({"name_raw": name_raw} if name_raw != name else {}),
            "birth": {"text": birth_text, "iso": birth_iso},
            "relationship": rel,
            "life_story": story,
            "familysearch_ids": fs_ids,
        })
    return {"title": title, "address": address, "head_of_household": head, "people": people}


def parse_other_table(ws) -> dict:
    """Generic dump of a non-koseki sheet (land registry): every non-empty cell."""
    rows = []
    for row in ws.iter_rows():
        vals = {c.coordinate: cell_text(c) for c in row if c.value is not None}
        if vals:
            rows.append(vals)
    return {"cells": rows}


# ---------------------------------------------------------------------------
# Sheet / page model
# ---------------------------------------------------------------------------

@dataclass
class PicInfo:
    part: str          # zip path of the media file
    box: Box
    name: str


@dataclass
class LabelInfo:
    text: str
    box: Box


@dataclass
class Page:
    source_file: str
    source_key: str
    sheet: str
    sheet_index: int
    page_id: str
    register_id: str
    kind: str                   # "koseki" | "other"
    pics: list[PicInfo] = field(default_factory=list)
    labels: list[LabelInfo] = field(default_factory=list)
    table: dict = field(default_factory=dict)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")


def ids_for(source_key: str, sheet: str) -> tuple[str, str]:
    """('takagi-paternal', 'Takagi Kiyota 1-2') -> ('takagi-paternal_kiyota_1-2', 'takagi-paternal_kiyota_1')."""
    family = source_key.split("-")[0]
    words = sheet.split()
    if words and words[0].lower() == family:
        words = words[1:]
    page_num = words[-1] if words and re.fullmatch(r"[\d-]+", words[-1]) else ""
    head = slug(" ".join(words[:-1] if page_num else words))
    page_id = f"{source_key}_{head}" + (f"_{page_num}" if page_num else "")
    register = f"{source_key}_{head}_{page_num.split('-')[0]}" if "-" in page_num else f"{source_key}_{head}_1"
    return page_id, register


def load_workbook_pages(path: Path, source_key: str) -> tuple[list[Page], zipfile.ZipFile]:
    z = zipfile.ZipFile(path)
    wb_xml = etree.fromstring(z.read("xl/workbook.xml"))
    wb_rels = read_rels(z, "xl/workbook.xml")
    wb_cells = openpyxl.load_workbook(path, data_only=True)
    mdw = workbook_max_digit_width(z)
    pages = []
    for idx, sh in enumerate(wb_xml.find("m:sheets", NS)):
        name = sh.get("name")
        sheet_part = wb_rels[sh.get(R_ID)][1]
        geom = SheetGeometry(z.read(sheet_part), mdw)
        kind = "other" if OTHER_SHEET_RE.search(name) else "koseki"
        page_id, register = ids_for(source_key, name)
        page = Page(path.name, source_key, name, idx, page_id, register, kind)
        for _, (rtype, target) in read_rels(z, sheet_part).items():
            if rtype != "drawing":
                continue
            d_rels = read_rels(z, target)
            anchors = [a for a in etree.fromstring(z.read(target)) if isinstance(a.tag, str)]
            for anchor, box in zip(anchors, drawing_boxes(anchors, geom)):
                pic = anchor.find("xdr:pic", NS)
                sp = anchor.find("xdr:sp", NS)
                if pic is not None:
                    embed = pic.find(".//a:blip", NS).get(R_EMBED)
                    page.pics.append(PicInfo(d_rels[embed][1], box, pic.find(".//xdr:cNvPr", NS).get("name")))
                elif sp is not None:
                    text = shape_text(sp)
                    if text:
                        page.labels.append(LabelInfo(text, box))
        ws = wb_cells[name]
        page.table = parse_koseki_table(ws) if kind == "koseki" else parse_other_table(ws)
        pages.append(page)
    return pages, z


# ---------------------------------------------------------------------------
# Label -> image pixel coordinates
# ---------------------------------------------------------------------------

def overlap(a: Box, b: Box) -> float:
    w = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
    h = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
    return max(w, 0) * max(h, 0)


def label_on_image(label: LabelInfo, pic: PicInfo, img_size: tuple[int, int]) -> dict:
    iw, ih = img_size
    sx, sy = iw / pic.box.w, ih / pic.box.h
    x0 = (label.box.x - pic.box.x) * sx
    y0 = (label.box.y - pic.box.y) * sy
    x1, y1 = x0 + label.box.w * sx, y0 + label.box.h * sy
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if 0 <= cx <= iw and 0 <= cy <= ih:
        placement = "on_image"
    elif 0 <= cx <= iw and cy > ih:
        placement = "below_image"   # label strip under the scan, aligned with the person's column
    else:
        placement = "outside_image"
    return {
        "bbox_px": [round(x0), round(y0), round(x1), round(y1)],
        "bbox_norm": [round(x0 / iw, 4), round(y0 / ih, 4), round(x1 / iw, 4), round(y1 / ih, 4)],
        "placement": placement,
    }


# ---------------------------------------------------------------------------
# QA checks on the ground truth (report only; nothing is altered)
# ---------------------------------------------------------------------------

def norm_name(s: str) -> str:
    return re.sub(r"[^a-z ]", "", (s or "").lower()).strip()


def qa_page(page: Page, record: dict) -> list[str]:
    issues = []
    if page.kind != "koseki":
        return issues
    t = page.table
    m = re.search(r"Page\s+([\d-]+)", t.get("title") or "")
    sheet_num = page.sheet.split()[-1]
    if not t.get("title"):
        issues.append("Missing title cell (A1).")
    elif m and m.group(1) != sheet_num:
        issues.append(f"Title says page {m.group(1)!r} but sheet is {page.sheet!r}.")

    table_names = [p["name"] for p in t["people"] if p.get("name")]
    label_names = [l["text"] for l in record.get("name_labels", [])]
    tn, ln = Counter(map(norm_name, table_names)), Counter(map(norm_name, label_names))
    for n in sorted(set(ln) - set(tn)):
        orig = next(l for l in label_names if norm_name(l) == n)
        issues.append(f"Name box {orig!r} on the image has no matching row in the table.")
    for n in sorted(set(tn) - set(ln)):
        orig = next(x for x in table_names if norm_name(x) == n)
        issues.append(f"Table row {orig!r} has no name box on the image.")
    for lbl in record.get("name_labels", []):
        if lbl["placement"] == "outside_image":
            issues.append(f"Name box {lbl['text']!r} is not over or directly below the scan.")
    for n in sorted(set(ln) & set(tn)):
        if ln[n] != tn[n]:
            orig = next(l for l in label_names if norm_name(l) == n)
            issues.append(f"{orig!r} has {ln[n]} name box(es) on the image but {tn[n]} row(s) in the table.")

    for p in t["people"]:
        if p.get("unnamed_row"):
            issues.append(f"Row {p['row']} has data but no name.")
            continue
        who = p["name"]
        b = p["birth"]
        if b["text"] and not b["iso"]:
            issues.append(f"{who}: birth date {b['text']!r} could not be parsed.")
        if not b["text"]:
            issues.append(f"{who}: no birth date.")
        story = p.get("life_story") or ""
        if re.search(r"\b\d{1,2},\s*\d{1,2},\s*\d{4}", story):
            issues.append(f"{who}: malformed date in life story: {story!r}.")
        own = norm_name(who)
        for mm in re.finditer(r"[Mm]arried with ([A-Z][a-z]+ [A-Z][a-z]+)", story):
            if norm_name(mm.group(1)) == own:
                issues.append(f"{who}: life story says they married themselves: {story!r}.")
        if b["iso"]:
            by = int(b["iso"][:4])
            for dm in DATE_RE.finditer(story):
                d = parse_date_text(dm.group(0))
                if d and d < b["iso"]:
                    issues.append(f"{who}: life-story event dated {dm.group(0)!r} is before birth ({b['text']}).")
    return issues


# ---------------------------------------------------------------------------
# Main build
# ---------------------------------------------------------------------------

def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build(src: Path, out: Path, overlays: Path | None) -> None:
    # Remove only what this script generates; hand-written files such as dataset/README.md stay.
    out.mkdir(parents=True, exist_ok=True)
    for name in GENERATED:
        target = out / name
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()

    all_pages: list[tuple[Page, zipfile.ZipFile]] = []
    for fname, key in SOURCES.items():
        p = src / fname
        if not p.exists():
            raise SystemExit(f"missing source workbook: {p}")
        pages, z = load_workbook_pages(p, key)
        all_pages += [(pg, z) for pg in pages]
    unknown = sorted(f.name for f in src.glob("*.xlsx") if f.name not in SOURCES and not f.name.startswith("~$"))
    if unknown:
        print(f"WARNING: ignoring workbooks not listed in SOURCES: {unknown}")

    # How many sheets use each (workbook, media) pair -> flag pictures pasted onto several sheets.
    media_use = Counter((pg.source_file, pic.part) for pg, _ in all_pages for pic in pg.pics)
    hash_use: dict[str, list[str]] = defaultdict(list)

    known_registers = {pg.register_id for pg, _ in all_pages if pg.kind == "koseki"}
    missing = TEST_REGISTERS - known_registers
    if missing:
        raise SystemExit(f"TEST_REGISTERS not found in data: {sorted(missing)}")

    manifest_rows, people_rows, qa = [], [], {}
    for page, z in all_pages:
        split = "other" if page.kind == "other" else ("test" if page.register_id in TEST_REGISTERS else "train")
        base = out / split if split != "other" else out / "other"
        img_dir, tr_dir = base / "images", base / "translations"
        img_dir.mkdir(parents=True, exist_ok=True)
        tr_dir.mkdir(parents=True, exist_ok=True)

        # Primary picture = largest on the sheet; the rest are supplementary, in reading order.
        pics = sorted(page.pics, key=lambda p: -(p.box.w * p.box.h))
        pics = pics[:1] + sorted(pics[1:], key=lambda p: (p.box.y, p.box.x))
        images, pic_sizes = [], {}
        for i, pic in enumerate(pics):
            data = z.read(pic.part)
            ext = posixpath.splitext(pic.part)[1].lower()
            fname = f"{page.page_id}{ext}" if i == 0 else f"{page.page_id}__{i + 1}{ext}"
            (img_dir / fname).write_bytes(data)
            with Image.open(img_dir / fname) as im:
                size = im.size
            pic_sizes[id(pic)] = size
            h = sha256(data)
            hash_use[h].append(page.page_id)
            images.append({
                "file": f"images/{fname}",
                "role": "primary" if i == 0 else "supplementary",
                "width": size[0], "height": size[1],
                "sha256": h,
                "source_media": pic.part,
                "also_on_other_sheets": media_use[(page.source_file, pic.part)] > 1,
            })

        name_labels = []
        for lbl in page.labels:
            if not pics:
                break
            target = max(pics, key=lambda p: overlap(lbl.box, p.box))
            img_idx = pics.index(target)
            name_labels.append({
                "text": lbl.text,
                "image": images[img_idx]["file"],
                **label_on_image(lbl, target, pic_sizes[id(target)]),
                "position_source": "exact" if (lbl.box.exact and target.box.exact) else "computed_from_cell_anchor",
            })

        record = {
            "page_id": page.page_id,
            "register_id": page.register_id,
            "split": split,
            "kind": page.kind,
            "script": None if page.kind == "other" else ("typed" if page.page_id in TYPED_PAGES else "handwritten"),
            "source": {"workbook": page.source_file, "sheet": page.sheet, "sheet_index": page.sheet_index},
            "images": images,
            **page.table,
        }
        if page.kind == "koseki":
            record["name_labels"] = name_labels
        (tr_dir / f"{page.page_id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")

        if page.kind == "koseki":
            qa[page.page_id] = qa_page(page, record)
            for p in record["people"]:
                if not p.get("name"):
                    continue
                people_rows.append({
                    "page_id": page.page_id, "register_id": page.register_id, "split": split,
                    "row": p["row"], "name": p["name"],
                    "birth_text": p["birth"]["text"], "birth_iso": p["birth"]["iso"],
                    "relationship": p["relationship"], "life_story": p["life_story"],
                    "familysearch_ids": " ".join(p["familysearch_ids"]),
                })
        manifest_rows.append({
            "page_id": page.page_id, "register_id": page.register_id, "split": split, "kind": page.kind,
            "script": record["script"] or "",
            "family": page.source_key, "source_workbook": page.source_file, "sheet": page.sheet,
            "title": page.table.get("title") or "", "head_of_household": page.table.get("head_of_household") or "",
            "primary_image": f"{split}/{images[0]['file']}" if images else "",
            "n_images": len(images), "n_people": len(page.table.get("people", [])),
            "n_name_labels": len(name_labels) if page.kind == "koseki" else 0,
            "translation": f"{split}/translations/{page.page_id}.json",
        })

        if overlays is not None and pics:
            overlays.mkdir(parents=True, exist_ok=True)
            with Image.open(img_dir / Path(images[0]["file"]).name) as im:
                im = im.convert("RGB")
                d = ImageDraw.Draw(im)
                for nl in name_labels:
                    if nl["image"] == images[0]["file"]:
                        d.rectangle(nl["bbox_px"], outline=(255, 0, 0), width=3)
                        d.text((nl["bbox_px"][0] + 4, nl["bbox_px"][1] + 4), nl["text"], fill=(255, 0, 0))
                im.save(overlays / f"{page.page_id}.jpg", quality=85)

    # Guard: no scan may sit on both sides of the split.
    split_of = {r["page_id"]: r["split"] for r in manifest_rows}
    for h, ps in hash_use.items():
        if {"train", "test"} <= {split_of[p] for p in ps}:
            raise SystemExit(f"image {h[:12]} is in both train and test: {ps}")

    # Indexes
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(manifest_rows[0]))
        w.writeheader()
        w.writerows(manifest_rows)
    with open(out / "people.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(people_rows[0]))
        w.writeheader()
        w.writerows(people_rows)

    # Cross-page QA: same name, conflicting birth dates.
    by_name = defaultdict(set)
    for r in people_rows:
        if r["birth_iso"]:
            by_name[norm_name(r["name"])].add((r["birth_iso"], r["page_id"]))
    conflicts = {n: v for n, v in by_name.items() if len({d for d, _ in v}) > 1}
    shared = {h: ps for h, ps in hash_use.items() if len(ps) > 1}

    for pid, msgs in qa_divorce_without_marriage(people_rows).items():
        qa[pid].extend(msgs)
    write_qa_report(out, qa, conflicts, shared, people_rows)
    split_counts = Counter(r["split"] for r in manifest_rows)
    print(f"pages: {dict(split_counts)}  people rows: {len(people_rows)}  "
          f"QA issues: {sum(map(len, qa.values()))}  -> {out}")


EVENT_RE = re.compile(
    r"\b(Married|Divo\w*ced)\s+with\s+([A-Z][a-z]+)[^.]*?\bon\s+"
    r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}\s*,\s*\d{4})")


def qa_divorce_without_marriage(people_rows: list) -> dict[str, list[str]]:
    """Divorces with no earlier marriage to the same spouse anywhere in the data, for the same
    person (same name + birth date) -- usually a mistyped date."""
    events = defaultdict(list)  # (name, birth) -> [(kind, spouse first name, iso date, page_id)]
    for r in people_rows:
        for m in EVENT_RE.finditer(r["life_story"] or ""):
            kind = "married" if m.group(1) == "Married" else "divorced"
            events[(norm_name(r["name"]), r["birth_iso"])].append(
                (kind, m.group(2).lower(), parse_date_text(m.group(3)), r["page_id"]))
    out = defaultdict(list)
    for (name, _), evs in events.items():
        for kind, spouse, date, pid in evs:
            if kind != "divorced" or not date:
                continue
            marriages = [d for k, sp, d, _ in evs if k == "married" and sp == spouse and d]
            if marriages and not any(d <= date for d in marriages):
                msg = (f"{name.title()}: divorce from {spouse.title()} on {date} precedes every recorded "
                       f"marriage to them ({', '.join(sorted(set(marriages)))}).")
                if msg not in out[pid]:
                    out[pid].append(msg)
    return out


def write_qa_report(out: Path, qa: dict, conflicts: dict, shared: dict, people_rows: list) -> None:
    spell = Counter(w for r in people_rows for w in re.findall(r"\b(Divoced|squqre|Hatusmi)\b",
                                                               " ".join(str(v) for v in r.values())))
    lines = [
        "# Ground-truth QA report",
        "",
        "Generated by `scripts/build_dataset.py`. These are possible errors in the **human translations**",
        "(the ground truth). Nothing was changed: the dataset reproduces the workbooks as-is. Review each",
        "item against the scan; fix it in the source workbook and re-run the build, or leave it as known noise.",
        "",
        f"Total page-level items: **{sum(map(len, qa.values()))}** across "
        f"**{sum(1 for v in qa.values() if v)}** of {len(qa)} koseki pages.",
        "",
        "## Per-page issues",
        "",
    ]
    for pid in sorted(qa):
        if qa[pid]:
            lines.append(f"### `{pid}`")
            lines += [f"- {i}" for i in qa[pid]]
            lines.append("")
    lines += ["## Same name, different birth dates across pages", "",
              "Either two different people share a name, or one of the dates is wrong.", ""]
    for n, v in sorted(conflicts.items()):
        lines.append(f"- **{n.title()}**: " + "; ".join(f"{d} (`{p}`)" for d, p in sorted(v)))
    lines += ["", "## Images reused on several sheets", ""]
    for h, ps in shared.items():
        lines.append(f"- `{h[:12]}…` appears on: " + ", ".join(f"`{p}`" for p in ps))
    if spell:
        lines += ["", "## Recurring spellings", ""]
        lines += [f"- `{w}` ×{c}" for w, c in spell.most_common()]
    (out / "QA_REPORT.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=root, help="directory holding the source .xlsx files")
    ap.add_argument("--out", type=Path, default=root / "dataset", help="output directory (generated files are replaced)")
    ap.add_argument("--overlays", type=Path, default=None,
                    help="optional directory for QA renders of the name boxes drawn on each scan")
    a = ap.parse_args()
    build(a.src, a.out, a.overlays)


if __name__ == "__main__":
    main()
