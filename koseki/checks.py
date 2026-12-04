"""Age and date checks on the family tree: find readings that cannot all be right.

    python -m koseki.checks [tree/tree.json]          # prints the problems found

A misread digit (拾 for 廿, 参 for 八, a dropped 拾 in the year) usually leaves the record looking
fine on its own page; it shows up only next to the rest of the family: a mother aged 9 at a
birth, a child born after its mother died, a 2nd son born before the 1st. Each problem names the
register entries and dates involved, so an agent can re-read exactly those characters
(koseki.reread). Uses predictions only; never ground truth.

Checks (ages in whole years at the event):
  mother_age     mother younger than 14 or older than 50 at a child's birth
  father_age     father younger than 15 or older than 70 at a child's birth
  after_mother   child born after the mother's death
  after_father   child born more than 10 months after the father's death
  before_birth   marriage / divorce / adoption / death dated before the person's birth
  after_death    marriage / divorce / adoption dated after the person's death
  young_marriage married before age 12
  divorce_first  a divorce dated before the marriage to the same spouse
  lifespan       died older than 105
  birth_order    siblings (same father and sex) whose recorded order contradicts their births
  close_births   children of the same parents born 1-270 days apart (twins share a date)
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

from koseki.preprocess import DATA, ROOT

MOTHER_AGE, FATHER_AGE, MIN_MARRIAGE_AGE, MAX_AGE = (14, 50), (15, 70), 12, 105


def _d(iso: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat(iso) if iso else None
    except ValueError:
        return None


def _age(born: dt.date, at: dt.date) -> float:
    return (at - born).days / 365.25


def _birth_fields(x: dict, records: dict) -> list[dict]:
    """Every record of person x that states the birth date in use."""
    iso = (x.get("birth") or {}).get("iso")
    out = []
    for s in x.get("sources", []):
        r = records.get(s["record"])
        if r and r.get("birth_iso") == iso:
            out.append({"record": r["record_id"], "page": r["page_id"], "person": r.get("name_ja") or r.get("name_en"),
                        "field": "birth", "key": "birth_iso", "ja": r.get("birth_ja"), "iso": iso})
    return out


def _event_fields(x: dict, ev: dict, records: dict) -> list[dict]:
    out = []
    for rid in ev.get("sources", []):
        r = records.get(rid)
        if not r:
            continue
        for j, e in enumerate(r["events"]):
            if e.get("type") == ev["type"] and e.get("date_iso") == ev["date_iso"]:
                out.append({"record": rid, "page": r["page_id"], "person": r.get("name_ja") or r.get("name_en"),
                            "field": f"{ev['type']} date", "key": f"events[{j}].date_iso",
                            "ja": e.get("date_ja"), "iso": e.get("date_iso")})
    return out


def _order_fields(x: dict, records: dict) -> list[dict]:
    out = []
    for s in x.get("sources", []):
        r = records.get(s["record"])
        if r and r.get("relationship_ja"):
            out.append({"record": r["record_id"], "page": r["page_id"], "person": r.get("name_ja") or r.get("name_en"),
                        "field": "birth order (続柄)", "key": "relationship_ja", "ja": r.get("relationship_ja"), "iso": None})
    return out


def _death_fields(x: dict, records: dict) -> list[dict]:
    ev = next((e for e in x.get("events", []) if e.get("type") == "death"), None)
    return _event_fields(x, ev, records) if ev else []


def issue_key(it: dict) -> str:
    """Stable id of a problem across builds: the check and the readings involved."""
    return it["check"] + "|" + ",".join(sorted(f"{f['record']}:{f['key']}" for f in it["fields"]))


def check(tree: dict, records: dict) -> list[dict]:
    P = {x["id"]: x for x in tree["people"]}
    nm = lambda x: x.get("name_en") or x.get("name_ja") or x["id"]  # noqa: E731
    issues = []

    def add(kind, msg, people, fields):
        fields = [f for f in fields if f]
        if fields:
            issues.append({"check": kind, "message": msg, "people": [p["id"] for p in people],
                           "fields": fields, "pages": sorted({f["page"] for f in fields})})

    for x in P.values():
        if x.get("kind") == "inferred":
            continue
        born = _d((x.get("birth") or {}).get("iso"))
        died = _d((x.get("death") or {}).get("date_iso"))
        # parents' ages and lives at this person's birth
        for role, (lo, hi) in (("mother", MOTHER_AGE), ("father", FATHER_AGE)):
            par = P.get(x.get(role))
            if not par or not born:
                continue
            pb = _d((par.get("birth") or {}).get("iso"))
            if pb and not lo <= _age(pb, born) <= hi:
                add(f"{role}_age", f"{nm(par)} would be {_age(pb, born):.0f} at the birth of {role == 'mother' and 'her' or 'his'} "
                    f"child {nm(x)} ({born}); a {role} is normally {lo}-{hi}.",
                    [par, x], _birth_fields(par, records) + _birth_fields(x, records))
            pd = _d((par.get("death") or {}).get("date_iso"))
            limit = pd + dt.timedelta(days=300) if pd and role == "father" else pd
            if pd and born > limit:
                add(f"after_{role}", f"{nm(x)} is recorded as born {born}, after the death of {role} {nm(par)} ({pd}).",
                    [par, x], _birth_fields(x, records) + _death_fields(par, records))
        if born:
            for e in x.get("events", []):
                ed = _d(e.get("date_iso"))
                if not ed:
                    continue
                if ed < born:
                    add("before_birth", f"{nm(x)}'s {e['type']} ({ed}) is dated before their birth ({born}).",
                        [x], _birth_fields(x, records) + _event_fields(x, e, records))
                elif e["type"] == "marriage" and _age(born, ed) < MIN_MARRIAGE_AGE:
                    add("young_marriage", f"{nm(x)} would have married at {_age(born, ed):.0f} ({ed}; born {born}).",
                        [x], _birth_fields(x, records) + _event_fields(x, e, records))
            if died and _age(born, died) > MAX_AGE:
                add("lifespan", f"{nm(x)} would have died aged {_age(born, died):.0f} ({born} to {died}).",
                    [x], _birth_fields(x, records) + _death_fields(x, records))
        if died:
            for e in x.get("events", []):
                ed = _d(e.get("date_iso"))
                if ed and e["type"] in ("marriage", "divorce", "adoption") and ed > died + dt.timedelta(days=30):
                    add("after_death", f"{nm(x)}'s {e['type']} ({ed}) is dated after their death ({died}).",
                        [x], _event_fields(x, e, records) + _death_fields(x, records))
    for r in tree["relationships"]:
        if r["type"] == "spouse" and r.get("marriage") and r.get("divorce"):
            m, d = _d(min(r["marriage"])), _d(min(r["divorce"]))
            if m and d and d < m:
                a, b = (P[i] for i in r["people"])
                evs = [e for x in (a, b) for e in x.get("events", []) if e.get("date_iso") in (str(m), str(d))]
                add("divorce_first", f"{nm(a)} and {nm(b)}: divorce ({d}) dated before their marriage ({m}).",
                    [a, b], [f for x in (a, b) for e in x.get("events", []) if e.get("date_iso") in (str(m), str(d))
                             for f in _event_fields(x, e, records)])
    groups = defaultdict(list)
    for x in P.values():
        if x.get("kind") == "entry" and x.get("father") and x.get("birth_order") and x.get("birth") and x.get("sex") in ("M", "F"):
            groups[(x["father"], x["sex"])].append(x)
    for (_, sex), kids in groups.items():
        kids.sort(key=lambda k: k["birth_order"])
        for a, b in zip(kids, kids[1:]):
            if a["birth_order"] < b["birth_order"] and a["birth"]["iso"] > b["birth"]["iso"]:
                kind = "son" if sex == "M" else "daughter"
                add("birth_order", f"{nm(a)} is recorded as the {a['birth_order']}. {kind} but born {a['birth']['iso']}, "
                    f"after {nm(b)}, the {b['birth_order']}. {kind} (born {b['birth']['iso']}).",
                    [a, b], _birth_fields(a, records) + _birth_fields(b, records)
                    + _order_fields(a, records) + _order_fields(b, records))
    # full siblings born too close together (twins share a birth date, so a gap of 1-270 days is a misread)
    sibs = defaultdict(list)
    for x in P.values():
        if x.get("kind") == "entry" and x.get("mother") and x.get("father") and x.get("birth"):
            sibs[(x["father"], x["mother"])].append(x)
    for kids in sibs.values():
        kids.sort(key=lambda k: k["birth"]["iso"])
        for a, b in zip(kids, kids[1:]):
            gap = (_d(b["birth"]["iso"]) - _d(a["birth"]["iso"])).days
            if 0 < gap < 270:
                add("close_births", f"{nm(a)} ({a['birth']['iso']}) and {nm(b)} ({b['birth']['iso']}) have the same parents "
                    f"but were born only {gap} days apart.", [a, b], _birth_fields(a, records) + _birth_fields(b, records))
    for i, it in enumerate(issues):
        it["id"] = f"C{i + 1:03d}"
    return issues


def main(argv: list[str]) -> int:
    path = Path(argv[0]) if argv else DATA / "tree" / "tree.json"
    tree = json.loads(path.read_text())
    records = {r["record_id"]: r for r in json.loads((path.parent / "records.json").read_text())["records"]}
    issues = check(tree, records)
    for it in issues:
        print(f"{it['id']} {it['check']:14s} {it['message']}")
    print(f"{len(issues)} problems")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
