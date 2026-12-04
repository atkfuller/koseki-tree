"""Family tree from the translation output: records -> people (nodes) + relationships (edges).

    python -m koseki.tree build [runs/<run>] [--mentions runs/<run>] [--judge runs/<run>] [--decisions <file>]
        default run: the best run (it07_bundle_v2); decisions default: tree/identity-decisions.json

Every uncertain "is this the same person?" choice (merges where pages disagree, near misses,
mothers matched to the father's wife, spouses or parents written differently, people named in
the text) is written with both sides laid out to tree/identity_questions.json. The AI judge
(koseki.judge) answers them; the build follows its verdicts, and a person's own answers in
--decisions take precedence. Age / date problems still left (koseki.checks) are flagged.

Writes tree/ (gitignored: real names):
  records.json  every person entry read on every page, one clean record each, with its source
  tree.json     people (one node per real person, entries on several pages merged), parent and
                spouse relationships, couples ("families") and a list of things to check
  tree.ged      the same as GEDCOM 5.5.1 (UTF-8), for Ancestry / MyHeritage / Gramps
  index.html + data.js   the tree viewer (see pipeline/tree/index.html)

How people are matched (merge and flag):
  - same given name AND (same birth date, or same birth year and same father)      -> merged
  - same given name and same father, births within 3 years; or the same birth date
    and the same father with the name read differently                            -> merged + flagged
  never merged: different sex, or two entries on one page with different births.
People named only as a father or mother (no entry of their own) become stub nodes, shared by
siblings. Parents are resolved to the most plausible person (right sex and age, same page /
register / family first; for a mother, the father's wife first). Spouses come from marriage /
divorce records naming the spouse, role labels (妻 of 戸主, 弟妻 of 弟 ...) and from a child's two
parents.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

from koseki.dates import find_dates
from koseki.preprocess import DATA, ROOT, pages

OUT = DATA / "tree"
DEFAULT_RUN = DATA / "runs" / "it07_bundle_v2"
VARIANTS = str.maketrans({"髙": "高", "實": "実", "國": "国", "藏": "蔵", "澤": "沢", "邊": "辺", "齋": "斎",
                          "龍": "竜", "濱": "浜", "廣": "広", "榮": "栄", "壽": "寿", "ヱ": "エ", "ヰ": "イ",
                          "ヲ": "オ", "籠": "篭"})
SPOUSE_ROLES = {"妻": "戸主", "母": "父", "祖母": "祖父", "夫": "妻"}
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


# ---------------------------------------------------------------- records
def clean(s) -> str:
    return re.sub(r"[亡\s　]", "", s or "")


def given_ja(full) -> str:
    s = clean(full)
    if re.match(r"^(長|[一二三四五六七八九弐参])+(男|女).", s):  # 長男平市 -> 平市
        s = re.sub(r"^(長|[一二三四五六七八九弐参])+(男|女)", "", s)
    return s[2:] if len(s) >= 4 and all("一" <= c <= "鿿" for c in s[:2]) else s


def norm(s) -> str:
    return given_ja(s).translate(VARIANTS)


def full_ja(s) -> str:
    """Whole name (surname kept), for matching people named in full in different records."""
    return clean(s).translate(VARIANTS)


def surname_ja(full) -> str | None:
    s = clean(full)
    return s[:2] if len(s) >= 4 and all("一" <= c <= "鿿" for c in s[:2]) else None


def export_records(run: Path) -> list[dict]:
    meta = {r["page_id"]: r for r in pages()}
    recs = []
    for f in sorted((run / "pred").glob("*.json")):
        d = json.loads(f.read_text())
        m = meta.get(f.stem, {})
        for k, p in enumerate(p for p in d.get("people", []) if isinstance(p, dict)):
            recs.append({
                "record_id": f"{f.stem}#{k + 1}", "page_id": f.stem, "register_id": m.get("register_id"),
                "family": m.get("family"), "head_of_household": d.get("head_of_household"),
                "address": d.get("address"), "role_ja": p.get("panel_label_ja"),
                "name_ja": p.get("name_ja"), "name_en": p.get("name_en"), "sex": p.get("sex"),
                "birth_ja": p.get("birth_ja"), "birth_iso": p.get("birth_iso"),
                "relationship_ja": p.get("relationship_ja"), "relationship_en": p.get("relationship_en"),
                # 続柄 written as just 男 / 女 has no number: the order is unknown, not "1st"
                "order": None if (p.get("relationship_ja") or "").strip() in ("男", "女") else p.get("order"),
                "father_ja": p.get("father_ja"), "father_en": p.get("father_en"),
                "mother_ja": p.get("mother_ja"), "mother_en": p.get("mother_en"),
                "parents_surname_en": p.get("parents_surname_en"),
                "events": [{k2: e.get(k2) for k2 in ("type", "date_ja", "date_iso", "spouse_ja", "spouse_en",
                                                      "text_ja", "text_en", "source_page")} for e in p.get("events") or []],
                "life_story_en": p.get("life_story_en"), "removed_from_register": p.get("removed_from_register"),
                "uncertain": p.get("uncertain") or [],
            })
    return recs


# ---------------------------------------------------------------- matching
class DSU:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


MIN_MARRIAGE_AGE = 13   # younger than this at a recorded wedding: a namesake, not the spouse


def _year(r) -> int | None:
    return int(r["birth_iso"][:4]) if r.get("birth_iso") else None


def _match(a: dict, b: dict) -> str | None:
    """'strict' | 'loose' | None, for two records."""
    if a["sex"] and b["sex"] and a["sex"] != b["sex"]:
        return None
    if a["page_id"] == b["page_id"] and a.get("birth_iso") != b.get("birth_iso"):
        return None
    na, nb = norm(a["name_ja"]), norm(b["name_ja"])
    fa, fb = norm(a["father_ja"]), norm(b["father_ja"])
    ya, yb = _year(a), _year(b)
    if na and na == nb:
        if a.get("birth_iso") and a["birth_iso"] == b.get("birth_iso"):
            return "strict"
        if ya and ya == yb and fa and fa == fb:
            return "strict"
        if fa and fa == fb and ya and yb and abs(ya - yb) <= 3:
            return "loose"
        if ya and yb and abs(ya - yb) <= 3 and (a["birth_iso"][5:7] == b["birth_iso"][5:7] or a["birth_iso"][8:] == b["birth_iso"][8:]) \
                and a["family"] == b["family"]:
            return "loose"
        return None
    if a.get("birth_iso") and a["birth_iso"] == b.get("birth_iso") and fa and fa == fb:
        return "loose"  # same person, name read differently on one page
    return None


def _one_apart(a: str, b: str) -> bool:
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) <= 1


def _near(a: dict, b: dict) -> bool:
    """Not matched by the merge rules, but possibly one person (for human review): same parent,
    same sex, births within 3 years, and the names one character apart, the same birth date, or
    the same birth order. Twins and look-alike sibling names land here too, so a person decides."""
    if (a["sex"] and b["sex"] and a["sex"] != b["sex"]) or not (a.get("birth_iso") and b.get("birth_iso")):
        return False
    if a["page_id"] == b["page_id"] or abs(_year(a) - _year(b)) > 3:
        return False
    fa, ma = norm(a["father_ja"]), norm(a["mother_ja"])
    if not ((fa and fa == norm(b["father_ja"])) or (ma and ma == norm(b["mother_ja"]))):
        return False
    na, nb = norm(a["name_ja"]), norm(b["name_ja"])
    return bool((na and nb and _one_apart(na, nb)) or a["birth_iso"] == b["birth_iso"]
                or (a.get("order") and a.get("order") == b.get("order") and _year(a) == _year(b)))


def _near_wide(a: dict, b: dict) -> bool:
    """The wider net for possible matches (the AI judge decides; see koseki.judge):
    same sex, not on one page, births within 6 years (or one unknown), the same father or mother
    (or the same register and birth date), and given names one character apart (two for names
    longer than three characters) or the same birth date."""
    if (a["sex"] and b["sex"] and a["sex"] != b["sex"]) or a["page_id"] == b["page_id"]:
        return False
    if a.get("birth_iso") and b.get("birth_iso") and abs(_year(a) - _year(b)) > 6:
        return False
    same_birth = bool(a.get("birth_iso") and a["birth_iso"] == b.get("birth_iso"))
    fa, ma = norm(a["father_ja"]), norm(a["mother_ja"])
    if not ((fa and fa == norm(b["father_ja"])) or (ma and ma == norm(b["mother_ja"]))
            or (a.get("register_id") == b.get("register_id") and same_birth)):
        return False
    na, nb = norm(a["name_ja"]), norm(b["name_ja"])
    if not na or not nb:
        return False
    # most given names are two characters: allow one difference for short names, two for longer
    return _lev(na, nb) <= (1 if max(len(na), len(nb)) <= 3 else 2) or same_birth


def _lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def _pair(a: dict, b: dict) -> str:
    return "records|" + "|".join(sorted((a["record_id"], b["record_id"])))


def decision_of(decisions: dict, key: str) -> str | None:
    d = decisions.get(key)
    d = d.get("decision") if isinstance(d, dict) else d
    return d if d in ("same", "different") else None


def resolve(recs: list[dict], extra: tuple = (), _second: bool = False,
            decisions: dict | None = None, cands: dict | None = None) -> dict:
    """Records -> people. Every uncertain "is this the same person?" choice goes through
    decide(): it is recorded in `cands` (the identity questions the AI judge answers, see
    koseki.judge) and follows a decision in `decisions` (a person's answer or the judge's verdict)."""
    decisions = decisions or {}
    cands = {} if cands is None else cands

    def decide(key, default, **info):
        c = cands.setdefault(key, {"key": key, "default": default, **info})
        for k in ("child_records",):
            if k in info:
                c[k] = sorted(set(c.get(k, [])) | set(info[k]))
        d = decision_of(decisions, key)
        return default if d is None else d == "same"

    n = len(recs)
    dsu = DSU(n)
    loose = list(extra)
    for i, j in extra:
        dsu.union(i, j)
    for i in range(n):
        for j in range(i + 1, n):
            m = _match(recs[i], recs[j])
            if m == "strict":
                a, b = recs[i], recs[j]
                if a.get("birth_iso") and b.get("birth_iso") and a["birth_iso"] != b["birth_iso"]:
                    # same name, year and father, but the pages disagree on the day: a person checks
                    if not decide(_pair(a, b), True, kind="merge", records=[a["record_id"], b["record_id"]]):
                        continue
                dsu.union(i, j)
    for i in range(n):
        for j in range(i + 1, n):
            if dsu.find(i) != dsu.find(j) and _match(recs[i], recs[j]) == "loose":
                if decide(_pair(recs[i], recs[j]), True, kind="merge", records=[recs[i]["record_id"], recs[j]["record_id"]]):
                    dsu.union(i, j)
                    loose.append((i, j))
    # one question per pair of people (a person with two entries is asked about once), keyed by
    # each person's first entry so the key stays the same from build to build
    first = {}
    for i in range(n):
        c = dsu.find(i)
        if c not in first or recs[i]["record_id"] < recs[first[c]]["record_id"]:
            first[c] = i
    asked = set()
    for i in range(n):
        for j in range(i + 1, n):
            ci, cj = dsu.find(i), dsu.find(j)
            if ci != cj and frozenset((ci, cj)) not in asked and _near_wide(recs[i], recs[j]):
                asked.add(frozenset((ci, cj)))
                a, b = recs[first[ci]], recs[first[cj]]
                if decide(_pair(a, b), False, kind="possible", records=[a["record_id"], b["record_id"]],
                          close=_near(recs[i], recs[j])):
                    dsu.union(i, j)
                    loose.append((i, j))
    groups = defaultdict(list)
    for i in range(n):
        groups[dsu.find(i)].append(i)
    people = []
    rec_person = {}
    for gi, members in enumerate(sorted(groups.values(), key=lambda g: min(g))):
        pid = f"P{gi + 1:03d}"
        for i in members:
            rec_person[i] = pid
        people.append({"id": pid, "records": members})
    by_id = {p["id"]: p for p in people}

    def anchor(pid):
        """A stable name for a person across builds: their first record, or how they are named."""
        p = by_id[pid]
        if p.get("mention"):
            return "M:" + full_ja(p["mention"]["name_ja"])
        if p.get("stub"):
            return "S:" + "|".join(str(x) for x in p["stub"]["key"])
        return min(recs[i]["record_id"] for i in p["records"])

    flags: list[dict] = []
    for i, j in loose:
        a, b = recs[i], recs[j]
        if decision_of(decisions, _pair(a, b)) == "same":
            continue  # confirmed by a reviewer: no longer something to check
        flags.append({"person": rec_person[i], "kind": "merge",
                      "message": f"Merged {a['record_id']} ({a['name_ja']}, b. {a['birth_iso']}, father {a['father_ja']}) "
                                 f"with {b['record_id']} ({b['name_ja']}, b. {b['birth_iso']}, father {b['father_ja']}): "
                                 f"probably the same person, but the pages disagree."})

    # where each person appears
    pages_of = {p["id"]: {recs[i]["page_id"] for i in p["records"]} for p in people}
    regs_of = {p["id"]: {recs[i]["register_id"] for i in p["records"]} for p in people}
    fams_of = {p["id"]: {recs[i]["family"] for i in p["records"]} for p in people}

    def summary(p):
        rs = [recs[i] for i in p["records"]]
        sex = Counter(r["sex"] for r in rs if r["sex"]).most_common(1)
        years = [_year(r) for r in rs if _year(r)]
        return {"sex": sex[0][0] if sex else None, "year": Counter(years).most_common(1)[0][0] if years else None,
                "names": {norm(r["name_ja"]) for r in rs} | {norm(r["name_ja"]).translate(VARIANTS) for r in rs}}

    S = {p["id"]: summary(p) for p in people}

    # ---- spouses
    spouse_pairs: dict[frozenset, dict] = {}

    def add_spouse(a, b, source, event=None):
        if a == b or not a or not b:
            return
        if S[a]["sex"] and S[b]["sex"] and S[a]["sex"] == S[b]["sex"]:
            return
        k = frozenset((a, b))
        sp = spouse_pairs.setdefault(k, {"people": sorted(k), "sources": set(), "events": {}})
        sp["sources"].add(source)
        if event and event.get("date_iso"):
            sp["events"].setdefault(event["type"], set()).add(event["date_iso"])

    page_recs = defaultdict(list)
    for i, r in enumerate(recs):
        page_recs[r["page_id"]].append(i)

    def find_on_pages(name, page_ids, sex=None, exclude=None, married=None):
        # married: the wedding date, when known. Someone who would have been a child then is not
        # the spouse, only a namesake (a grandson named after his grandfather, say).
        wed = int(married[:4]) if married else None
        hits = {rec_person[i] for pg in page_ids for i in page_recs[pg]
                if norm(recs[i]["name_ja"]) == norm(name) and rec_person[i] != exclude
                and (not sex or not recs[i]["sex"] or recs[i]["sex"] == sex)
                and not (wed and _year(recs[i]) and wed - _year(recs[i]) < MIN_MARRIAGE_AGE)}
        return hits

    reg_pages = defaultdict(set)
    for r in recs:
        reg_pages[r["register_id"]].add(r["page_id"])
    for i, r in enumerate(recs):
        me = rec_person[i]
        opp = {"M": "F", "F": "M"}.get(r["sex"])
        for e in r["events"]:
            if e["type"] in ("marriage", "divorce") and e.get("spouse_ja"):
                when = e.get("date_iso") if e["type"] == "marriage" else None
                hits = find_on_pages(e["spouse_ja"], [r["page_id"]], opp, me, when) or \
                    find_on_pages(e["spouse_ja"], reg_pages[r["register_id"]], opp, me, when)
                if len(hits) == 1:
                    add_spouse(me, hits.pop(), r["record_id"], e)
        # Only unambiguous role pairs (妻 of the 戸主 ...): a 弟妻 on a page is often the wife of a
        # brother whose own entry is on another page, so "the 弟 on this page" is not reliable.
        role = r["role_ja"] or ""
        target = SPOUSE_ROLES.get(role)
        if target:
            hits = {rec_person[j] for j in page_recs[r["page_id"]] if recs[j]["role_ja"] == target}
            if len(hits) == 1:
                add_spouse(me, hits.pop(), f"{r['record_id']} (role {role})")

    def spouses_of(pid):
        return {x for k in spouse_pairs for x in k if pid in k and x != pid}

    # Two entries recorded as the wife (or husband) of the same person, with the same name and a
    # birth year within 3, are one person whose dates were misread on one page: merge and flag.
    if not _second:
        dups = []
        for p in people:
            sp = sorted(spouses_of(p["id"]))
            for a in range(len(sp)):
                for b in range(a + 1, len(sp)):
                    x, y = sp[a], sp[b]
                    if S[x]["names"] & S[y]["names"] and S[x]["sex"] == S[y]["sex"] and \
                            S[x]["year"] and S[y]["year"] and abs(S[x]["year"] - S[y]["year"]) <= 3:
                        rx, ry = by_id[x]["records"][0], by_id[y]["records"][0]
                        if decide(_pair(recs[rx], recs[ry]), True, kind="spouse_dup",
                                  records=[recs[rx]["record_id"], recs[ry]["record_id"]], partner=anchor(p["id"])):
                            dups.append((rx, ry))
        if dups:
            return resolve(recs, tuple(extra) + tuple(dups), _second=True, decisions=decisions, cands=cands)

    # ---- spouses named only in a marriage / divorce record (a daughter who married out, ...):
    # each becomes a person, shared when the same full name recurs, so that a husband named in one
    # record and as the father on another page is one node.
    mentions: dict[tuple, str] = {}
    for i, r in enumerate(recs):
        me = rec_person[i]
        for e in r["events"]:
            sj = clean(e.get("spouse_ja"))
            if e.get("type") not in ("marriage", "divorce") or not sj or re.search(r"[…□?？]", sj):
                continue
            if any(norm(sj) in S[s]["names"] for s in spouses_of(me)):
                continue
            same_date = sorted(s for s in spouses_of(me) if e.get("date_iso")
                               and e["date_iso"] in spouse_pairs[frozenset((me, s))]["events"].get(e["type"], set()))
            if same_date and decide(f"spouse|{anchor(me)}|{full_ja(sj)}|{anchor(same_date[0])}", True, kind="spouse_name",
                                    record=r["record_id"], name=sj, name_en=e.get("spouse_en"), event=e["type"],
                                    date=e.get("date_iso"), partner=anchor(me), person=anchor(same_date[0])):
                continue  # the same marriage, recorded under a differently read name: already linked
            key = (full_ja(sj),) if surname_ja(sj) else (full_ja(sj), me)
            if key not in mentions:
                mid = f"M{len(mentions) + 1:03d}"
                mentions[key] = mid
                sex = {"M": "F", "F": "M"}.get(S[me]["sex"])
                S[mid] = {"sex": sex, "year": None, "names": {norm(sj)}}
                people.append({"id": mid, "records": [], "mention": {
                    "name_ja": sj, "name_en": e.get("spouse_en"), "sex": sex, "sources": [r["record_id"]]}})
                pages_of[mid], regs_of[mid], fams_of[mid] = set(), set(), {r["family"]}
            else:
                by_mid = next(p for p in people if p["id"] == mentions[key])
                by_mid["mention"]["sources"].append(r["record_id"])
            add_spouse(me, mentions[key], r["record_id"], e)
    by_id = {p["id"]: p for p in people}

    def death_of(pid):
        ds = [e["date_iso"] for i in by_id[pid]["records"] for e in recs[i]["events"]
              if e.get("type") == "death" and e.get("date_iso")]
        return min(ds) if ds else None

    def label(pid):
        p = by_id[pid]
        if p.get("mention"):
            return p["mention"]["name_ja"]
        if p.get("stub"):
            return p["stub"]["name_ja"]
        return recs[p["records"][0]]["name_ja"]

    def wife_at_birth(fid, name, birth, child, r):
        """The father's wife when the child was born. Wives often appear under different surnames
        (birth name on one page, married name on another) and their given name can be misread, so
        after an exact name match, the marriage dates decide: the wife married before the birth and
        not yet divorced or dead; if several, the most recent marriage."""
        wives = [w for w in spouses_of(fid) if w != child and S[w]["sex"] in ("F", None)]
        if not wives:
            return None
        named = [w for w in wives if clean(name) and norm(name) in S[w]["names"]]
        if len(named) == 1:
            return named[0]
        if not birth:
            return None
        cover = []
        for w in wives:
            ev = spouse_pairs[frozenset((fid, w))]["events"]
            start = min(ev.get("marriage", []) or [""])
            ends = sorted(ev.get("divorce", [])) + ([death_of(w)] if death_of(w) else [])
            end = min(ends) if ends else None
            if start <= birth and (end is None or birth <= end):
                cover.append((start, w))
        cover.sort()
        if not cover or (len(cover) > 1 and cover[-1][0] == cover[-2][0]):
            return None
        w = cover[-1][1]
        mkey = f"mother|{anchor(fid)}|{norm(name) or '-'}|{anchor(w)}"
        if not decide(mkey, True, kind="mother", name=clean(name),
                      father=anchor(fid), person=anchor(w), child_records=[r["record_id"]]):
            return None
        if decision_of(decisions, mkey) == "same":
            return w  # confirmed by a reviewer: nothing left to check
        said = f"Mother's name read as {clean(name)}" if clean(name) else "Mother not recorded"
        flags.append({"person": child, "kind": "parent",
                      "message": f"{said}; taken to be {label(w)}, the father's wife when the child was born ({birth})."})
        return w

    # ---- parents
    stubs: dict[tuple, str] = {}
    parent_votes = defaultdict(lambda: {"father": Counter(), "mother": Counter()})

    def resolve_parent(i, which):
        r = recs[i]
        name = r[f"{which}_ja"]
        sex = "M" if which == "father" else "F"
        child = rec_person[i]
        if which == "mother":
            fv = parent_votes[child]["father"]
            if fv:
                w = wife_at_birth(fv.most_common(1)[0][0], name, r.get("birth_iso"), child, r)
                if w:
                    return w
        if not clean(name):
            return None
        y = _year(r)
        best, best_score = [], -1
        for p in people:
            q = p["id"]
            if p.get("stub") or q == child or norm(name) not in S[q]["names"] or (S[q]["sex"] and S[q]["sex"] != sex):
                continue  # stubs are shared only through their key (same name, family and other parent)
            if p.get("mention"):
                if not (surname_ja(name) and full_ja(name) == full_ja(p["mention"]["name_ja"])):
                    continue  # a spouse named in a record is a parent only if named in full the same way
                if not decide(f"parentname|{which}|{full_ja(name)}|{anchor(q)}", True, kind="parent_name", name=clean(name),
                              which=which, person=anchor(q), child_records=[r["record_id"]]):
                    continue
            if y and S[q]["year"] and not (14 <= y - S[q]["year"] <= 70):
                continue
            score = 3 * (r["page_id"] in pages_of[q]) + 2 * (r["register_id"] in regs_of[q]) + (r["family"] in fams_of[q])
            if which == "mother":
                fv = parent_votes[child]["father"]
                if fv and fv.most_common(1)[0][0] in spouses_of(q):
                    score += 4
            if score > best_score:
                best, best_score = [q], score
            elif score == best_score:
                best.append(q)
        if len(best) == 1:
            return best[0]
        # a person named only as a parent: one stub per (name, surname or family, other parent)
        sur = surname_ja(name) or (r["parents_surname_en"] or r["family"])
        other = norm(r["father_ja"]) if which == "mother" else ""
        key = (which, norm(name), sur, other)
        if key not in stubs:
            sid = f"S{len(stubs) + 1:03d}"
            stubs[key] = sid
            en = r[f"{which}_en"] or ""
            S[sid] = {"sex": sex, "year": None, "names": {norm(name)}}
            people.append({"id": sid, "records": [], "stub": {"name_ja": clean(name), "given_en": en.split(" ")[0] if en else None,
                                                             "surname_en": r["parents_surname_en"], "sex": sex, "key": key}})
            pages_of[sid], regs_of[sid], fams_of[sid] = set(), set(), {r["family"]}
            if len(best) > 1:
                flags.append({"person": sid, "kind": "parent",
                              "message": f"{r['record_id']}: {which} {name} could be several people "
                                         f"({', '.join(best)}); kept as a separate person."})  # ids: names not final yet
        fams_of[stubs[key]].add(r["family"])  # a stub belongs to every family whose records name it
        return stubs[key]

    for which in ("father", "mother"):  # fathers first, so mothers can prefer the father's wife
        for i in range(n):
            q = resolve_parent(i, which)
            if q:
                parent_votes[rec_person[i]][which][q] += 1
    by_id = {p["id"]: p for p in people}

    def name_of(pid):
        p = by_id[pid]
        if p.get("stub"):
            return p["stub"]["name_ja"]
        rs = [recs[i] for i in p["records"]]
        nm = Counter(r["name_en"] or r["name_ja"] for r in rs).most_common(1)[0][0]
        b = Counter(r["birth_iso"] for r in rs if r["birth_iso"]).most_common(1)
        return f"{nm} (b. {b[0][0]})" if b else nm
    parent_of = {}
    for child, votes in parent_votes.items():
        for which in ("father", "mother"):
            if votes[which]:
                (top, c), *rest = votes[which].most_common()
                parent_of[(child, which)] = top
                if rest:
                    flags.append({"person": child, "kind": "parent",
                                  "message": f"Pages disagree about the {which}: " +
                                             ", ".join(f"{name_of(q)} ({k} page{'s' if k > 1 else ''})" for q, k in votes[which].most_common())})
    for child in {c for c, _ in parent_of}:
        f, m = parent_of.get((child, "father")), parent_of.get((child, "mother"))
        if f and m:
            add_spouse(f, m, f"parents of {child}")

    # ---- people nodes
    nodes = []
    for p in people:
        rs = [recs[i] for i in p["records"]]
        if p.get("mention"):
            m = p["mention"]
            nodes.append({"id": p["id"], "anchor": anchor(p["id"]), "stub": True, "kind": "mentioned", "name_en": m["name_en"], "name_ja": m["name_ja"],
                          "sex": m["sex"], "birth": None, "death": None, "events": [], "sources": [],
                          "mentioned_in": sorted(set(m["sources"])), "families": sorted(fams_of[p["id"]]),
                          "life_story_en": None, "notes": [], "flags": []})
            continue
        if not rs:
            st = p["stub"]
            # A mother named only as a parent is recorded under her married surname; her birth
            # surname is unknown, so only her given name is used (the married name is kept apart).
            sur = st["surname_en"] if st["sex"] == "M" else None
            nodes.append({"id": p["id"], "anchor": anchor(p["id"]), "stub": True, "kind": "parent_only",
                          "name_en": " ".join(x for x in (st["given_en"], sur) if x) or None,
                          "name_ja": st["name_ja"], "sex": st["sex"], "birth": None, "death": None, "events": [],
                          "sources": [], "families": sorted(fams_of[p["id"]]), "life_story_en": None, "notes": [],
                          "flags": []})
            continue
        own = sorted(rs, key=lambda r: (r["role_ja"] in ("父", "母", "祖父", "祖母"), -len(r.get("life_story_en") or "")))
        name_en = Counter(r["name_en"] for r in rs if r["name_en"]).most_common(1)
        name_ja = Counter(clean(r["name_ja"]) for r in rs if r["name_ja"]).most_common()
        births = Counter((r["birth_iso"], r["birth_ja"]) for r in rs if r["birth_iso"])
        node_flags = []
        birth = None
        if births:
            isos = Counter(iso for iso, _ in births.elements())
            iso = isos.most_common(1)[0][0]
            ja = next(j for i2, j in births if i2 == iso)
            pd = find_dates(ja or "")
            birth = {"iso": iso, "ja": ja, "lunisolar": bool(pd and pd[0].lunisolar),
                     "sources": [r["record_id"] for r in rs if r["birth_iso"] == iso]}
            if len(isos) > 1:
                birth["other_readings"] = {i2: [r["record_id"] for r in rs if r["birth_iso"] == i2] for i2 in isos if i2 != iso}
                node_flags.append("Pages disagree about the birth date: " +
                                  "; ".join(f"{i2} ({len([r for r in rs if r['birth_iso'] == i2])})" for i2 in isos))
        evs = {}
        for r in rs:
            for e in r["events"]:
                if not e.get("date_iso") or e["type"] == "other":
                    continue
                k = (e["type"], e["date_iso"])
                ev = evs.setdefault(k, {"type": e["type"], "date_iso": e["date_iso"], "date_ja": e.get("date_ja"),
                                        "spouse_ja": e.get("spouse_ja"), "spouse_en": e.get("spouse_en"),
                                        "description": e.get("text_en"), "sources": []})
                ev["sources"].append(r["record_id"])
        events = sorted(evs.values(), key=lambda e: e["date_iso"])
        deaths = [e for e in events if e["type"] == "death"]
        if len({e["date_iso"][:4] for e in deaths}) > 1:
            node_flags.append("Pages disagree about the death date: " + ", ".join(e["date_iso"] for e in deaths))
        node = {"id": p["id"], "anchor": anchor(p["id"]), "stub": False, "kind": "entry",
                "name_en": name_en[0][0] if name_en else None, "name_ja": name_ja[0][0] if name_ja else None,
                "other_names_ja": [x for x, _ in name_ja[1:]],
                "sex": S[p["id"]]["sex"], "birth": birth,
                "death": {k: deaths[0][k] for k in ("date_iso", "date_ja", "sources")} if deaths else None,
                "events": events,
                "relationship_en": own[0]["relationship_en"], "birth_order": own[0]["order"],
                "sources": [{"record": r["record_id"], "page": r["page_id"], "register": r["register_id"],
                             "role_ja": r["role_ja"]} for r in rs],
                "families": sorted(fams_of[p["id"]]),
                "life_story_en": own[0]["life_story_en"],
                "notes": sorted({u for r in rs for u in r["uncertain"]}),
                "flags": node_flags}
        nodes.append(node)
    node_by = {x["id"]: x for x in nodes}
    for fl in flags:
        if fl["message"] not in node_by[fl["person"]]["flags"]:
            node_by[fl["person"]]["flags"].append(fl["message"])
    rels = [{"type": "parent", "parent": par, "child": child, "role": which}
            for (child, which), par in sorted(parent_of.items())]
    for k, sp in spouse_pairs.items():
        rels.append({"type": "spouse", "people": sp["people"],
                     "marriage": sorted(sp["events"].get("marriage", [])), "divorce": sorted(sp["events"].get("divorce", [])),
                     "sources": sorted(sp["sources"])})
    return finalize({"people": nodes, "relationships": rels, "identity_candidates": cands})


def _surname_en(name_en: str | None) -> str | None:
    parts = (name_en or "").split()
    return parts[-1] if len(parts) > 1 else None


def finalize(tree: dict) -> dict:
    """Derive every node's father / mother / spouses / children, the couples (GEDCOM families),
    married surnames and the review list from the relationship edges."""
    nodes, rels = tree["people"], tree["relationships"]
    node_by = {x["id"]: x for x in nodes}
    for x in nodes:
        x["father"] = x["mother"] = None
        x["spouses"], x["children"] = [], []
    for r in rels:
        if r["type"] == "parent":
            node_by[r["child"]][r["role"]] = r["parent"]
            node_by[r["parent"]]["children"].append(r["child"])
        elif r["type"] == "spouse":
            a, b = r["people"]
            node_by[a]["spouses"].append(b)
            node_by[b]["spouses"].append(a)
    for x in nodes:
        x["spouses"], x["children"] = sorted(set(x["spouses"])), sorted(set(x["children"]))
        # a wife keeps her birth name; the husbands' surnames she took are listed separately
        own = _surname_en(x.get("name_en"))
        x["married_surnames_en"] = sorted({s for h in x["spouses"] if (s := _surname_en(node_by[h].get("name_en")))
                                           and s != own}) if x.get("sex") == "F" else []
    spouse_rel = {frozenset(r["people"]): r for r in rels if r["type"] == "spouse"}
    fams = {}
    for x in nodes:
        f, m = x.get("father"), x.get("mother")
        if f or m:
            fams.setdefault((f, m), {"husband": f, "wife": m, "children": []})["children"].append(x["id"])
    for k, r in spouse_rel.items():
        a, b = r["people"]
        h, w = (a, b) if node_by[a]["sex"] == "M" or node_by[b]["sex"] == "F" else (b, a)
        fams.setdefault((h, w), {"husband": h, "wife": w, "children": []})
    families = []
    for i, ((h, w), fm) in enumerate(sorted(fams.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1])))):
        r = spouse_rel.get(frozenset((h, w))) if h and w else None
        families.append({"id": f"F{i + 1:03d}", **fm, "marriage": r["marriage"] if r else [],
                         "divorce": r["divorce"] if r else []})
    tree["families"] = families
    tree["to_review"] = [{"person": x["id"], "name": x["name_en"] or x["name_ja"], "issue": m}
                         for x in nodes for m in x["flags"]]
    return tree


# ---------------------------------------------------------------- people named only in the text
def add_mentions(tree: dict, mention_run: Path, decisions: dict | None = None,
                 id_anchor: dict | None = None) -> dict:
    """Add the people the mentions agents (koseki.mentions) found in the registers' running text.

    Each one is first matched to a person already in the tree (same full Japanese name, or the
    same given name as the spouse / parent / child it is said to be of), so nobody is added twice.
    Spouse and parent links become tree edges (a parent only when that parent is not already
    known); adoptive and other relations are kept as relationships shown in the details.
    """
    nodes, rels = tree["people"], tree["relationships"]
    by = {x["id"]: x for x in nodes}
    fam_of = {r["register_id"]: r["family"] for r in pages()}
    decisions = decisions or {}
    # The agents refer to people by the ids of the build they were shown (known/<register>.json).
    # Ids are renumbered when a reviewer merges or splits people, so translate them through each
    # person's anchor (first register entry, or how they are named) to the ids of this build.
    # Each register's agent saw its own known list, possibly from a different build (registers
    # added later), so ids are translated per register; `id_anchor` (this records' first build)
    # covers known lists written before they carried anchors.
    id_anchor = dict(id_anchor or {})
    reg_anchor: dict[str, dict] = {}
    for kf in sorted((mention_run / "known").glob("*.json")):
        # every id of the build that register's agent saw (agents also name people listed for a
        # neighbouring register), then its own list
        ids_f = mention_run / "ids" / kf.name
        reg_anchor[kf.stem] = {**(json.loads(ids_f.read_text()) if ids_f.exists() else {}),
                               **{k["id"]: k["anchor"] for k in json.loads(kf.read_text()) if k.get("anchor")}}
    now = {x.get("anchor"): x["id"] for x in nodes if x.get("anchor")}

    def cur(i, reg=None):
        if not i:
            return None
        amap = reg_anchor.get(reg) or {}
        a = amap.get(i) or (None if amap else id_anchor.get(i))
        return now.get(a) if a else (i if i in by and not amap and i not in id_anchor else None)

    def mapped(i, reg):
        return i in (reg_anchor.get(reg) or id_anchor) or i in by
    cands = tree.setdefault("identity_candidates", {})
    inferred = {}
    for kf in sorted((mention_run / "known").glob("*.json")):
        for k in json.loads(kf.read_text()):
            if k.get("kind") == "inferred":
                m = re.match(r"(\d+)", k.get("relationship_en") or "")
                inferred[(kf.stem, k["id"])] = {"father": cur((k.get("father") or "").split(" ")[0] or None, kf.stem),
                                                "mother": cur((k.get("mother") or "").split(" ")[0] or None, kf.stem),
                                                "order": int(m.group(1)) if m else None}
    found = []
    for f in sorted((mention_run / "pred").glob("*.json")):
        try:
            d = json.loads(f.read_text())
        except json.JSONDecodeError:
            continue
        reg = d.get("register") or f.stem
        for m in d.get("mentions", []):
            found.append((reg, m))
        for mr in d.get("missing_relations", []):
            if not cur(mr.get("from"), reg):
                continue  # names someone this build cannot place
            found.append((reg, {"key": None, "existing": cur(mr.get("from"), reg),
                                "relations": [{"type": mr.get("type"), "to": mr.get("to"), "detail": mr.get("evidence")}]}))
    for reg, m in found:  # every id the agents wrote -> this build's id (inferred ids stay as they are)
        for r in m.get("relations", []):
            if r.get("to") and (reg, r["to"]) not in inferred and mapped(r["to"], reg):
                r["to"] = cur(r["to"], reg)

    def role_of(m, r):
        sex = m.get("sex") or ("M" if re.search(r"\bfather\b", r.get("detail") or "", re.I) else
                               "F" if re.search(r"\bmother\b", r.get("detail") or "", re.I) else None)
        return {"M": "father", "F": "mother"}.get(sex)

    def existing(m):
        # The text names a parent for a child who already has one: a child has one father and one
        # mother, so it is the same person under another (or misread) name.
        for r in m.get("relations", []):
            t, role = by.get(r.get("to")), role_of(m, r)
            if r.get("type") == "parent" and t and role and t.get(role):
                par = by[t[role]]
                key = f"text|{full_ja(m.get('name_ja') or m.get('name_en'))}|{par.get('anchor')}"
                cands.setdefault(key, {"key": key, "default": True, "kind": "text", "name": m.get("name_ja"),
                                       "name_en": m.get("name_en"), "detail": r.get("detail"), "person": par.get("anchor"),
                                       "about": t.get("anchor"), "evidence": m.get("evidence") or []})
                if decision_of(decisions, key) == "different":
                    continue
                confirmed = decision_of(decisions, key) == "same"
                if (par.get("name_ja") or "") != (m.get("name_ja") or ""):
                    msg = (f"Also recorded as {m.get('name_ja')} ({m.get('name_en')}), "
                           f"{r.get('detail') or role} of {t.get('name_en') or t.get('name_ja')}.")
                    if msg not in par["flags"] and not confirmed:
                        par["flags"].append(msg)
                    par.setdefault("other_names_ja", [])
                    if m.get("name_ja") and m["name_ja"] not in par["other_names_ja"]:
                        par["other_names_ja"].append(m["name_ja"])
                return t[role]
        fj = full_ja(m.get("name_ja"))
        if fj and len(fj) >= 2:
            for x in nodes:
                if x.get("kind") != "inferred" and x.get("name_ja") and full_ja(x["name_ja"]) == fj:
                    return x["id"]
        for r in m.get("relations", []):
            t = by.get(r.get("to"))
            if not t or not m.get("name_ja"):
                continue
            near = {"spouse": t["spouses"], "parent": [t.get("father"), t.get("mother")], "child": t["children"]}.get(r.get("type"), [])
            for c in filter(None, near):
                if by[c].get("name_ja") and norm(by[c]["name_ja"]) == norm(m["name_ja"]):
                    return c
        return None

    ids, n = {}, 0
    tree.setdefault("other_named", [])
    for reg, m in found:
        if m.get("existing"):
            ids[(reg, None)] = m["existing"]
            continue
        if m.get("relations") and all(r.get("type") == "other" for r in m["relations"]):
            for r in m["relations"]:  # officials, reporters ...: named in someone's record, not family
                tree["other_named"].append({"name_ja": m.get("name_ja"), "name_en": m.get("name_en"),
                                            "person": r.get("to"), "detail": r.get("detail"),
                                            "records": [e.get("record") for e in m.get("evidence") or []]})
            continue
        hit = existing(m)
        if hit:
            ids[(reg, m["key"])] = hit
            continue
        n += 1
        nid = f"N{n:03d}"
        ids[(reg, m["key"])] = nid
        ev = m.get("evidence") or []
        node = {"id": nid, "anchor": "N:" + full_ja(m.get("name_ja") or m.get("name_en")), "stub": True, "kind": "mentioned",
                "name_en": m.get("name_en"), "name_ja": m.get("name_ja"),
                "sex": m.get("sex") if m.get("sex") in ("M", "F") else None, "birth": None, "death": None, "events": [],
                "sources": [], "mentioned_in": sorted({e.get("record") for e in ev if e.get("record")}),
                "families": [fam_of.get(reg, reg)], "life_story_en": None,
                "notes": [f"Named in {e.get('record')}: “{e.get('quote')}”" for e in ev][:4], "flags": []}
        nodes.append(node)
        by[nid] = node

    def has_parent(c, role):
        return any(r["type"] == "parent" and r["child"] == c and r["role"] == role for r in rels)

    def spouses(a, b):
        return any(r["type"] == "spouse" and set(r["people"]) == {a, b} for r in rels)

    for reg, m in found:
        me = ids.get((reg, m.get("key"))) if not m.get("existing") else m["existing"]
        if me not in by:
            continue
        if not m.get("existing") and by[me].get("kind") != "mentioned":
            # matched to someone already in the tree: keep where the text names them
            q = [e.get("record") for e in m.get("evidence") or [] if e.get("record")]
            by[me].setdefault("mentioned_in", [])
            by[me]["mentioned_in"] = sorted(set(by[me]["mentioned_in"]) | set(q))
        for r in m.get("relations", []):
            to, t = r.get("to"), r.get("type")
            to = ids.get((reg, to), to)
            if (reg, to) in inferred:  # the text names a child the tree had only inferred from birth order
                inf = inferred[(reg, to)]
                for role in ("father", "mother"):
                    if inf[role] in by and not has_parent(me, role):
                        rels.append({"type": "parent", "parent": inf[role], "child": me, "role": role, "from_text": True})
                if inf["order"] and not by[me].get("birth_order"):
                    by[me]["birth_order"] = inf["order"]
                continue
            if to not in by or to == me:
                continue
            if t == "spouse":
                if not spouses(me, to):
                    d = r.get("date_iso")
                    rels.append({"type": "spouse", "people": sorted([me, to]), "marriage": [d] if d else [], "divorce": [],
                                 "sources": ["text"], "from_text": True})
            elif t == "parent":
                role = role_of(m, r) if not m.get("existing") else {"M": "father", "F": "mother"}.get(by[me].get("sex"))
                if role and not has_parent(to, role):
                    rels.append({"type": "parent", "parent": me, "child": to, "role": role, "from_text": True})
                if r.get("order") and not by[to].get("birth_order"):
                    by[to]["birth_order"] = r["order"]
                elif not by[to].get("birth_order") and by[to].get("kind") == "mentioned":
                    o = re.search(r"\b(eldest|\d+)(?:st|nd|rd|th)? (son|daughter)", r.get("detail") or "", re.I)
                    if o:
                        by[to]["birth_order"] = 1 if o.group(1).lower() == "eldest" else int(o.group(1))
                        by[to]["sex"] = by[to].get("sex") or ("M" if o.group(2).lower() == "son" else "F")
            elif t == "child":
                role = {"M": "father", "F": "mother"}.get(by[to].get("sex"))
                if role and not has_parent(me, role):
                    rels.append({"type": "parent", "parent": to, "child": me, "role": role, "from_text": True})
                if r.get("order") and by[me].get("kind") == "mentioned" and not by[me].get("birth_order"):
                    by[me]["birth_order"] = r["order"]
            elif t == "sibling":
                for role in ("father", "mother"):
                    par = next((x["parent"] for x in rels if x["type"] == "parent" and x["child"] == to and x["role"] == role), None)
                    if par and not has_parent(me, role):
                        rels.append({"type": "parent", "parent": par, "child": me, "role": role, "from_text": True})
                rels.append({"type": "sibling", "people": [me, to], "detail": r.get("detail")})
            elif not any(x["type"] == t and x.get("from") == me and x.get("to") == to for x in rels):
                # adoptive_parent, adoptive_child, household_head, other: kept, shown in details
                rels.append({"type": t, "from": me, "to": to, "detail": r.get("detail"), "date_iso": r.get("date_iso")})
    return finalize(tree)


# ---------------------------------------------------------------- children inferred from 続柄
def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def infer_children(tree: dict) -> dict:
    """Add a placeholder for every child the birth order (続柄) implies but no record names.

    A 3rd daughter means a 1st and a 2nd daughter were born before her. Children are counted per
    father and sex (old registers number a man's children across his wives); if that gives two
    children the same number and they have different mothers, the register counted per mother
    (post-war style), so each mother's children are counted separately. Slots taken by a recorded
    child are not inferred. Placeholders get the parents the neighbouring siblings share, and a
    birth range from the siblings recorded just before and after them.
    """
    nodes = [x for x in tree["people"] if x.get("kind") != "inferred"]
    rels = [r for r in tree["relationships"] if not r.get("inferred")]
    by = {x["id"]: x for x in nodes}
    groups = defaultdict(list)
    for x in nodes:
        par = x.get("father") or x.get("mother")
        if par and x.get("sex") in ("M", "F") and isinstance(x.get("birth_order"), int) and x["birth_order"] > 0:
            groups[(par, x["sex"])].append(x)
    inferred, n = [], 0
    for (par, sex), kids in sorted(groups.items()):
        counts = Counter(k["birth_order"] for k in kids)
        sets = [kids]
        if any(c > 1 for c in counts.values()) and len({k.get("mother") for k in kids}) > 1:
            per = defaultdict(list)
            for k in kids:
                per[k.get("mother")].append(k)
            sets = list(per.values())
        kind = "son" if sex == "M" else "daughter"
        for g in sets:
            orders = Counter(k["birth_order"] for k in g)
            for o, c in orders.items():
                if c > 1:
                    for k in g:
                        if k["birth_order"] == o:
                            msg = f"{c} children of {by[par]['name_en'] or by[par]['name_ja']} are recorded as the {_ordinal(o)} {kind}."
                            if msg not in k["flags"]:
                                k["flags"].append(msg)
            mothers = {k.get("mother") for k in g}
            # brothers / sisters named in the text without a birth order fill the earliest gaps
            unordered = [x for x in nodes if x.get("sex") == sex and not x.get("birth_order")
                         and (x.get("father") or x.get("mother")) == par and x["id"] not in {k["id"] for k in g}]
            taken = 0
            for slot in range(1, max(orders) + 1):
                if slot in orders:
                    continue
                if taken < len(unordered):
                    u = unordered[taken]
                    taken += 1
                    note = f"Probably the {_ordinal(slot)} {kind} (the birth order leaves this place open)."
                    u.setdefault("notes", [])
                    if note not in u["notes"]:
                        u["notes"].append(note)
                    continue
                prev = max((k for k in g if k["birth_order"] < slot), key=lambda k: k["birth_order"], default=None)
                nxt = min((k for k in g if k["birth_order"] > slot), key=lambda k: k["birth_order"], default=None)
                if len(mothers) == 1:
                    mother = next(iter(mothers))
                elif prev and nxt and prev.get("mother") == nxt.get("mother"):
                    mother = prev.get("mother")
                else:
                    mother = None
                father = par if by[par].get("sex") == "M" or by[par]["id"] == (g[0].get("father")) else g[0].get("father")
                if by[par].get("sex") == "F" and not g[0].get("father"):
                    father, mother = None, par
                after = max((k["birth"]["iso"] for k in g if k["birth_order"] < slot and k.get("birth")), default=None)
                before = min((k["birth"]["iso"] for k in g if k["birth_order"] > slot and k.get("birth")), default=None)
                n += 1
                iid = f"I{n:03d}"
                pname = by[par]["name_en"] or by[par]["name_ja"]
                inferred.append({
                    "id": iid, "stub": True, "kind": "inferred", "name_en": None, "name_ja": None, "sex": sex,
                    "birth": None, "birth_range": {"after": after, "before": before}, "death": None, "events": [],
                    "birth_order": slot, "relationship_en": f"{_ordinal(slot)} {kind} of {pname}",
                    "sources": [], "families": by[par]["families"], "life_story_en": None, "flags": [],
                    "notes": [f"Not named in these registers. Inferred because "
                              + ", ".join(f"{k['name_en'] or k['name_ja']} is recorded as the {_ordinal(k['birth_order'])} {kind}"
                                          for k in sorted(g, key=lambda k: k['birth_order']) if k["birth_order"] > slot)[:300] + "."]})
                for role, pid in (("father", father), ("mother", mother)):
                    if pid:
                        rels.append({"type": "parent", "parent": pid, "child": iid, "role": role, "inferred": True})
    tree["people"] = nodes + inferred
    tree["relationships"] = rels
    return finalize(tree)


# ---------------------------------------------------------------- GEDCOM 5.5.1
def _gdate(iso: str | None, ja: str | None = None) -> str | None:
    if not iso:
        return None
    y, m, d = iso.split("-")
    if int(y) < 1873:  # Japanese lunisolar calendar: not a Gregorian day, so an interpreted year + phrase
        return f"INT {int(y)} ({ja or f'lunisolar {int(m)}/{int(d)}'})"
    return f"{int(d)} {MONTHS[int(m) - 1]} {y}"


def _note(level: int, text: str) -> list[str]:
    """GEDCOM 5.5.1 lines are at most 255 characters: continue long notes with CONC."""
    text = " ".join(str(text).split())
    chunks = [text[k:k + 200] for k in range(0, len(text), 200)] or [""]
    return [f"{level} NOTE {chunks[0]}"] + [f"{level + 1} CONC {c}" for c in chunks[1:]]


def _gname(en: str | None, ja: str | None) -> tuple[str, str | None, str | None]:
    parts = (en or "").split()
    given, sur = (parts[0], " ".join(parts[1:])) if parts else (ja or "Unknown", "")
    return f"{given} /{sur}/", given, sur or None


def to_gedcom(tree: dict, run_name: str) -> str:
    L = ["0 HEAD", "1 SOUR koseki-tree-project", "2 NAME Koseki translation pipeline", "1 GEDC", "2 VERS 5.5.1",
         "2 FORM LINEAGE-LINKED", "1 CHAR UTF-8", f"1 NOTE Built from {run_name}; machine-read, see flags."]
    regs = sorted({s["register"] for x in tree["people"] for s in x["sources"]})
    src_id = {r: f"@R{i + 1}@" for i, r in enumerate(regs)}
    fam_of_child = {c: f["id"] for f in tree["families"] for c in f["children"]}
    fams_of_spouse = defaultdict(list)
    for f in tree["families"]:
        for k in ("husband", "wife"):
            if f[k]:
                fams_of_spouse[f[k]].append(f["id"])
    for x in tree["people"]:
        L.append(f"0 @{x['id']}@ INDI")
        name, given, sur = _gname(x["name_en"], x["name_ja"]) if x.get("kind") != "inferred" else ("(name not recorded) //", "(name not recorded)", None)
        L.append(f"1 NAME {name}")
        L.append(f"2 GIVN {given}")
        if sur:
            L.append(f"2 SURN {sur}")
        if x["name_ja"]:
            L.append(f"1 NAME {x['name_ja']}")
            L.append("2 TYPE aka")
        if x["sex"] in ("M", "F"):
            L.append(f"1 SEX {x['sex']}")
        if x["birth"]:
            L += ["1 BIRT", f"2 DATE {_gdate(x['birth']['iso'], x['birth']['ja'])}"]
        for e in x["events"]:
            tag = {"death": "DEAT", "adoption": "ADOP"}.get(e["type"])
            if tag:
                L += [f"1 {tag}", f"2 DATE {_gdate(e['date_iso'], e['date_ja'])}"]
        if f := fam_of_child.get(x["id"]):
            L.append(f"1 FAMC @{f}@")
        for f in fams_of_spouse.get(x["id"], []):
            L.append(f"1 FAMS @{f}@")
        for s in x["sources"]:
            L += [f"1 SOUR {src_id[s['register']]}", f"2 PAGE {s['page']} (cell {s['record'].split('#')[1]}, {s['role_ja']})"]
        notes = ([x["life_story_en"]] if x.get("life_story_en") else []) + (x.get("notes", []) if x.get("kind") in ("inferred", "mentioned") else []) \
            + [f"Check: {m}" for m in x["flags"]]
        for t in notes:
            L += _note(1, t)
    for f in tree["families"]:
        L.append(f"0 @{f['id']}@ FAM")
        if f["husband"]:
            L.append(f"1 HUSB @{f['husband']}@")
        if f["wife"]:
            L.append(f"1 WIFE @{f['wife']}@")
        for c in f["children"]:
            L.append(f"1 CHIL @{c}@")
        for d in f["marriage"]:
            L += ["1 MARR", f"2 DATE {_gdate(d)}"]
        for d in f["divorce"]:
            L += ["1 DIV", f"2 DATE {_gdate(d)}"]
    for r, sid in src_id.items():
        L += [f"0 {sid} SOUR", f"1 TITL Koseki register {r}"]
    L.append("0 TRLR")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- human identity review
SEX = {"M": "Male", "F": "Female"}


def _rec_profile(r: dict, title: str) -> dict:
    ev = "; ".join(f"{e['type']} {e.get('date_iso') or '?'}" + (f" (with {e.get('spouse_en') or e.get('spouse_ja')})"
                   if e.get("spouse_en") or e.get("spouse_ja") else "") for e in r["events"] if e.get("type") != "other")
    rows = [("Name", r.get("name_en")), ("Japanese", r.get("name_ja")), ("Sex", SEX.get(r.get("sex"))),
            ("Born", f"{r.get('birth_iso') or '?'}  {r.get('birth_ja') or ''}".strip()),
            ("Recorded as", r.get("relationship_en") or r.get("relationship_ja")), ("Role on the page", r.get("role_ja")),
            ("Father", " ".join(x for x in (r.get("father_ja"), r.get("father_en") and f"({r['father_en']})") if x)),
            ("Mother", " ".join(x for x in (r.get("mother_ja"), r.get("mother_en") and f"({r['mother_en']})") if x)),
            ("Events", ev), ("Found on", f"{r['page_id']}, cell {r['record_id'].split('#')[1]}"),
            ("Life story", r.get("life_story_en"))]
    return {"title": title, "rows": [[k, v or "—"] for k, v in rows], "pages": [r["page_id"]]}


def _node_profile(x: dict | None, P: dict, title: str) -> dict:
    if not x:
        return {"title": title, "rows": [["Name", "(not found in this build)"]], "pages": []}
    nm = lambda i: (P[i].get("name_en") or P[i].get("name_ja") or "?") if i in P else "?"  # noqa: E731
    yr = lambda i: ((P[i].get("birth") or {}).get("iso") or "")[:4]  # noqa: E731
    pages_ = sorted({s_["page"] for s_ in x.get("sources", [])} | {m.split("#")[0] for m in x.get("mentioned_in", [])})
    born = (x.get("birth") or {})
    rows = [("Name", x.get("name_en")),
            ("Japanese", " / ".join([x.get("name_ja") or ""] + (x.get("other_names_ja") or [])).strip(" /")),
            ("Sex", SEX.get(x.get("sex"))), ("Born", f"{born.get('iso') or '?'}  {born.get('ja') or ''}".strip() if born else None),
            ("Died", (x.get("death") or {}).get("date_iso")),
            ("Recorded as", x.get("relationship_en")), ("Father", nm(x["father"]) if x.get("father") else None),
            ("Mother", nm(x["mother"]) if x.get("mother") else None),
            ("Spouses", ", ".join(nm(i) for i in x.get("spouses", []))),
            ("Children", ", ".join(f"{nm(i)} ({yr(i)})" if yr(i) else nm(i) for i in x.get("children", [])
                                   if P.get(i, {}).get("kind") != "inferred")),
            ("Found on", ", ".join(f"{s_['page']} ({s_.get('role_ja') or ''})" for s_ in x.get("sources", []))
             or ("named in " + ", ".join(x.get("mentioned_in", [])) if x.get("mentioned_in") else
                 "named only as someone's parent" if x.get("kind") == "parent_only" else None)),
            ("Life story", x.get("life_story_en"))]
    return {"title": title, "rows": [[k, v or "—"] for k, v in rows], "pages": pages_}


def identity_items(tree: dict, recs: list[dict], decisions: dict) -> list[dict]:
    P = {x["id"]: x for x in tree["people"]}
    by_anchor = {x.get("anchor"): x for x in tree["people"] if x.get("anchor")}
    rec_by = {r["record_id"]: r for r in recs}
    rec_node = {s_["record"]: x for x in tree["people"] for s_ in x.get("sources", [])}
    nm = lambda x: (x.get("name_en") or x.get("name_ja") or "?") if x else "?"  # noqa: E731
    items = []
    for key, c in sorted(tree.get("identity_candidates", {}).items()):
        k, b = c["kind"], by_anchor.get(c.get("person"))
        if k in ("merge", "possible", "spouse_dup"):
            ra, rb = (rec_by[i] for i in c["records"])
            A = _rec_profile(ra, f"Entry on {ra['page_id']}")
            B = _rec_profile(rb, f"Entry on {rb['page_id']}")
            q = f"Are these two register entries the same person: {ra.get('name_en') or ra.get('name_ja')} and {rb.get('name_en') or rb.get('name_ja')}?"
            why = {"merge": "The system merged them: the same name and father, with births a few years apart (or the same birth date), but the pages disagree on some details.",
                   "possible": "The system did not merge them: same parent, born within 3 years, with names one character apart, the same birth date or the same birth order. They could be one person read differently, or two siblings.",
                   "spouse_dup": f"Both are recorded as the spouse of {nm(by_anchor.get(c.get('partner')))}, with the same given name and births within 3 years."}[k]
        elif k == "mother":
            kids = [rec_by[i] for i in c.get("child_records", []) if i in rec_by]
            A = {"title": "The mother written in the children's records",
                 "rows": [["Name as written", c.get("name") or "(not written)"],
                          ["Mother of", ", ".join(f"{r.get('name_en') or r.get('name_ja')} (b. {r.get('birth_iso') or '?'})" for r in kids)],
                          ["Their father", nm(by_anchor.get(c.get("father")))]],
                 "pages": sorted({r["page_id"] for r in kids})}
            B = _node_profile(b, P, "The father's wife when they were born")
            q = (f"Is the mother written as “{c.get('name')}” the same person as {nm(b)}?" if c.get("name") else
                 f"These children's records do not name their mother. Is she {nm(b)}?")
            why = "The system matched her by the marriage, divorce and death dates: she was the father's wife when the children were born. Wives can appear under their birth surname on one page and their married surname on another, and names can be misread."
        elif k == "spouse_name":
            r = rec_by.get(c.get("record"), {})
            partner = by_anchor.get(c.get("partner"))
            A = {"title": f"Named in {nm(partner)}'s {c.get('event')} record",
                 "rows": [["Name as written", f"{c.get('name')} ({c.get('name_en') or ''})"],
                          ["Event", f"{c.get('event')} on {c.get('date')}"], ["Spouse of", nm(partner)],
                          ["Record", c.get("record")]], "pages": [r.get("page_id")] if r else []}
            B = _node_profile(b, P, f"{nm(b)}, already in the tree")
            q = f"Is the spouse written as “{c.get('name')}” in {nm(partner)}'s record the same person as {nm(b)}?"
            why = f"Both are recorded with the same {c.get('event')} date ({c.get('date')}) for {nm(partner)}."
        elif k == "parent_name":
            kids = [rec_by[i] for i in c.get("child_records", []) if i in rec_by]
            A = {"title": f"The {c.get('which')} written in the children's records",
                 "rows": [["Name as written", c.get("name")],
                          [f"{c.get('which', '').title()} of", ", ".join(r.get("name_en") or r.get("name_ja") for r in kids)]],
                 "pages": sorted({r["page_id"] for r in kids})}
            B = _node_profile(b, P, f"{nm(b)}, named in a marriage record")
            q = f"Is the {c.get('which')} written as “{c.get('name')}” the same person as {nm(b)}?"
            why = "Both are written with the same full name (surname and given name)."
        else:  # text
            about = by_anchor.get(c.get("about"))
            ev = c.get("evidence") or []
            A = {"title": "Named in the register text",
                 "rows": [["Name as written", f"{c.get('name') or ''} ({c.get('name_en') or ''})"],
                          ["Relation stated", f"{c.get('detail') or ''} of {nm(about)}"],
                          ["Quote", " | ".join(f"{e.get('record')}: {e.get('quote')}" for e in ev)]],
                 "pages": sorted({e.get("record", "").split("#")[0] for e in ev if e.get("record")})}
            B = _node_profile(b, P, f"{nm(b)}, already in the tree")
            q = f"Is “{c.get('name') or c.get('name_en')}” named in the text the same person as {nm(b)}?"
            why = f"The text names a parent for {nm(about)}, who already has one in the tree: a child has one father and one mother."
        items.append({"key": key, "kind": k, "question": q, "why": why, "default": c["default"],
                      "decision": decision_of(decisions, key), "a": A, "b": B})
    order = {"possible": 0, "merge": 1, "spouse_dup": 2, "mother": 3, "text": 4, "parent_name": 5, "spouse_name": 6}
    return sorted(items, key=lambda i: (order.get(i["kind"], 9), i["key"]))


def load_decisions(path: Path | None) -> dict:
    """A person's same / different answers (optional; they always win over the AI judge)."""
    path = path or OUT / "identity-decisions.json"
    if not path or not Path(path).exists():
        return {}
    d = json.loads(Path(path).read_text())
    return d.get("decisions", d)


def load_verdicts(judge_run: Path | None) -> dict:
    """The AI judge's verdicts (koseki.judge): {key: {decision, confidence, reasoning}}."""
    out = {}
    if judge_run:
        for f in sorted((Path(judge_run) / "verdicts").glob("*.json")):
            try:
                vs = json.loads(f.read_text())
            except json.JSONDecodeError:
                continue
            for v in vs if isinstance(vs, list) else vs.get("verdicts", []):
                if v.get("key") and v.get("decision") in ("same", "different"):
                    out[v["key"]] = {**v, "by": "judge"}
    return out


def _flag_judged(tree: dict, verdicts: dict, human: dict) -> None:
    """Put the judge's reasoning on the people of every verdict it was not sure about."""
    by_anchor = {x.get("anchor"): x for x in tree["people"] if x.get("anchor")}
    by_record = {s_["record"]: x for x in tree["people"] for s_ in x.get("sources", [])}
    for c in tree.get("identity_candidates", {}).values():
        v = verdicts.get(c["key"])
        if not v or decision_of(human, c["key"]) or v.get("confidence") == "high":
            continue
        people = [by_record.get(r) for r in c.get("records", [])] + [by_anchor.get(c.get("person"))] + \
                 [by_record.get(r) for r in c.get("child_records", [])[:1]]
        msg = (f"AI judge ({v.get('confidence', 'low')} confidence) decided "
               f"{'they are the same person' if v['decision'] == 'same' else 'they are different people'}: "
               f"{v.get('question') or c['key']} {v.get('reasoning') or ''}").strip()
        for x in {id(x): x for x in people if x}.values():
            if msg not in x["flags"]:
                x["flags"].append(msg)


# ---------------------------------------------------------------- build
def build(run: Path = DEFAULT_RUN, mentions: Path | None = None, decisions_file: Path | None = None,
          judge: Path | None = None, out: Path = OUT) -> dict:
    """Records -> tree. Identity questions are decided by a person's answers if given, else by the
    AI judge's verdicts (`judge`: a koseki.judge run), else by the rules. The questions, with both
    sides laid out, are written to <out>/identity_questions.json for the judge (default tree/)."""
    out.mkdir(exist_ok=True)
    human = load_decisions(decisions_file)
    verdicts = load_verdicts(judge)
    recs = export_records(run)
    (out / "records.json").write_text(json.dumps({"run": run.name, "records": recs}, ensure_ascii=False, indent=1))

    # ids as the mentions agents saw them: a build with no decisions (see add_mentions)
    shown_ids = {x["id"]: x.get("anchor") for x in resolve(recs)["people"]} if mentions else {}

    def assemble(decisions):
        t = resolve(recs, decisions=decisions)
        return add_mentions(t, mentions, decisions, shown_ids) if mentions else t

    # The questions are described from a build without the judge's verdicts, so the judge sees
    # each question as it first arose; the tree itself follows the verdicts.
    first = assemble(human)
    questions = identity_items(first, recs, human)
    (out / "identity_questions.json").write_text(json.dumps({"run": run.name, "questions": questions},
                                                            ensure_ascii=False, indent=1))
    tree = assemble({**verdicts, **human})
    _flag_judged(tree, verdicts, human)
    tree = infer_children(tree)
    # age / date checks: anything still impossible after re-reading (koseki.reread) is flagged
    from koseki.checks import check
    problems = check(tree, {r["record_id"]: r for r in recs})
    P = {x["id"]: x for x in tree["people"]}
    for pr in problems:
        for pid in pr["people"]:
            msg = f"Date check: {pr['message']}"
            if msg not in P[pid]["flags"]:
                P[pid]["flags"].append(msg)
    tree = finalize(tree)
    tree["date_problems"] = problems
    from koseki import households
    tree = households.build(tree, recs)
    tree = {"run": run.name, **tree}
    for key, c in tree.get("identity_candidates", {}).items():
        v = verdicts.get(key)
        c["decided_by"] = "person" if decision_of(human, key) else "judge" if v else "rules"
        if v:
            c["judge"] = {k: v.get(k) for k in ("decision", "confidence", "reasoning")}
    tree["identity_candidates"] = sorted(tree.get("identity_candidates", {}).values(), key=lambda c: c["key"])
    # each page's scan, for the viewer (a path relative to the tree folder; the scans stay local)
    from koseki.views import VIEWS
    tree["page_images"] = {pg: os.path.relpath(VIEWS / pg / "color.jpg", out)
                           for pg in sorted({r["page_id"] for r in recs}) if (VIEWS / pg / "color.jpg").exists()}
    (out / "tree.json").write_text(json.dumps(tree, ensure_ascii=False, indent=1))
    (out / "tree.ged").write_text(to_gedcom(tree, run.name))
    viewer = ROOT / "pipeline" / "tree" / "index.html"
    if viewer.exists():
        shutil.copy(viewer, out / "index.html")
        (out / "data.js").write_text("window.TREE = " + json.dumps(tree, ensure_ascii=False) + ";\n")
    kinds = Counter(x.get("kind") for x in tree["people"])
    by = Counter(c["decided_by"] for c in tree["identity_candidates"])
    s = {"run": run.name, "records": len(recs), "people_with_entries": kinds["entry"],
         "named_only_as_parent": kinds["parent_only"], "named_in_records": kinds["mentioned"],
         "inferred_children": kinds["inferred"],
         "parent_links": sum(r["type"] == "parent" for r in tree["relationships"]),
         "spouse_links": sum(r["type"] == "spouse" for r in tree["relationships"]),
         "families": len(tree["families"]), "to_review": len(tree["to_review"]),
         "identity_questions": len(tree["identity_candidates"]), "decided_by": dict(by),
         "date_problems": len(tree["date_problems"])}
    print(json.dumps(s))
    return tree


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] != "build":
        print(__doc__)
        sys.exit(2)
    args = sys.argv[2:]
    opt = {}
    for flag in ("--mentions", "--decisions", "--judge"):
        if flag in args:
            k = args.index(flag)
            opt[flag] = Path(args[k + 1])
            del args[k:k + 2]
    build(Path(args[0]) if args else DEFAULT_RUN, opt.get("--mentions"), opt.get("--decisions"), opt.get("--judge"))
