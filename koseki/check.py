"""Deterministic self-check for a reader's prediction file (no ground truth involved).

    python -m koseki.check runs/<run>/pred/<page_id>.json

Prints one line per problem and exits 1 if there are any. Checks:
  - valid JSON with a people list; required keys present
  - every *_ja date converts (koseki.dates) and agrees with its *_iso value
  - order/sex agree with relationship_ja (長男 -> 1, M; 参女 -> 3, F ...)
  - katakana given names romanise (koseki.names) to the given part of name_en
  - event types are from the allowed set; life_story_en mentions each event's year
  - an event date is not before the person's birth
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from koseki.dates import find_dates, parse_number
from koseki.names import kana_to_hepburn, norm

REQUIRED = ["name_ja", "name_en", "birth_ja", "birth_iso", "order", "sex", "father_en", "events"]
EVENT_TYPES = {"marriage", "divorce", "death", "adoption", "other"}
KATAKANA_RE = re.compile(r"^[゠-ヿ]+$")
ORDINAL_RE = re.compile(r"^(長|[一二弐貳三参參四五六七八九十拾]+)(男|女)$")


def check(pred: dict) -> list[str]:
    problems = []
    people = pred.get("people")
    if not isinstance(people, list) or not people:
        return ["no people listed"]
    for i, p in enumerate(people):
        who = f"person {i + 1} ({p.get('name_en') or p.get('name_ja')})"
        for k in REQUIRED:
            if k not in p:
                problems.append(f"{who}: missing key {k!r}")
        # dates
        for ja_key, iso_key in [("birth_ja", "birth_iso")]:
            problems += _date_problem(who, ja_key, p.get(ja_key), p.get(iso_key))
        for j, e in enumerate(p.get("events") or []):
            if e.get("type") not in EVENT_TYPES:
                problems.append(f"{who}: event {j + 1} has type {e.get('type')!r}; use one of {sorted(EVENT_TYPES)}")
            problems += _date_problem(f"{who} event {j + 1}", "date_ja", e.get("date_ja"), e.get("date_iso"))
            if p.get("birth_iso") and e.get("date_iso") and e["date_iso"] < p["birth_iso"]:
                problems.append(f"{who}: event {j + 1} ({e['date_iso']}) is before birth ({p['birth_iso']})")
            year = (e.get("date_iso") or "")[:4]
            if year and p.get("life_story_en") is not None and year not in p["life_story_en"]:
                problems.append(f"{who}: life_story_en does not mention event {j + 1}'s year {year}")
        # relationship
        rel = (p.get("relationship_ja") or "").strip()
        m = ORDINAL_RE.match(rel)
        if m:
            order = 1 if m.group(1) == "長" else _num(m.group(1))
            sex = "M" if m.group(2) == "男" else "F"
            if order is not None and p.get("order") != order:
                problems.append(f"{who}: relationship_ja {rel} means order {order}, but order is {p.get('order')}")
            if p.get("sex") != sex:
                problems.append(f"{who}: relationship_ja {rel} means sex {sex}, but sex is {p.get('sex')}")
        # katakana given name romanisation
        name_ja = (p.get("name_ja") or "").replace(" ", "").replace("　", "")
        if name_ja and KATAKANA_RE.match(name_ja) and p.get("name_en"):
            expect = norm(kana_to_hepburn(name_ja))
            given = norm(p["name_en"]).split()[0] if norm(p["name_en"]) else ""
            if given != expect:
                problems.append(f"{who}: name_ja {name_ja} romanises to {kana_to_hepburn(name_ja)!r}, "
                                f"but the given name in name_en is {p['name_en'].split()[0]!r}")
    return problems


def _num(s: str) -> int | None:
    try:
        return parse_number(s)
    except ValueError:
        return None


def _date_problem(who: str, key: str, ja: str | None, iso: str | None) -> list[str]:
    if not ja:
        return []
    found = find_dates(ja)
    if not found:
        return [f"{who}: {key} {ja!r} does not convert to a valid date (misread character?)"]
    got = found[0].iso or (str(found[0].year) if found[0].year else None)
    if iso and got and found[0].iso and iso != found[0].iso:
        return [f"{who}: {key} {ja!r} converts to {found[0].iso}, but the ISO value given is {iso}"]
    return []


def main(argv: list[str]) -> int:
    rc = 0
    for path in argv:
        try:
            pred = json.loads(Path(path).read_text())
        except (OSError, json.JSONDecodeError) as e:
            print(f"{path}: cannot read JSON: {e}")
            rc = 1
            continue
        probs = check(pred)
        for pr in probs:
            print(f"{Path(path).stem}: {pr}")
        if probs:
            rc = 1
        else:
            print(f"{Path(path).stem}: OK ({len(pred['people'])} people)")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
