"""Candidate readings for high-risk fields, for blind forced-choice verification.

    python -m koseki.candidates <pred.json> [<draft.json> ...] > checks.json

Readers misread a small set of look-alike glyphs (daiji numerals, short katakana). Reading a
glyph cold is harder than checking whether it matches a stated candidate, so this expands every
high-risk field of the synthesised prediction into candidates:

  - dates (birth and events), one check per part (era year, month, day): every number whose
    daiji spelling is within one character (substitute, insert or delete) of the part as read
    (拾壱↔廿壱↔拾七, 参拾↔廿, 六↔七 ...), keeping only parts that give a valid date. Asking for
    each part separately keeps every list short and lets two parts change. Common numerals are
    canonicalised to daiji first (十→拾, 一→壱 ...). Keys are "<date key>@year|month|day".
    (`date_candidates`, whole dates from a fixed confusion table, is the older scheme.)
  - katakana names: up to two substitutions of confusable kana (ク↔タ, ノ↔メ, ハ↔フ, シ↔ツ ...)
  - 続柄: the ordinal plus its neighbours
  - any field: every distinct value found in the other drafts and `uncertain` notes

Candidates are shuffled deterministically (sorted by a hash), so the verifier cannot tell which
one the pipeline chose. The output never contains ground truth.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import unicodedata

from koseki.dates import ERA_RE, find_dates

NUM_SWAPS = [("拾", "廿"), ("壱", "弐"), ("壱", "参"), ("弐", "参"), ("五", "九"), ("六", "八"), ("七", "土"),
             ("一", "二"), ("二", "三"), ("参", "八"), ("四", "六"), ("五", "丸"), ("弐", "貳")]
KANA_SWAPS = [("ク", "タ"), ("ノ", "メ"), ("ハ", "フ"), ("シ", "ツ"), ("ソ", "ン"), ("ワ", "ウ"), ("ル", "レ"),
              ("チ", "テ"), ("ヲ", "オ"), ("ヱ", "エ"), ("ヨ", "ヲ"), ("ミ", "シ"), ("サ", "セ"), ("キ", "ヰ"),
              ("ト", "ド"), ("ケ", "ゲ"), ("カ", "ガ"), ("ス", "ズ"), ("ツ", "ッ"), ("マ", "ム"), ("ネ", "ヌ")]
ORD_CHARS = "長二三四五六七八九"
KATAKANA_RE = re.compile(r"^[゠-ヿ]{1,5}$")


def _subs(s: str, pairs: list[tuple[str, str]]) -> set[str]:
    out = set()
    for a, b in pairs:
        for x, y in ((a, b), (b, a)):
            for m in re.finditer(re.escape(x), s):
                out.add(s[:m.start()] + y + s[m.end():])
    return out


def date_candidates(ja: str) -> list[dict]:
    variants = {ja} | _subs(ja, NUM_SWAPS)
    # day: insert or drop a 拾 just before 日-digits (拾壱日 <-> 壱日 <-> 廿壱日 handled by swap)
    m = re.search(r"月(.*?)日", ja)
    if m:
        day = m.group(1)
        if day.startswith("拾"):
            variants.add(ja.replace(f"月{day}日", f"月{day[1:]}日") if len(day) > 1 else ja)
        elif day and day[0] not in "廿卅":
            variants.add(ja.replace(f"月{day}日", f"月拾{day}日"))
    out, seen = [], set()
    for v in variants:
        found = find_dates(v)
        if found and found[0].iso and found[0].iso not in seen:
            seen.add(found[0].iso)
            out.append({"ja": v, "iso": found[0].iso})
    return out


DAIJI = "〇壱弐参四五六七八九"
CANON = str.maketrans({"十": "拾", "一": "壱", "二": "弐", "三": "参", "貳": "弐", "參": "参", "壹": "壱"})
PARTS = {"year": ("y", 64, "the era year, before 年"), "month": ("m", 12, "the month, before 月"),
         "day": ("d", 31, "the day, before 日")}


def canon_date(ja: str) -> str:
    return unicodedata.normalize("NFKC", ja).translate(CANON)


def spellings(n: int) -> set[str]:
    """Daiji spellings of 1-99 as clerks write them (21: 廿壱 or 弐拾壱; 30: 参拾 or 卅)."""
    if n < 10:
        return {DAIJI[n]}
    t, u = divmod(n, 10)
    tens = ["拾"] if t == 1 else [DAIJI[t] + "拾"] + (["廿"] if t == 2 else ["卅"] if t == 3 else [])
    return {x + (DAIJI[u] if u else "") for x in tens}


def _within_one(a: str, b: str) -> bool:
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    if len(a) > len(b):
        a, b = b, a
    return any(b[:i] + b[i + 1:] == a for i in range(len(b)))


def date_part_candidates(ja: str, extra: list[str] = ()) -> dict[str, list[str]]:
    """{"year"|"month"|"day": [spellings]} for one date. `extra` are other drafts' readings of the
    same date: their parts are added when the era matches."""
    ja = canon_date(ja)
    m = ERA_RE.search(ja)
    if not m or not find_dates(ja) or not find_dates(ja)[0].iso:
        return {}
    others = [ERA_RE.search(canon_date(x)) for x in extra if x]
    out = {}
    for part, (g, top, _) in PARTS.items():
        read = m.group(g)
        if not read:
            continue
        cands = {read} | {sp for n in range(1, top + 1) for sp in spellings(n) if _within_one(read, sp)}
        cands |= {o.group(g) for o in others if o and o.group("era") == m.group("era") and o.group(g)}
        keep = []
        for c in sorted(cands):
            v = ja[:m.start(g)] + c + ja[m.end(g):]
            f = find_dates(v)
            if f and f[0].iso:
                keep.append(c)
        if len(keep) > 1:
            out[part] = keep
    return out


def kana_candidates(name: str) -> list[str]:
    """Up to two look-alike substitutions (ハジメ is two swaps from フジノ)."""
    one = _subs(name, KANA_SWAPS)
    two = set().union(*(_subs(v, KANA_SWAPS) for v in one)) if one else set()
    return sorted({name} | one | two)


def ordinal_candidates(rel: str) -> list[str]:
    m = re.match(r"^(長|[二三四五六七八九弐参])(男|女)$", rel or "")
    if not m:
        return [rel] if rel else []
    i = ORD_CHARS.find({"弐": "二", "参": "三"}.get(m.group(1), m.group(1)))
    return [ORD_CHARS[j] + m.group(2) for j in range(max(0, i - 1), min(len(ORD_CHARS), i + 2))]


def shuffle(items: list, salt: str) -> list:
    return sorted(items, key=lambda x: hashlib.sha1((salt + json.dumps(x, ensure_ascii=False)).encode()).hexdigest())


def build(pred: dict, drafts: list[dict]) -> list[dict]:
    checks = []
    for i, p in enumerate(pred.get("people", [])):
        who = f"person {i + 1}: {p.get('panel_label_ja')} {p.get('name_ja')}"
        others = [d for d in (_match(p, dr) for dr in drafts) if d]

        def add(field, cands, key):
            cands = [c for c in cands if c]
            uniq = []
            for c in cands:
                if c not in uniq:
                    uniq.append(c)
            if len(uniq) > 1:
                checks.append({"person_index": i, "person": who, "field": field, "key": key,
                               "candidates": shuffle(uniq, f"{who}{field}")})

        def add_date(label, ja, key, extra):
            era = ERA_RE.search(canon_date(ja))
            for part, cands in date_part_candidates(ja, extra).items():
                add(f"{label}: {PARTS[part][2]} ({era.group('era')}, as daiji)", cands, f"{key}@{part}")

        if p.get("birth_ja"):
            add_date("birth", p["birth_ja"], "birth_iso", [o.get("birth_ja") for o in others])
        name = (p.get("name_ja") or "").replace(" ", "")
        if KATAKANA_RE.match(name):
            add("name_ja", kana_candidates(name) + [o.get("name_ja") for o in others if o.get("name_ja")], "name_ja")
        if p.get("relationship_ja"):
            add("relationship_ja", ordinal_candidates(p["relationship_ja"]) +
                [o.get("relationship_ja") for o in others], "relationship_ja")
        for j, e in enumerate(p.get("events") or []):
            if e.get("date_ja") and not e.get("source_page"):  # carried from another page: not on this one
                add_date(f"event {j + 1} ({e.get('type')}) date", e["date_ja"], f"events[{j}].date_iso", [])
        for fld in ("father_ja", "mother_ja"):
            vals = [p.get(fld)] + [o.get(fld) for o in others]
            if len({v for v in vals if v}) > 1:
                add(fld, vals, fld)
    return checks


def _match(p: dict, draft: dict) -> dict | None:
    for q in draft.get("people", []):
        if q.get("panel_label_ja") == p.get("panel_label_ja") or q.get("name_ja") == p.get("name_ja") \
                or (q.get("birth_iso") and q.get("birth_iso") == p.get("birth_iso")):
            return q
    return None


if __name__ == "__main__":
    if sys.argv[1:2] == ["parts"]:  # python -m koseki.candidates parts '<Japanese date>'
        for part, cands in date_part_candidates(" ".join(sys.argv[2:])).items():
            print(f"{part:5s} {PARTS[part][2]}: {' '.join(cands)}")
        sys.exit(0)
    pred = json.loads(Path(sys.argv[1]).read_text())
    drafts = [json.loads(Path(a).read_text()) for a in sys.argv[2:]]
    print(json.dumps(build(pred, drafts), ensure_ascii=False, indent=1))
