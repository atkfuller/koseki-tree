#!/usr/bin/env python3
"""Run one OCR engine over preprocessed page images and cache normalised results.

Runs inside the engine's own venv (.venvs/<engine>), so it imports nothing from koseki/.

    .venvs/paddle/bin/python   scripts/ocr/run_engine.py paddle   decolor_x2 [page_id ...]
    .venvs/yomitoku/bin/python scripts/ocr/run_engine.py yomitoku decolor_x2 [page_id ...]
    .venvs/ndl/bin/python      scripts/ocr/run_engine.py ndl      decolor_x2 [page_id ...]

Output: cache/ocr/<engine>/<variant>/<page_id>.json
  {"engine", "variant", "image": [w, h], "seconds",
   "lines": [{"text", "score", "box": [x0, y0, x1, y1], "vertical": bool}]}
Box coordinates are in the variant image's pixels. Existing outputs are skipped.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("KOSEKI_HOME") or ROOT).resolve()  # a family's workspace, as in koseki.preprocess
IMAGES = DATA / "cache" / "images"
OUT = DATA / "cache" / "ocr"
NDL_SRC = ROOT / ".venvs" / "ndlocr-lite-src" / "src"


def box_of(points) -> list[float]:
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    return [min(xs), min(ys), max(xs), max(ys)]


def line(text, score, box) -> dict:
    w, h = box[2] - box[0], box[3] - box[1]
    return {"text": text, "score": round(float(score), 4), "box": [round(v, 1) for v in box],
            "vertical": bool(h > 1.5 * w)}


class Paddle:
    def __init__(self):
        from paddleocr import PaddleOCR
        # Mobile models + no MKLDNN: the server models crash (bus error) on an 8 GB M1.
        self.ocr = PaddleOCR(lang="japan", use_doc_orientation_classify=False, use_doc_unwarping=False,
                             use_textline_orientation=True, device="cpu", enable_mkldnn=False,
                             text_detection_model_name="PP-OCRv5_mobile_det",
                             text_recognition_model_name="PP-OCRv5_mobile_rec")

    def __call__(self, path: Path) -> list[dict]:
        out = []
        for r in self.ocr.predict(str(path), text_det_box_thresh=0.5):
            for t, s, poly in zip(r["rec_texts"], r["rec_scores"], r["rec_polys"]):
                if t.strip():
                    out.append(line(t, s, box_of(poly)))
        return out


class Yomitoku:
    def __init__(self):
        from yomitoku import OCR
        self.ocr = OCR(device="cpu", visualize=False)

    def __call__(self, path: Path) -> list[dict]:
        import cv2
        img = cv2.imread(str(path))
        res, _ = self.ocr(img)
        out = []
        for w in res.words:
            if w.content.strip():
                out.append(line(w.content, w.rec_score, box_of(w.points)))
        return out


class Ndl:
    """ndlocr-lite via its CLI, on full-height vertical strips.

    Its detector takes a fixed 1024x1024 input: a whole koseki spread shrinks until it finds
    one page-sized box of garbage. Full-height strips keep vertical lines intact
    (docs/ocr-baseline.md §2: square tiles split lines). Each line in an overlap is kept from
    the strip in which it lies furthest from the edge.
    """
    STRIP_W = 640
    OVERLAP = 160

    def __call__(self, path: Path) -> list[dict]:
        from PIL import Image
        im = Image.open(path)
        W, H = im.size
        starts, x = [], 0
        while True:
            starts.append(x)
            if x + self.STRIP_W >= W:
                break
            x += self.STRIP_W - self.OVERLAP
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "in").mkdir()
            (td / "out").mkdir()
            for k, x0 in enumerate(starts):
                im.crop((x0, 0, min(W, x0 + self.STRIP_W), H)).save(td / "in" / f"s{k:02d}.png")
            cmd = [sys.executable, str(NDL_SRC / "ocr.py"), "--sourcedir", str(td / "in"), "--output", str(td / "out"),
                   "--json-only"]
            subprocess.run(cmd, cwd=NDL_SRC, check=True, capture_output=True)
            out = []
            for k, x0 in enumerate(starts):
                js = td / "out" / f"s{k:02d}.json"
                if not js.exists():
                    continue
                x1 = min(W, x0 + self.STRIP_W)
                lo = x0 + (self.OVERLAP / 2 if k > 0 else 0)
                hi = x1 - (self.OVERLAP / 2 if k < len(starts) - 1 else 0)
                for item in self._items(json.loads(js.read_text())):
                    pts = item["boundingBox"]
                    b = box_of(pts)
                    b = [b[0] + x0, b[1], b[2] + x0, b[3]]
                    if b[2] - b[0] > 0.9 * (x1 - x0) and b[3] - b[1] > 0.9 * H:
                        continue  # page-sized "region" box, not a text line
                    xc = (b[0] + b[2]) / 2
                    if lo <= xc < hi and str(item["text"]).strip():
                        out.append(line(item["text"], item.get("confidence", 0.0), b))
            return out

    @staticmethod
    def _items(o):
        if isinstance(o, dict):
            if "text" in o and "boundingBox" in o and o.get("isTextline", "true") == "true":
                yield o
            for v in o.values():
                yield from Ndl._items(v)
        elif isinstance(o, list):
            for v in o:
                yield from Ndl._items(v)


ENGINES = {"paddle": Paddle, "yomitoku": Yomitoku, "ndl": Ndl}


def main(argv: list[str]) -> int:
    engine_name, variant, *page_ids = argv
    src_dir = IMAGES / variant
    paths = [src_dir / f"{p}.png" for p in page_ids] if page_ids else sorted(src_dir.glob("*.png"))
    out_dir = OUT / engine_name / variant
    out_dir.mkdir(parents=True, exist_ok=True)
    todo = [p for p in paths if not (out_dir / f"{p.stem}.json").exists()]
    print(f"{engine_name}/{variant}: {len(todo)} to run, {len(paths) - len(todo)} cached", flush=True)
    if not todo:
        return 0
    engine = ENGINES[engine_name]()
    from PIL import Image
    for p in todo:
        t0 = time.time()
        try:
            lines = engine(p)
        except Exception as e:  # keep going; record the failure
            print(f"  FAIL {p.stem}: {e!r}", flush=True)
            continue
        with Image.open(p) as im:
            size = list(im.size)
        rec = {"engine": engine_name, "variant": variant, "image": size, "seconds": round(time.time() - t0, 1),
               "lines": lines}
        (out_dir / f"{p.stem}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1))
        print(f"  {p.stem}: {len(lines)} lines, {rec['seconds']}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
