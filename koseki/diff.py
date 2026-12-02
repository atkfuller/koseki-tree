"""Align several drafts of the same page and list where they disagree.

    python -m koseki.diff draftA.json draftB.json [draftC.json ...]

People are aligned to the first draft by Japanese name, birth date and English name. Prints
a markdown report: per aligned person, every compared field with each draft's value, marked
AGREE or DIFFER, plus people that only some drafts list. Used by the synthesis stage so it
spends its zooms on the disagreements.
"""
from __future__ import annotations

import difflib
import json
import sys
from pathlib import Path

FIELDS = ["panel_label_ja", "name_ja", "name_en", "birth_ja", "birth_iso", "relationship_ja", "order", "sex",
          "father_ja", "father_en", "mother_ja", "mother_en"]


def _sim(a: dict, b: dict) -> float:
    s = 0.0
    if a.get("name_ja") and a.get("name_ja") == b.get("name_ja"):
        s += 2
    elif a.get("name_ja") and b.get("name_ja"):
        s += difflib.SequenceMatcher(None, a["name_ja"], b["name_ja"]).ratio()
    if a.get("birth_iso") and a.get("birth_iso") == b.get("birth_iso"):
        s += 1.5
    if a.get("panel_label_ja") and a.get("panel_label_ja") == b.get("panel_label_ja"):
        s += 0.5
    if a.get("name_en") and b.get("name_en"):
        s += difflib.SequenceMatcher(None, a["name_en"].lower(), b["name_en"].lower()).ratio()
    return s


def align(drafts: list[list[dict]]) -> tuple[list[list[dict | None]], list[tuple[int, dict]]]:
    """Rows of [person in draft 0, matched person in draft 1, ...]; plus unmatched extras."""
    rows = [[p] + [None] * (len(drafts) - 1) for p in drafts[0]]
    extras = []
    for k, d in enumerate(drafts[1:], start=1):
        used = set()
        pairs = sorted(((_sim(r[0], p), i, j) for i, r in enumerate(rows) for j, p in enumerate(d)), reverse=True)
        for s, i, j in pairs:
            if s < 1.0 or rows[i][k] is not None or j in used:
                continue
            rows[i][k] = d[j]
            used.add(j)
        extras += [(k, p) for j, p in enumerate(d) if j not in used]
    return rows, extras


def events_key(p: dict | None) -> str:
    if not p:
        return "—"
    evs = sorted(f"{e.get('type')} {e.get('date_iso')} ({e.get('date_ja')})" for e in p.get("events") or [])
    return "; ".join(evs) or "(none)"


def report(paths: list[Path]) -> str:
    drafts = [json.loads(p.read_text()).get("people", []) for p in paths]
    rows, extras = align(drafts)
    L = [f"# Draft comparison ({len(paths)} drafts: " + ", ".join(f"D{i + 1}" for i in range(len(paths))) + ")", ""]
    n_diff = 0
    for i, row in enumerate(rows, 1):
        anchor = row[0]
        L.append(f"## Person {i}: {anchor.get('panel_label_ja')} {anchor.get('name_ja')} / {anchor.get('name_en')}")
        missing = [f"D{k + 1}" for k, p in enumerate(row) if p is None]
        if missing:
            L.append(f"- **not listed in {', '.join(missing)}**")
        for f in FIELDS + ["events"]:
            vals = [events_key(p) if f == "events" else (p.get(f) if p else "—") for p in row]
            same = len({json.dumps(v, ensure_ascii=False) for v in vals}) == 1
            n_diff += not same
            shown = " | ".join(f"D{k + 1}: {v}" for k, v in enumerate(vals))
            L.append(f"- {'AGREE ' if same else '**DIFFER**'} {f}: {shown}")
        L.append("")
    for k, p in extras:
        L.append(f"## Only in D{k + 1}: {p.get('panel_label_ja')} {p.get('name_ja')} / {p.get('name_en')} "
                 f"born {p.get('birth_iso')}")
        n_diff += 1
    L.insert(1, f"{n_diff} disagreements.")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    print(report([Path(a) for a in sys.argv[1:]]))
