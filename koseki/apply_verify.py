"""Apply a verifier's forced-choice verdicts to a prediction.

    python -m koseki.apply_verify <base_pred.json> <verdicts.json> <out_pred.json>

A verdict changes a field whenever its choice is non-null, whatever its confidence (on dev,
applying low-confidence choices too fixed 2 fields and broke none; docs/hillclimb.md it05).
Dependent English fields are re-derived deterministically: katakana names via koseki.names,
order/sex/relationship_en from 続柄, ISO dates via koseki.dates. Every applied change is logged
in the output's "verification" list.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

from koseki.candidates import canon_date
from koseki.dates import ERA_RE, find_dates, parse_number
from koseki.names import kana_to_hepburn

KATAKANA_RE = re.compile(r"^[゠-ヿ]+$")
ORD = {1: "1st", 2: "2nd", 3: "3rd"}


def _date(choice) -> tuple[str | None, str | None]:
    if isinstance(choice, dict):
        return choice.get("ja"), choice.get("iso")
    if isinstance(choice, str):
        found = find_dates(choice)
        if found and found[0].iso:
            return choice, found[0].iso
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", choice):
            return None, choice
    return None, None


def _rel_en(p: dict) -> str | None:
    if not p.get("order") or p.get("sex") not in ("M", "F"):
        return p.get("relationship_en")
    n = ORD.get(p["order"], f"{p['order']}th")
    parents = " & ".join(x for x in (p.get("father_en"), p.get("mother_en")) if x)
    return f"{n} {'Son' if p['sex'] == 'M' else 'Daughter'} of {parents} {p.get('parents_surname_en') or ''}".strip()


PART_GROUP = {"year": "y", "month": "m", "day": "d"}


def _date_parts(verdicts: list[dict]) -> list[dict]:
    """Per-part date verdicts ("<key>@year|month|day", choice = the part's spelling) become one
    whole-date verdict per date, built by substituting the chosen parts into the date as read."""
    return [v for v in verdicts if "@" in (v.get("key") or "")]


def _combine(p: dict, key: str, parts: dict[str, str]) -> str | None:
    if key == "birth_iso":
        ja = p.get("birth_ja")
    else:
        j = int(key[7:key.index("]")])
        evs = p.get("events") or []
        ja = evs[j].get("date_ja") if j < len(evs) else None
    if not ja:
        return None
    ja = canon_date(ja)
    m = ERA_RE.search(ja)
    if not m:
        return None
    spans = sorted(((m.span(PART_GROUP[k]), c) for k, c in parts.items() if m.group(PART_GROUP[k])), reverse=True)
    for (a, b), c in spans:
        ja = ja[:a] + c + ja[b:]
    return ja


def apply(base: dict, verdicts: list[dict]) -> tuple[dict, list[dict]]:
    out = copy.deepcopy(base)
    log = []
    people = out.get("people", [])
    grouped: dict[tuple[int, str], dict] = {}
    for v in _date_parts(verdicts):
        key, part = v["key"].split("@", 1)
        if v.get("choice") in (None, "") or not isinstance(v.get("person_index"), int) or part not in PART_GROUP:
            continue
        g = grouped.setdefault((v["person_index"], key), {"parts": {}, "conf": [], "ev": []})
        g["parts"][part] = str(v["choice"])
        g["conf"].append(v.get("confidence"))
        g["ev"].append(v.get("evidence"))
    whole = []
    for (i, key), g in grouped.items():
        if i < len(people):
            ja = _combine(people[i], key, g["parts"])
            if ja:
                conf = "low" if "low" in g["conf"] else "medium" if "medium" in g["conf"] else "high"
                whole.append({"person_index": i, "key": key, "choice": ja, "confidence": conf,
                              "evidence": " | ".join(e for e in g["ev"] if e)})
    for v in [v for v in verdicts if "@" not in (v.get("key") or "")] + whole:
        i, key, choice = v.get("person_index"), v.get("key"), v.get("choice")
        if choice in (None, "") or not isinstance(i, int) or i >= len(people):
            continue
        p = people[i]
        before = None
        if key == "birth_iso":
            ja, iso = _date(choice)
            if iso and iso != p.get("birth_iso"):
                before = p.get("birth_iso")
                p["birth_iso"] = iso
                if ja:
                    p["birth_ja"] = ja
        elif key.startswith("events[") and key.endswith("].date_iso"):
            j = int(key[7:key.index("]")])
            evs = p.get("events") or []
            ja, iso = _date(choice)
            if j < len(evs) and iso and iso != evs[j].get("date_iso"):
                before = evs[j].get("date_iso")
                evs[j]["date_iso"] = iso
                if ja:
                    evs[j]["date_ja"] = ja
        elif key == "name_ja" and isinstance(choice, str) and choice != p.get("name_ja"):
            before = p.get("name_ja")
            p["name_ja"] = choice
            if KATAKANA_RE.match(choice):
                surname = (p.get("name_en") or "").split()[1:]
                p["name_en"] = " ".join([kana_to_hepburn(choice)] + surname)
            elif v.get("romanised"):
                p["name_en"] = v["romanised"]
        elif key == "relationship_ja" and isinstance(choice, str) and choice != p.get("relationship_ja"):
            m = re.match(r"^(長|[一二三四五六七八九弐参]+)(男|女)$", choice)
            if m:
                before = p.get("relationship_ja")
                p["relationship_ja"] = choice
                p["order"] = 1 if m.group(1) == "長" else parse_number(m.group(1))
                p["sex"] = "M" if m.group(2) == "男" else "F"
                p["relationship_en"] = _rel_en(p)
        elif key in ("father_ja", "mother_ja") and isinstance(choice, str) and choice != p.get(key):
            before = p.get(key)
            p[key] = choice
            en_key = key.replace("_ja", "_en")
            given = re.sub(r"^[亡\s]*", "", choice)
            if KATAKANA_RE.match(given):
                p[en_key] = kana_to_hepburn(given)
            elif v.get("romanised"):
                p[en_key] = v["romanised"].split()[0]  # parents are given names only
            p["relationship_en"] = _rel_en(p)
        if before is not None:
            log.append({"person_index": i, "key": key, "before": before, "after": choice,
                        "confidence": v.get("confidence"), "evidence": v.get("evidence")})
    out["verification"] = log
    return out, log


def main(argv: list[str]) -> int:
    base = json.loads(Path(argv[0]).read_text())
    verdicts = json.loads(Path(argv[1]).read_text())
    out, log = apply(base, verdicts)
    Path(argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"{Path(argv[2]).stem}: {len(verdicts)} checks, {len(log)} changes applied")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
