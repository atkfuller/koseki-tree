"""Japanese era dates (including daiji numerals) -> Gregorian.

Spec: docs/findings.md, Appendix B. Conversion is deterministic and lives in code,
never in the model. Also usable from the shell, which is how the LLM stage calls it:

    python -m koseki.dates 明治参拾六年七月参拾壱日 昭和5年11月29日
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import unicodedata
from dataclasses import asdict, dataclass

# Gregorian year = offset + era year.
ERA_OFFSET = {
    "天保": 1829, "弘化": 1843, "嘉永": 1847, "安政": 1853, "万延": 1859, "萬延": 1859,
    "文久": 1860, "元治": 1863, "慶応": 1864, "慶應": 1864, "明治": 1867, "大正": 1911,
    "昭和": 1925, "平成": 1988, "令和": 2018,
}
ERA_ROMAJI = {
    "天保": "Tenpō", "弘化": "Kōka", "嘉永": "Kaei", "安政": "Ansei", "万延": "Man'en", "萬延": "Man'en",
    "文久": "Bunkyū", "元治": "Genji", "慶応": "Keiō", "慶應": "Keiō", "明治": "Meiji", "大正": "Taishō",
    "昭和": "Shōwa", "平成": "Heisei", "令和": "Reiwa",
}
# Start dates for eras whose boundaries can be checked to the day. The changeover day is
# valid under both names.
ERA_START = {"大正": dt.date(1912, 7, 30), "昭和": dt.date(1926, 12, 25),
             "平成": dt.date(1989, 1, 8), "令和": dt.date(2019, 5, 1)}
ERA_ORDER = ["天保", "弘化", "嘉永", "安政", "万延", "文久", "元治", "慶応", "明治", "大正", "昭和", "平成", "令和"]
ERA_NEXT_START = {"明治": ERA_START["大正"], "大正": ERA_START["昭和"], "昭和": ERA_START["平成"],
                  "平成": ERA_START["令和"]}
LUNISOLAR_BEFORE = dt.date(1873, 1, 1)

DIGITS = {}
for v, chars in enumerate(["〇零", "一壱壹", "二弐貳弍", "三参參叁", "四肆", "五伍", "六陸", "七漆柒", "八捌", "九玖"]):
    for c in chars:
        DIGITS[c] = v
UNITS = {**{c: 10 for c in "十拾什"}, **{c: 100 for c in "百佰陌"}, **{c: 1000 for c in "千仟阡"}}
CONTRACTED = {"廿": 20, "卄": 20, "卅": 30, "丗": 30}
NUM_CHARS = "".join(DIGITS) + "".join(UNITS) + "".join(CONTRACTED) + "0123456789元"


def parse_number(s: str) -> int:
    """Kanji / daiji / arabic numeral string -> int. Raises ValueError if it cannot."""
    s = unicodedata.normalize("NFKC", s).strip()
    if not s:
        raise ValueError("empty numeral")
    if s == "元":
        return 1
    if s.isdigit():
        return int(s)
    # Positional digits only (e.g. 一九三〇) -> read as a digit string.
    if all(c in DIGITS for c in s) and len(s) > 1:
        return int("".join(str(DIGITS[c]) for c in s))
    total, current = 0, None
    for c in s:
        if c in DIGITS:
            current = DIGITS[c] if current is None else current * 10 + DIGITS[c]
        elif c.isdigit():
            current = int(c) if current is None else current * 10 + int(c)
        elif c in UNITS:
            total += (1 if current is None else current) * UNITS[c]
            current = None
        elif c in CONTRACTED:
            total += CONTRACTED[c]
            current = None
        else:
            raise ValueError(f"not a numeral character: {c!r} in {s!r}")
    return total + (current or 0)


@dataclass
class ParsedDate:
    text: str              # the matched Japanese text
    era: str | None        # 明治 etc., or None for 西暦
    era_year: int | None
    year: int
    month: int | None
    day: int | None
    iso: str | None        # YYYY-MM-DD when month and day are known and valid
    lunisolar: bool        # before 1873: year is right, month/day are not Gregorian
    english: str           # "29 November 1930"


_NUM = f"[{re.escape(NUM_CHARS)}]+"
ERA_RE = re.compile(
    rf"(?P<era>{'|'.join(sorted(ERA_OFFSET, key=len, reverse=True))})\s*(?P<y>{_NUM})\s*年"
    rf"(?:\s*(?P<m>{_NUM})\s*月)?(?:\s*(?P<d>{_NUM})\s*日)?")
WESTERN_RE = re.compile(rf"西暦\s*(?P<y>{_NUM})\s*年(?:\s*(?P<m>{_NUM})\s*月)?(?:\s*(?P<d>{_NUM})\s*日)?")

MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December"]


def _build(text, era, era_year, year, m, d) -> ParsedDate:
    if m is not None and not 1 <= m <= 12:
        raise ValueError(f"month {m} out of range in {text!r}")
    iso = None
    if m is not None and d is not None:
        try:
            date = dt.date(year, m, d)
        except ValueError as e:
            raise ValueError(f"invalid date in {text!r}: {e}") from None
        if era in ERA_START and date < ERA_START[era]:
            raise ValueError(f"{text!r} is before the start of {era} ({ERA_START[era]})")
        if era in ERA_NEXT_START and date > ERA_NEXT_START[era]:
            raise ValueError(f"{text!r} is after the end of {era} ({ERA_NEXT_START[era]})")
        iso = date.isoformat()
    lunisolar = year < LUNISOLAR_BEFORE.year or (iso is not None and dt.date.fromisoformat(iso) < LUNISOLAR_BEFORE)
    if iso and not lunisolar:
        english = f"{d} {MONTHS_EN[m - 1]} {year}"
    elif m and d:
        english = f"{year} (lunisolar {m}/{d})"
    else:
        english = str(year)
    return ParsedDate(text, era, era_year, year, m, d, iso, lunisolar, english)


def parse_date(text: str) -> ParsedDate:
    """Parse the first date in `text`. Raises ValueError if none resolves."""
    found = find_dates(text)
    if not found:
        raise ValueError(f"no valid date in {text!r}")
    return found[0]


def find_dates(text: str) -> list[ParsedDate]:
    """Every date in `text` that resolves; matches that don't resolve are skipped."""
    text = unicodedata.normalize("NFKC", text)
    out = []
    for m in ERA_RE.finditer(text):
        try:
            ey = parse_number(m.group("y"))
            year = ERA_OFFSET[m.group("era")] + ey
            mo = parse_number(m.group("m")) if m.group("m") else None
            d = parse_number(m.group("d")) if m.group("d") else None
            out.append((m.start(), _build(m.group(0), m.group("era"), ey, year, mo, d)))
        except ValueError:
            continue
    for m in WESTERN_RE.finditer(text):
        try:
            year = parse_number(m.group("y"))
            mo = parse_number(m.group("m")) if m.group("m") else None
            d = parse_number(m.group("d")) if m.group("d") else None
            out.append((m.start(), _build(m.group(0), None, None, year, mo, d)))
        except ValueError:
            continue
    return [p for _, p in sorted(out, key=lambda t: t[0])]


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    rc = 0
    for arg in argv:
        try:
            print(json.dumps(asdict(parse_date(arg)), ensure_ascii=False))
        except ValueError as e:
            print(json.dumps({"text": arg, "error": str(e)}, ensure_ascii=False))
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
