"""Blind adjudication of a run's misses: which reading does the scan support?

    python -m koseki.blind_check collect <run_dir> <out_dir>
    python -m koseki.blind_check tally <out_dir>

For every field the run got wrong, `collect` writes two candidate statements per field, A and
B, in a hash-determined order: one is the translator's (ground truth), one is the pipeline's
prediction. The checker is not told which is which, so it is not anchored on either. The
answer key (which letter is the translator's) goes to <out_dir>/key/, which the checker never
reads. `tally` joins the verdicts with the key:

  translator   the scan supports the translator: a genuine pipeline misread
  pipeline     the scan supports the pipeline: the answer key is likely wrong here
  neither / unclear

Diagnostic only: it estimates how much of the gap to 100% is label error. It never feeds
back into the pipeline.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from koseki.preprocess import ROOT
from koseki.score import NameJudge, score_page

ORD = {1: "1st", 2: "2nd", 3: "3rd"}


def _order(v: str | None) -> str:
    if not v:
        return "not stated"
    o, sx = (v.split() + ["", ""])[:2]
    kind = {"M": "son", "F": "daughter"}.get(sx, "child")
    if o in ("None", ""):
        return f"{kind}, birth order not stated"
    n = int(o)
    return f"{ORD.get(n, f'{n}th')} {kind}"


def _parents(v: str | None) -> str:
    parts = [x.strip() for x in (v or "").split("&")]
    parts = [None if x in ("", "None") else x for x in parts] + [None, None]
    f, m = parts[0], parts[1]
    return f"father {f or 'not stated'}, mother {m or 'not stated'}"


def render(field: str, value, side: str) -> str:
    if field == "name":
        return re.sub(r"\s*\(.*?\)", "", str(value or "no name read"))
    if field == "birth":
        return f"born {value or '(no date read)'}"
    if field == "rel_order":
        return _order(value)
    if field == "rel_parents":
        return _parents(value)
    if field.startswith("event:"):
        typ = field.split(":", 1)[1]
        if side == "truth":
            return f"{typ} on {str(value).split()[-1]}"
        if not value:
            return f"no {typ} recorded for this person on this page"
        return f"{typ} on " + " / ".join(value)
    return str(value)


def collect(run_dir: Path, out_dir: Path) -> None:
    (out_dir / "key").mkdir(parents=True, exist_ok=True)
    judge = NameJudge()
    counts = {}
    for f in sorted((run_dir / "pred").glob("*.json")):
        pred = json.loads(f.read_text())
        people = [p for p in pred.get("people", []) if isinstance(p, dict)]
        pg = score_page(f.stem, pred, judge)
        items, key = [], []
        for pp in pg["people"]:
            p = people[pp["pred_index"]] if pp["pred_index"] is not None else {}
            disputed = {x["field"] for x in pp["fields"] if not x["ok"]}
            for fld in pp["fields"]:
                if fld["ok"]:
                    continue
                t, q = render(fld["field"], fld["truth"], "truth"), render(fld["field"], fld["pred"], "pred")
                if t == q:
                    continue
                truth_first = hashlib.sha1(f"{f.stem}{pp['row']}{fld['field']}".encode()).digest()[0] % 2 == 0
                a, b = (t, q) if truth_first else (q, t)
                # Describe the cell without giving away the pipeline's reading of the disputed
                # person's fields: no birth date if the birth is disputed, no role (続柄) if the order is,
                # no name if the name is.
                bits = []
                if p and "rel_order" not in disputed and p.get("panel_label_ja"):
                    bits.append(f"role {p['panel_label_ja']}")
                if p and "birth" not in disputed and p.get("birth_ja"):
                    bits.append(f"birth written {p['birth_ja']}")
                if p and "name" not in disputed and p.get("name_ja"):
                    bits.append(f"name {p['name_ja']}")
                where = (f"person cell #{pp['pred_index'] + 1} counting from the right ({', '.join(bits)})"
                         if p else "a person not located by the pipeline")
                n = len(items)
                items.append({"id": n, "person": where, "field": fld["field"], "A": a, "B": b})
                key.append({"id": n, "row": pp["row"], "field": fld["field"], "truth": "A" if truth_first else "B",
                            "truth_value": fld["truth"], "pred_value": fld["pred"]})
        if items:
            (out_dir / f"{f.stem}.json").write_text(json.dumps(items, ensure_ascii=False, indent=1))
            (out_dir / "key" / f"{f.stem}.json").write_text(json.dumps(key, ensure_ascii=False, indent=1))
            counts[f.stem] = len(items)
    (out_dir / "units.json").write_text(json.dumps(sorted(counts)))
    print(json.dumps({"pages": len(counts), "fields": sum(counts.values())}))


def tally(out_dir: Path, test_prefixes: tuple[str, ...] = ()) -> dict:
    res = Counter()
    by_split = {}
    rows = []
    for kf in sorted((out_dir / "key").glob("*.json")):
        vf = out_dir / f"{kf.stem}.verdicts.json"
        verdicts = {v.get("id"): v for v in json.loads(vf.read_text())} if vf.exists() else {}
        for k in json.loads(kf.read_text()):
            v = verdicts.get(k["id"], {})
            choice = (v.get("verdict") or "missing").strip()
            if choice in ("A", "B"):
                cls = "translator" if choice == k["truth"] else "pipeline"
            else:
                cls = choice if choice in ("neither", "unclear") else "missing"
            res[cls] += 1
            split = "test" if kf.stem.startswith(test_prefixes) else "train+dev"
            by_split.setdefault(split, Counter())[cls] += 1
            rows.append({"page_id": kf.stem, **k, "class": cls, "scan_says": v.get("scan_says"),
                         "confidence": v.get("confidence")})
    (out_dir / "tally.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    out = {"all": dict(res), **{s: dict(c) for s, c in by_split.items()}}
    print(json.dumps(out))
    return out


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:]
    if cmd == "collect":
        collect(Path(rest[0]), Path(rest[1]))
    elif cmd == "tally":
        from koseki.run import page_ids  # noqa: F401
        tests = tuple(sorted({r["register_id"] for r in __import__("koseki.preprocess", fromlist=["pages"]).pages("test")}))
        tally(Path(rest[0]), tests)
    else:
        print(__doc__)
