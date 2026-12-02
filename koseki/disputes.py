"""Collect ground-truth fields that runs missed, for adjudication against the scan.

    python -m koseki.disputes collect <out_dir> runs/<run_a> [runs/<run_b> ...]
    python -m koseki.disputes merge <out_dir>

`collect` writes <out_dir>/<page_id>.json: the translator's value for every field any of the
given runs got wrong. The reader's prediction is deliberately NOT included, so the adjudicator
reads the scan without being anchored on it.
`merge` folds the adjudicators' verdict files (<out_dir>/<page_id>.verdicts.json) into
eval/label_errors.json, which `koseki.score` uses only for its diagnostic accuracy.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from koseki.score import LABEL_ERRORS
from koseki.truth import truth_people

ORD = {1: "1st", 2: "2nd", 3: "3rd"}


def describe(t, field: str) -> str:
    """Human-readable statement of what the translator's table says for this field."""
    if field == "name":
        return f"name is {t.name}"
    if field == "birth":
        return f"born {t.birth_iso}"
    if field == "rel_order":
        r = t.relationship
        n = ORD.get(r.order, f"{r.order}th") if r.order else ""
        return f"relationship is {n} {'Son' if r.sex == 'M' else 'Daughter'} (続柄)".replace("  ", " ")
    if field == "rel_parents":
        return f"parents' given names are {' & '.join(t.relationship.parents)} ({t.relationship_text})"
    if field.startswith("event:"):
        typ = field.split(":", 1)[1]
        dates = [e.date for e in t.events if e.type == typ]
        return f"{typ} on {', '.join(dates)} (life story: {t.life_story!r})"
    return field


def collect(out_dir: Path, runs: list[Path]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    disputes: dict[str, dict] = {}
    for run in runs:
        score = json.loads((run / "score.json").read_text())
        for pg in score["pages"]:
            truth = {t.row: t for t in truth_people(pg["page_id"])}
            for pp in pg["people"]:
                for f in pp["fields"]:
                    if f["ok"] or not pp["matched"]:
                        continue  # unmatched people are adjudicated as a whole below
                    key = (pp["row"], f["field"])
                    t = truth[pp["row"]]
                    disputes.setdefault(pg["page_id"], {})[key] = {
                        "row": pp["row"], "person": t.name, "field": f["field"], "translator_says": describe(t, f["field"])}
                if not pp["matched"]:
                    t = truth[pp["row"]]
                    for f in pp["fields"]:
                        disputes.setdefault(pg["page_id"], {})[(pp["row"], f["field"])] = {
                            "row": pp["row"], "person": t.name, "field": f["field"],
                            "translator_says": describe(t, f["field"]),
                            "note": "no reader matched this person at all; check the person exists on this page"}
    for pid, items in disputes.items():
        (out_dir / f"{pid}.json").write_text(json.dumps(sorted(items.values(), key=lambda d: (d["row"], d["field"])),
                                                        ensure_ascii=False, indent=1))
    print(json.dumps({pid: len(v) for pid, v in disputes.items()}))


def merge(out_dir: Path) -> None:
    existing = json.loads(LABEL_ERRORS.read_text()) if LABEL_ERRORS.exists() else []
    seen = {(e["page_id"], e["row"], e["field"]) for e in existing}
    added = 0
    for vf in sorted(out_dir.glob("*.verdicts.json")):
        pid = vf.name.split(".")[0]
        for v in json.loads(vf.read_text()):
            key = (pid, int(v["row"]), v["field"])
            if key in seen:
                continue
            existing.append({"page_id": pid, **v, "row": int(v["row"])})
            seen.add(key)
            added += 1
    LABEL_ERRORS.parent.mkdir(parents=True, exist_ok=True)
    LABEL_ERRORS.write_text(json.dumps(existing, ensure_ascii=False, indent=1))
    wrong = sum(e.get("verdict") == "label_wrong" for e in existing)
    print(f"merged {added} verdicts; {wrong} label_wrong of {len(existing)} adjudicated")


if __name__ == "__main__":
    cmd, out, *rest = sys.argv[1:]
    if cmd == "collect":
        collect(Path(out), [Path(r) for r in rest])
    elif cmd == "merge":
        merge(Path(out))
    else:
        print(__doc__)
