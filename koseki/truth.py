"""Parse the translator's free-text ground truth into scorable fields.

Ground truth is scored as typed (decision 2026-11-10): nothing here corrects it, it
only splits the translator's phrasing into parts.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(__import__("os").environ.get("KOSEKI_HOME") or ROOT).resolve()
DATASET = DATA / "dataset"

ORDINAL_RE = re.compile(r"^\s*(?:(\d+)(?:st|nd|rd|th)\s+)?(Son|Daughter)\s+of\s+(.+?)\s*$", re.I)
FS_ID_RE = re.compile(r"\(?\b[0-9A-Z]{4}-[0-9A-Z]{3}\b\)?")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DATE_EN_RE = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})\s*,\s*(?:\d{1,2}\s*,\s*)?(\d{4})", re.I)
# Keyword -> event type. The keyword nearest before a date names that date's event.
EVENT_KEYWORDS = [
    (re.compile(r"\bmarri", re.I), "marriage"),
    (re.compile(r"\bdi?vo\w*ced|\bdivorc|\bdevoic", re.I), "divorce"),
    (re.compile(r"\bdied\b|\bdeath\b", re.I), "death"),
    (re.compile(r"\badopt", re.I), "adoption"),
    (re.compile(r"\bborn\b", re.I), "birth"),
]


def en_date_iso(text: str) -> str | None:
    m = DATE_EN_RE.search(text or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(3)), MONTHS[m.group(1)[:3].lower()], int(m.group(2))).isoformat()
    except ValueError:
        return None


@dataclass
class Relationship:
    order: int | None          # 1 for 1st, None if not stated ("Daughter of ...")
    sex: str | None            # "M" / "F"
    parents: list[str]         # given names as written, e.g. ["Taneji", "Kano"]
    surname: str | None


def parse_relationship(text: str | None) -> Relationship | None:
    if not text:
        return None
    m = ORDINAL_RE.match(FS_ID_RE.sub("", text))
    if not m:
        return None  # "Same person with above", "Younger Sister of ..." -> not scored
    order = int(m.group(1)) if m.group(1) else None
    sex = "M" if m.group(2).lower() == "son" else "F"
    parts = [p.strip() for p in re.split(r"\s*(?:&|\band\b)\s*", m.group(3)) if p.strip()]
    surname = None
    given = []
    for i, p in enumerate(parts):
        toks = p.split()
        if i == len(parts) - 1 and len(toks) >= 2:
            surname = toks[-1]
            toks = toks[:-1]
        given += toks[:1]
    return Relationship(order, sex, given, surname)


@dataclass
class Event:
    type: str
    date: str          # ISO
    spouse: str | None = None


def parse_events(story: str | None) -> list[Event]:
    """Dated events in a life story. Undated sentences ("He was born at home.") are not scored."""
    story = story or ""
    events, prev_end = [], 0
    for m in DATE_EN_RE.finditer(story):
        iso = en_date_iso(m.group(0))
        window = story[prev_end:m.start()]
        prev_end = m.end()
        if not iso:
            continue
        best, best_pos = None, -1
        for rx, typ in EVENT_KEYWORDS:
            for km in rx.finditer(window):
                if km.start() > best_pos:
                    best, best_pos = typ, km.start()
        if best is None:
            best = "other"
        spouse = None
        sm = re.search(r"\bwith\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", window)
        if best in ("marriage", "divorce") and sm:
            spouse = sm.group(1)
        events.append(Event(best, iso, spouse))
    return events


@dataclass
class TruthPerson:
    page_id: str
    row: int
    name: str
    birth_iso: str | None
    relationship_text: str | None
    relationship: Relationship | None
    events: list[Event] = field(default_factory=list)
    life_story: str | None = None


def load_page(page_id: str) -> dict:
    for p in DATASET.glob(f"*/translations/{page_id}.json"):
        return json.loads(p.read_text())
    raise KeyError(page_id)


def truth_people(page_id: str) -> list[TruthPerson]:
    rec = load_page(page_id)
    out = []
    for p in rec["people"]:
        if not p.get("name"):
            continue
        out.append(TruthPerson(
            page_id=page_id, row=p["row"], name=p["name"].strip().rstrip("."),
            birth_iso=p["birth"]["iso"], relationship_text=p["relationship"],
            relationship=parse_relationship(p["relationship"]),
            events=parse_events(p["life_story"]), life_story=p["life_story"]))
    return out
