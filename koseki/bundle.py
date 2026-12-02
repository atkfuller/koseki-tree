"""Cross-page consistency over a whole koseki collection, focused on one register's pages.

    python -m koseki.bundle <pred_dir> <focus_page_id> [...]      # all pages in pred_dir are context

A person usually appears on several pages: in their own register, their parents', their
spouse's, often across families (a daughter marries into another household). The pages restate
the same birth dates, parents and events, so disagreements point at misreadings, and an event
read on one page is a fact about that person on every page. The report lists, for items that
touch a focus page:

  1. people matched on several pages: fields that disagree, events missing on some pages
  2. possible matches the strict rule did not merge (same given name, same father or a close
     birth date): usually one page misread a date or a parent
  3. reciprocal spouse events: a marriage/divorce read for one spouse but not the other
  4. people with a missing parent, with what other pages say about their siblings' mothers and
     the father's marriages
  5. sibling birth-order contradictions

Uses predictions only; never ground truth.
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

STRIP = re.compile(r"[亡\s　]")
SPOUSE_EVENTS = ("marriage", "divorce")


def clean(s: str | None) -> str:
    return STRIP.sub("", s or "")


def given_ja(full: str | None) -> str:
    """Drop a 2-character kanji surname if present (矢野平市 -> 平市); kana names pass through.
    Also drops a relationship prefix such as 長男平市 -> 平市."""
    s = re.sub(r"^(長|[一二三四五六七八九]+)?(男|女)", "", clean(full)) if re.match(r"^(長|[一二三四五六七八九])+(男|女).", clean(full)) else clean(full)
    return s[2:] if len(s) >= 4 and all("一" <= c <= "鿿" for c in s[:2]) else s


def load(pred_dir: Path, page_ids: list[str] | None = None) -> list[dict]:
    files = [pred_dir / f"{p}.json" for p in page_ids] if page_ids else sorted(pred_dir.glob("*.json"))
    rows = []
    for f in files:
        if not f.exists():
            continue
        for k, p in enumerate(json.loads(f.read_text()).get("people", [])):
            rows.append({"page": f.stem, "idx": k, **p})
    return rows


def same_person(a: dict, b: dict) -> bool:
    """Families reuse names, so a name match alone is not enough (docs/findings.md §2):
    same given name AND (same birth date, or same birth year and same father)."""
    if given_ja(a.get("name_ja")) != given_ja(b.get("name_ja")) or not given_ja(a.get("name_ja")):
        return False
    if a.get("birth_iso") and a.get("birth_iso") == b.get("birth_iso"):
        return True
    same_year = (a.get("birth_iso") or "x")[:4] == (b.get("birth_iso") or "y")[:4]
    fa, fb = given_ja(a.get("father_ja")), given_ja(b.get("father_ja"))
    return same_year and bool(fa) and fa == fb


def maybe_same(a: dict, b: dict) -> bool:
    """Looser: same given name and (same father, or birth years within 3 with the same month or
    day); or a differently read name with the same birth date and the same father."""
    fa, fb = given_ja(a.get("father_ja")), given_ja(b.get("father_ja"))
    if a.get("birth_iso") and a.get("birth_iso") == b.get("birth_iso") and fa and fa == fb:
        return True
    if given_ja(a.get("name_ja")) != given_ja(b.get("name_ja")) or not given_ja(a.get("name_ja")):
        return False
    if fa and fa == fb:
        return True
    da, db = a.get("birth_iso") or "", b.get("birth_iso") or ""
    if len(da) == 10 and len(db) == 10 and abs(int(da[:4]) - int(db[:4])) <= 3:
        return da[5:7] == db[5:7] or da[8:] == db[8:]
    return False


def cluster(rows: list[dict]) -> list[list[dict]]:
    clusters: list[list[dict]] = []
    for r in rows:
        hits = [c for c in clusters if any(same_person(r, m) for m in c)]
        if not hits:
            clusters.append([r])
            continue
        hits[0].append(r)
        for c in hits[1:]:  # r links two clusters: merge them
            hits[0].extend(c)
            clusters.remove(c)
    return clusters


COMPARE = {
    "name (given, ja)": lambda r: given_ja(r.get("name_ja")),
    "name_en": lambda r: r.get("name_en"),
    "birth_iso": lambda r: r.get("birth_iso"),
    "order/sex": lambda r: f"{r.get('order')} {r.get('sex')}",
    "father (given, ja)": lambda r: given_ja(r.get("father_ja")),
    "mother (given, ja)": lambda r: given_ja(r.get("mother_ja")),
}


def ev_set(p: dict) -> set[tuple[str, str]]:
    return {(e.get("type"), e.get("date_iso")) for e in p.get("events") or [] if e.get("date_iso")}


def reg_pages(page_id: str) -> list[str]:
    """Pages of the same register (manifest metadata only)."""
    from koseki.preprocess import pages
    rows = pages()
    reg = next((r["register_id"] for r in rows if r["page_id"] == page_id), None)
    return [r["page_id"] for r in rows if r["register_id"] == reg]


def ref(r: dict) -> str:
    return f"`{r['page']}`#{r['idx'] + 1}"


def who(r: dict) -> str:
    return f"{r.get('name_ja')} / {r.get('name_en')} b.{r.get('birth_iso')} (father {r.get('father_ja')}, mother {r.get('mother_ja')}) {ref(r)}"


def report(pred_dir: Path, focus: list[str], all_ids: list[str] | None = None) -> str:
    rows = load(pred_dir, all_ids)
    focus_set = set(focus)
    clusters = cluster(rows)
    cid = {(r["page"], r["idx"]): i for i, c in enumerate(clusters) for r in c}
    touches = lambda rs: any(r["page"] in focus_set for r in rs)  # noqa: E731
    L: list[str] = []
    counts = {}

    L.append("## 1. Same person on several pages")
    n = 0
    for c in clusters:
        if len({r["page"] for r in c}) < 2 or not touches(c):
            continue
        item = [f"- {c[0].get('name_ja')} / {c[0].get('name_en')} — on " + ", ".join(ref(r) for r in c)]
        for f, get in COMPARE.items():
            vals = {ref(r): get(r) for r in c}
            if len({json.dumps(v, ensure_ascii=False) for v in vals.values()}) > 1:
                item.append(f"  - **{f} differs**: " + "; ".join(f"{pg}: {v}" for pg, v in vals.items()))
        allev = set().union(*(ev_set(r) for r in c))
        for r in c:
            missing = allev - ev_set(r)
            if missing and r["page"] in focus_set:
                src = {e: [ref(o) for o in c if e in ev_set(o)] for e in missing}
                item.append(f"  - events missing on {ref(r)}: " +
                            "; ".join(f"{t} {d} (read on {', '.join(src[(t, d)])})" for t, d in sorted(missing)))
        if len(item) > 1:
            L += item
            n += 1
    counts["same person with disagreements or missing events"] = n
    if not n:
        L.append("- none")

    L.append("")
    L.append("## 2. Possibly the same person (not merged: check birth date / parents on each page)")
    n = 0
    seen = set()
    for i, a in enumerate(clusters):
        for j in range(i + 1, len(clusters)):
            b = clusters[j]
            if not touches(a + b) or (i, j) in seen:
                continue
            if any(maybe_same(x, y) for x in a for y in b):
                seen.add((i, j))
                L.append(f"- {a[0].get('name_ja')} / {b[0].get('name_ja')}:")
                L += [f"  - {who(r)}" for r in a + b]
                n += 1
    counts["possible matches"] = n
    if not n:
        L.append("- none")

    L.append("")
    L.append("## 3. Marriage/divorce read for one spouse but not the other")
    n = 0
    by_page = defaultdict(list)
    for r in rows:
        by_page[r["page"]].append(r)
    for r in rows:
        for e in r.get("events") or []:
            if e.get("type") not in SPOUSE_EVENTS or not e.get("date_iso") or not e.get("spouse_ja"):
                continue
            sg = given_ja(e["spouse_ja"])
            spouses = [s for s in by_page[r["page"]] if s is not r and sg and given_ja(s.get("name_ja")) == sg]
            if not spouses:  # spouse's own entry on another page of the same register
                spouses = [s for pg in reg_pages(r["page"]) for s in by_page[pg]
                           if pg != r["page"] and sg and given_ja(s.get("name_ja")) == sg]
            if not spouses:
                continue
            for s in clusters[cid[(spouses[0]["page"], spouses[0]["idx"])]]:
                if s["page"] in focus_set and (e["type"], e["date_iso"]) not in ev_set(s):
                    L.append(f"- {ref(s)} {s.get('name_ja')} / {s.get('name_en')}: no {e['type']} {e['date_iso']}, "
                             f"but {ref(r)} {r.get('name_ja')} has it with spouse {e['spouse_ja']}")
                    n += 1
    counts["one-sided spouse events"] = n
    if not n:
        L.append("- none")

    L.append("")
    L.append("## 4. Missing parent")
    n = 0
    for r in rows:
        if r["page"] not in focus_set or (r.get("father_ja") and r.get("mother_ja")):
            continue
        same = clusters[cid[(r["page"], r["idx"])]]
        elsewhere = {f"{given_ja(o.get('father_ja'))} & {given_ja(o.get('mother_ja'))}" for o in same if o is not r}
        fg = given_ja(r.get("father_ja"))
        sibs = [o for o in rows if fg and given_ja(o.get("father_ja")) == fg and o.get("mother_ja")
                and cid[(o["page"], o["idx"])] != cid[(r["page"], r["idx"])]]
        mothers = defaultdict(list)
        for o in sibs:
            mothers[given_ja(o["mother_ja"])].append(f"{o.get('name_ja')} b.{o.get('birth_iso')}")
        fathers = [o for o in rows if fg and given_ja(o.get("name_ja")) == fg and o["page"] == r["page"]]
        fev = sorted({(e.get("date_iso"), e.get("type"), e.get("spouse_ja")) for f in fathers
                      for e in f.get("events") or [] if e.get("type") in SPOUSE_EVENTS and e.get("date_iso")})
        wives = sorted({(e.get("date_iso"), e.get("type"), s.get("name_ja")) for s in by_page[r["page"]]
                        for e in s.get("events") or [] if e.get("type") in SPOUSE_EVENTS and e.get("date_iso")
                        and fg and given_ja(e.get("spouse_ja")) == fg})
        line = [f"- {who(r)}"]
        if elsewhere - {"&"}:
            line.append(f"  - same person elsewhere: parents {sorted(elsewhere)}")
        if mothers:
            line.append("  - children of father " + fg + " with a mother read: " +
                        "; ".join(f"{m}: {', '.join(v[:6])}" for m, v in mothers.items()))
        if fev or wives:
            line.append("  - father's marriages/divorces read on this page: " +
                        "; ".join(f"{t} {d} ({sp})" for d, t, sp in sorted(set(fev) | set(wives))))
        if len(line) > 1:
            L += line
            n += 1
    counts["missing parents with evidence elsewhere"] = n
    if not n:
        L.append("- none")

    L.append("")
    L.append("## 5. Sibling birth-order checks")
    sib = defaultdict(list)
    for c in clusters:
        r = c[0]
        if r.get("father_ja") and r.get("sex") in ("M", "F") and r.get("order") and r.get("birth_iso"):
            sib[(given_ja(r.get("father_ja")), r["sex"])].append(c)
    n = 0
    for (father, sex), kids in sib.items():
        if not any(touches(c) for c in kids):
            continue
        kids = sorted((c[0] for c in kids), key=lambda r: r["birth_iso"])
        orders = [k["order"] for k in kids]
        if orders != sorted(orders) or len(set(orders)) != len(orders):
            n += 1
            L.append(f"- father {father}, {'sons' if sex == 'M' else 'daughters'} by birth date: " +
                     "; ".join(f"{k.get('name_ja')} b.{k['birth_iso']} order {k['order']} ({ref(k)})" for k in kids))
    counts["sibling-order contradictions"] = n
    if not n:
        L.append("- none")

    head = [f"# Bundle consistency for {len(focus)} focus pages ({len(rows)} person entries on "
            f"{len({r['page'] for r in rows})} pages in the collection)", "",
            "; ".join(f"{v} {k}" for k, v in counts.items()) + ".", ""]
    return "\n".join(head + L) + "\n"


if __name__ == "__main__":
    print(report(Path(sys.argv[1]), sys.argv[2:]))
