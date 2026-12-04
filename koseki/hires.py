"""Match the high-resolution originals (koseki-pictures/*.pdf) to dataset pages.

    python -m koseki.hires match     # writes cache/hires/match.json
    python -m koseki.hires build     # writes cache/hires/pages/<page_id>.png (the matched original,
                                     # cropped to the region the workbook image shows)

The workbook images are ~1100 px wide; the PDF scans (Adobe Scan, ~200 ppi) are ~2400 px.
Page order in the PDFs is not assumed: each dataset image is matched to a PDF page by ORB
features + RANSAC homography (inlier count), within the same family. The homography maps
workbook-image pixels to original pixels, so the crop and any rotation are recovered too.
Extract the PDF images first with `pdfimages -j <pdf> cache/hires/raw/<family>/p`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

from koseki.preprocess import DATA, DATASET, ROOT, pages

RAW = DATA / "cache" / "hires" / "raw"
OUT = DATA / "cache" / "hires"
FAMILY_DIR = {"kaneko": "kaneko", "tagomori": "tagomori", "takagi-maternal": "takagi",
              "takagi-paternal": "takagi", "yano": "yano"}
MIN_CONFIDENT = 500


def _gray(path: Path, max_side: int) -> tuple[np.ndarray, float]:
    im = cv2.imread(str(path))
    im = im.max(axis=2)  # decolour: drop the cyan security paper
    s = max_side / max(im.shape)
    return cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), s


def _features(img):
    orb = cv2.ORB_create(nfeatures=4000)
    return orb.detectAndCompute(img, None)


def match() -> dict:
    orig_cache = {}
    for fam in set(FAMILY_DIR.values()):
        for p in sorted((RAW / fam).glob("*.jpg")):
            g, s = _gray(p, 1400)
            orig_cache[str(p)] = (g, s, _features(g))
    bf = cv2.BFMatcher(cv2.NORM_HAMMING)
    result = {}
    for r in pages():
        fam = FAMILY_DIR[r["family"]]
        src = DATASET / r["primary_image"]
        g, s_src = _gray(src, 1400)
        kp1, d1 = _features(g)
        scored = []
        for path, (g2, s2, (kp2, d2)) in orig_cache.items():
            if f"/{fam}/" not in path or d1 is None or d2 is None:
                continue
            ms = [m for m, n in (x for x in bf.knnMatch(d1, d2, k=2) if len(x) == 2) if m.distance < 0.75 * n.distance]
            if len(ms) < 8:
                scored.append((0, path, None))
                continue
            a = np.float32([kp1[m.queryIdx].pt for m in ms]) / s_src
            b = np.float32([kp2[m.trainIdx].pt for m in ms]) / s2
            H, mask = cv2.findHomography(a, b, cv2.RANSAC, 6.0)
            scored.append((int(mask.sum()) if mask is not None else 0, path, H))
        scored.sort(key=lambda t: -t[0])
        best, second = scored[0], (scored[1] if len(scored) > 1 else (0, None, None))
        result[r["page_id"]] = {
            "original": best[1], "inliers": best[0], "runner_up_inliers": second[0],
            "homography": best[2].tolist() if best[2] is not None else None,
            # Strong absolute match, clearly ahead of the runner-up (the runner-up can be the
            # facing half of the same spread, hence 2x rather than a larger margin).
            "confident": best[0] >= MIN_CONFIDENT and best[0] >= 2 * max(second[0], 1),
        }
        print(f"{r['page_id']:34s} -> {Path(best[1]).parent.name}/{Path(best[1]).name}  "
              f"inliers {best[0]:4d} (next {second[0]})", flush=True)
    (OUT / "match.json").write_text(json.dumps(result, indent=1))
    return result


def build() -> None:
    """Warp-free crop: the original's region covering the workbook image, upright, at native resolution."""
    m = json.loads((OUT / "match.json").read_text())
    (OUT / "pages").mkdir(parents=True, exist_ok=True)
    for r in pages():
        info = m[r["page_id"]]
        if not info["confident"]:
            continue  # no original for this page (e.g. the Takagi maternal pages): keep the workbook image
        src = cv2.imread(str(DATASET / r["primary_image"]))
        h, w = src.shape[:2]
        H = np.array(info["homography"])
        corners = cv2.perspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]).reshape(-1, 1, 2), H)
        orig = cv2.imread(info["original"])
        # Resample the original onto the workbook image's frame at the original's scale, so the
        # layout (and every coordinate convention downstream) matches the dataset page, just sharper.
        scale = float(np.mean([np.linalg.norm(corners[1] - corners[0]) / w, np.linalg.norm(corners[3] - corners[0]) / h]))
        S = np.diag([scale, scale, 1.0])
        Hs = H @ np.linalg.inv(S)  # output pixel (scaled frame) -> original pixel
        out = cv2.warpPerspective(orig, np.linalg.inv(Hs), (int(round(w * scale)), int(round(h * scale))),
                                  flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        cv2.imwrite(str(OUT / "pages" / f"{r['page_id']}.png"), out)
        info["scale_vs_workbook"] = round(scale, 3)
    (OUT / "match.json").write_text(json.dumps(m, indent=1))
    print(f"built {sum(v['confident'] for v in m.values())} of {len(m)} pages -> {OUT / 'pages'}")


if __name__ == "__main__":
    {"match": match, "build": build}[sys.argv[1]]()
