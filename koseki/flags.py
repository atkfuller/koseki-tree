"""Which fields should a person review? Collect the pipeline's own doubt signals per field.

    python -m koseki.flags <final_run> [--drafts <run>] [--alt <run> ...]   # prints per-page flags

A field (name, birth, rel_order, rel_parents, event:<type>) of a predicted person is flagged
when any of these holds:
  drafts     the independent reader drafts disagree with the final value
  uncertain  a reader/synth `uncertain` note mentions the field
  verify     the blind verifier changed it
  bundle     cross-page reconciliation changed it (another page disagreed)
  alt        an alternative pass (e.g. the rejected per-part date verifier) would change it
  missing    the value is empty (no mother read, no 続柄 order, no birth date)
Uses predictions only; never ground truth.
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from koseki.candidates import _match

FIELDS = ("name", "birth", "rel_order", "rel_parents")
KEYWORDS = {
    "name": r"\bname\b|名|kana|katakana|reading of",
    "birth": r"birth|出生|born",
    "rel_order": r"続柄|order|長男|長女|[二三四五六七八九弐参]男|[二三四五六七八九弐参]女",
    "rel_parents": r"father|mother|parent|父|母",
    "event": r"marri|divorc|death|died|adopt|婚姻|離婚|死亡|養子",
}


def _given(s: str | None) -> str:
    s = re.sub(r"[亡\s　]", "", s or "")
    return s[2:] if len(s) >= 4 and all("一" <= c <= "鿿" for c in s[:2]) else s


def values(p: dict) -> dict[str, object]:
    """Comparable value of every reviewable field of one predicted person."""
    v = {"name": (p.get("name_ja") or "").replace(" ", ""), "birth": p.get("birth_iso"),
         "rel_order": (p.get("order"), p.get("sex")),
         "rel_parents": (_given(p.get("father_ja")), _given(p.get("mother_ja")))}
    ev = defaultdict(set)
    for e in p.get("events") or []:
        if e.get("type") and e.get("date_iso"):
            ev[e["type"]].add(e["date_iso"])
    for t, ds in ev.items():
        v[f"event:{t}"] = tuple(sorted(ds))
    return v


def _key_field(key: str, p: dict) -> str | None:
    key = key or ""
    if key.startswith("birth"):
        return "birth"
    if key.startswith("name"):
        return "name"
    if key.startswith(("relationship", "order", "sex")):
        return "rel_order"
    if key.startswith(("father", "mother", "parent")):
        return "rel_parents"
    m = re.match(r"events\[(\d+)\]", key)
    if m:
        evs = p.get("events") or []
        j = int(m.group(1))
        return f"event:{evs[j].get('type')}" if j < len(evs) else None
    return None


def page_flags(final: dict, drafts: list[dict] = (), alts: list[dict] = ()) -> dict[tuple[int, str], list[str]]:
    flags: dict[tuple[int, str], list[str]] = defaultdict(list)
    people = [p for p in final.get("people", []) if isinstance(p, dict)]
    for i, p in enumerate(people):
        mine = values(p)
        fields = list(mine)
        for d in drafts:
            q = _match(p, d)
            if q is None:
                continue
            theirs = values(q)
            for f in fields:
                if f.startswith("event:"):
                    if theirs.get(f) and theirs[f] != mine[f]:
                        flags[(i, f)].append("drafts")
                elif theirs.get(f) != mine[f]:
                    flags[(i, f)].append("drafts")
        for a in alts:
            ap = a.get("people", [])
            if i < len(ap):
                theirs = values(ap[i])
                for f in fields:
                    if theirs.get(f) != mine[f]:
                        flags[(i, f)].append("alt")
        for note in p.get("uncertain") or []:
            for f, rx in KEYWORDS.items():
                if re.search(rx, str(note), re.I):
                    targets = [x for x in fields if x.startswith("event:")] if f == "event" else [f]
                    for t in targets:
                        flags[(i, t)].append("uncertain")
        if not mine["birth"]:
            flags[(i, "birth")].append("missing")
        if not mine["rel_order"][0]:
            flags[(i, "rel_order")].append("missing")
        if not all(mine["rel_parents"]):
            flags[(i, "rel_parents")].append("missing")
    for v in final.get("verification") or []:
        i = v.get("person_index")
        if isinstance(i, int) and i < len(people):
            f = _key_field(v.get("key"), people[i])
            if f:
                flags[(i, f)].append("verify")
    names = {(p.get("name_ja") or "").replace(" ", ""): i for i, p in enumerate(people)}
    for c in final.get("bundle_changes") or []:
        who = str(c.get("person") or "")
        i = next((k for n, k in names.items() if n and n in who), None)
        if i is None:
            continue
        f = _key_field(str(c.get("field") or ""), people[i])
        if f is None and re.search(KEYWORDS["event"], str(c.get("field")) + str(c.get("after")), re.I):
            for t in [x for x in values(people[i]) if x.startswith("event:")]:
                flags[(i, t)].append("bundle")
        elif f:
            flags[(i, f)].append("bundle")
    return {k: sorted(set(v)) for k, v in flags.items()}


def reviewable_fields(final: dict) -> int:
    return sum(len(values(p)) for p in final.get("people", []) if isinstance(p, dict))


def load_flags(final_run: Path, page_id: str, draft_run: Path | None, alt_runs: list[Path]) -> tuple[dict, dict]:
    final = json.loads((final_run / "pred" / f"{page_id}.json").read_text())
    drafts = []
    if draft_run:
        for f in sorted((draft_run / "draft").glob(f"r*/{page_id}.json")):
            drafts.append(json.loads(f.read_text()))
    alts = [json.loads((r / "pred" / f"{page_id}.json").read_text()) for r in alt_runs
            if (r / "pred" / f"{page_id}.json").exists()]
    return final, page_flags(final, drafts, alts)


if __name__ == "__main__":
    args = sys.argv[1:]
    run = Path(args.pop(0))
    drafts = Path(args[args.index("--drafts") + 1]) if "--drafts" in args else None
    alts = [Path(args[k + 1]) for k, a in enumerate(args) if a == "--alt"]
    for f in sorted((run / "pred").glob("*.json")):
        final, fl = load_flags(run, f.stem, drafts, alts)
        print(f"{f.stem}: {len(fl)} of {reviewable_fields(final)} fields flagged")


# How often a field carrying each signal was wrong on train+dev (it07; scripts/review_sim.py).
SIGNAL_WEIGHT = {"drafts": 0.18, "uncertain": 0.16, "verify": 0.27, "bundle": 0.11, "alt": 0.42, "missing": 0.25}


def doubt(signals: list[str]) -> float:
    """Chance the field is wrong, combining independent signals (noisy-OR)."""
    q = 1.0
    for s in set(signals):
        q *= 1 - SIGNAL_WEIGHT.get(s, 0.1)
    return round(1 - q, 3)
