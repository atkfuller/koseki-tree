"""A shareable demo of the family tree: the same shape, with every name, date and place invented.

    python -m koseki.demo [tree/tree.json] [--out demo] [--seed 7]

Writes <out>/index.html (the tree viewer) and <out>/data.js. What changes, and what stays:
- Names: each real given name and surname is swapped for an invented one, the same swap
  everywhere (English and Japanese), so who-is-who still reads correctly. Invented names are
  checked against every real name, so none can come out real by chance.
- Dates: every date moves by the same number of days, so ages, intervals and birth order stay
  right; Japanese era dates are rewritten from the moved dates.
- Places, life-story text, notes, evidence quotes, page ids and scans are left out; the life
  story is rewritten from the (invented) events.
The finished files are then searched for every real name, place and page id; any hit stops it.
The family structure (who is whose child or spouse, how many) is the real one: decide whether
that is all right to share before showing the demo.
"""
from __future__ import annotations

import datetime as dt
import json
import random
import re
import shutil
import sys
from pathlib import Path

from koseki.preprocess import DATA, ROOT

SURNAMES = [("山田", "Yamada"), ("森川", "Morikawa"), ("石田", "Ishida"), ("中尾", "Nakao"), ("岡部", "Okabe"),
            ("村上", "Murakami"), ("坂本", "Sakamoto"), ("西村", "Nishimura"), ("藤井", "Fujii"), ("松岡", "Matsuoka"),
            ("青木", "Aoki"), ("大野", "Ono"), ("原田", "Harada"), ("平野", "Hirano"), ("久保", "Kubo"),
            ("杉山", "Sugiyama"), ("菅原", "Sugawara"), ("今井", "Imai"), ("横山", "Yokoyama"), ("宮本", "Miyamoto"),
            ("内田", "Uchida"), ("高田", "Takada"), ("小島", "Kojima"), ("安藤", "Ando"), ("酒井", "Sakai"),
            ("千葉", "Chiba"), ("河野", "Kono"), ("大塚", "Otsuka"), ("片山", "Katayama"), ("本田", "Honda"),
            ("北村", "Kitamura"), ("堀", "Hori"), ("吉川", "Yoshikawa"), ("桑原", "Kuwahara"), ("荒木", "Araki"),
            ("新井", "Arai"), ("浅野", "Asano"), ("植田", "Ueda"), ("長尾", "Nagao"), ("飯島", "Iijima"),
            ("丸山", "Maruyama"), ("福田", "Fukuda"), ("永井", "Nagai"), ("岩崎", "Iwasaki"), ("服部", "Hattori"),
            ("野口", "Noguchi"), ("早川", "Hayakawa"), ("水野", "Mizuno"), ("土屋", "Tsuchiya"), ("須藤", "Sudo"),
            ("広瀬", "Hirose"), ("大川", "Okawa"), ("上野", "Ueno"), ("菊池", "Kikuchi"), ("前川", "Maekawa"),
            ("寺田", "Terada"), ("望月", "Mochizuki"), ("川村", "Kawamura"), ("小松", "Komatsu"), ("田村", "Tamura")]
MALE_HEAD = [("勘", "Kan"), ("源", "Gen"), ("富", "Tomi"), ("松", "Matsu"), ("竹", "Take"), ("寅", "Tora"),
             ("熊", "Kuma"), ("岩", "Iwa"), ("文", "Bun"), ("善", "Zen"), ("常", "Tsune"), ("友", "Tomo"),
             ("政", "Masa"), ("義", "Yoshi"), ("権", "Gon"), ("仙", "Sen"), ("林", "Rin"), ("杢", "Moku"),
             ("辰", "Tatsu"), ("留", "Tome"), ("喜", "Ki"), ("宇", "U"), ("弥", "Ya"), ("鹿", "Shika")]
MALE_TAIL = [("太郎", "taro"), ("次郎", "jiro"), ("三郎", "saburo"), ("吉", "kichi"), ("蔵", "zo"), ("助", "suke"),
             ("作", "saku"), ("平", "hei"), ("治", "ji"), ("市", "ichi"), ("之助", "nosuke"), ("兵衛", "bei")]
KANA = [("ハ", "ha"), ("キ", "ki"), ("フ", "fu"), ("シ", "shi"), ("ツ", "tsu"), ("ト", "to"), ("ミ", "mi"),
        ("ヨ", "yo"), ("ス", "su"), ("タ", "ta"), ("ナ", "na"), ("カ", "ka"), ("イ", "i"), ("マ", "ma"),
        ("チ", "chi"), ("ソ", "so"), ("ヒ", "hi"), ("セ", "se"), ("サ", "sa"), ("ユ", "yu"), ("ア", "a"), ("コ", "ko")]
KANA2 = [("ル", "ru"), ("ク", "ku"), ("ミ", "mi"), ("ズ", "zu"), ("ヨ", "yo"), ("エ", "e"), ("ノ", "no"),
         ("ネ", "ne"), ("ナ", "na"), ("ヤ", "ya"), ("ツ", "tsu"), ("キ", "ki"), ("ワ", "wa"), ("メ", "me")]
SHIFT_DAYS = 4027  # every date moves by this many days (about 11 years)
ERAS = [("令和", dt.date(2019, 5, 1)), ("平成", dt.date(1989, 1, 8)), ("昭和", dt.date(1926, 12, 25)),
        ("大正", dt.date(1912, 7, 30)), ("明治", dt.date(1868, 10, 23)), ("慶応", dt.date(1865, 5, 1)),
        ("元治", dt.date(1864, 3, 27)), ("文久", dt.date(1861, 3, 29)), ("万延", dt.date(1860, 4, 8)),
        ("安政", dt.date(1855, 1, 15)), ("嘉永", dt.date(1848, 4, 1)), ("弘化", dt.date(1845, 1, 9)),
        ("天保", dt.date(1831, 1, 23))]
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def kanji_num(n: int) -> str:
    d = "〇一二三四五六七八九"
    if n < 10:
        return d[n]
    t, u = divmod(n, 10)
    return ("" if t == 1 else d[t]) + "十" + (d[u] if u else "")


MOVED: set[str] = set()  # every date shift() produced, to prove no unmoved date is left


def shift(iso: str | None) -> str | None:
    if not iso:
        return iso
    try:
        y, m, d = (int(v) for v in iso.split("-"))
        out = (dt.date(y, m, d) + dt.timedelta(days=SHIFT_DAYS)).isoformat()
    except ValueError:
        return None
    MOVED.add(out)
    return out


ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def shift_all(v):
    """Every ISO date anywhere inside v, moved."""
    if isinstance(v, str):
        return shift(v) if ISO.fullmatch(v) else v
    if isinstance(v, list):
        return [shift_all(x) for x in v]
    if isinstance(v, dict):
        return {k: shift_all(x) for k, x in v.items()}
    return v


def era_ja(iso: str | None) -> str | None:
    if not iso:
        return None
    date = dt.date.fromisoformat(iso)
    for name, start in ERAS:
        if date >= start:
            y = date.year - start.year + 1
            return f"{name}{'元' if y == 1 else kanji_num(y)}年{kanji_num(date.month)}月{kanji_num(date.day)}日"
    return None


def en_date(iso: str | None) -> str:
    if not iso:
        return "an unknown date"
    y, m, d = iso.split("-")
    return f"{MONTHS[int(m) - 1]} {int(d)}, {y}"


def real_vocab(tree: dict) -> tuple[set[str], set[str]]:
    """Every real romanised name / place word, and every real Japanese name, in the tree and its records."""
    en, ja = set(), set()

    def words(s):
        for w in re.findall(r"[A-Za-z][A-Za-z'-]+", str(s or "")):
            if w[0].isupper() and len(w) >= 2:
                en.add(w.lower())

    for x in tree["people"]:
        for k in ("name_en", "relationship_en", "life_story_en"):
            words(x.get(k))
        for k in x.get("married_surnames_en") or []:
            words(k)
        for v in [x.get("name_ja"), *(x.get("other_names_ja") or [])]:
            if v and len(v) >= 2:
                ja.add(v)
        for e in x["events"]:
            words(e.get("spouse_en"))
            words(e.get("description"))
            if e.get("spouse_ja") and len(e["spouse_ja"]) >= 2:
                ja.add(e["spouse_ja"])
        for f in x.get("families") or []:
            en.update(p.lower() for p in re.split(r"[-_]", f) if p.isalpha())
        for s in x.get("sources") or []:
            en.update(p.lower() for p in re.split(r"[-_#\d]+", s.get("register", "")) if p.isalpha())
    rec_file = DATA / "tree" / "records.json"
    if rec_file.exists():
        for r in json.loads(rec_file.read_text())["records"]:
            for k in ("name_en", "father_en", "mother_en", "relationship_en", "life_story_en", "address", "head_of_household"):
                words(r.get(k))
            for k in ("name_ja", "father_ja", "mother_ja"):
                if r.get(k) and len(r[k]) >= 2:
                    ja.add(r[k])
    return en, ja


class Namer:
    def __init__(self, real_en: set[str], real_ja: set[str], seed: int):
        rnd = random.Random(seed)
        ok = lambda e, j: e.lower() not in real_en and j not in real_ja and not any(j in r for r in real_ja if len(j) >= 2)  # noqa: E731
        self.sur_pool = [s for s in SURNAMES if ok(s[1], s[0])]
        males = [(h + t, (he + te).capitalize()) for h, he in MALE_HEAD for t, te in MALE_TAIL]
        females = [(a + b, (ae + be).capitalize()) for a, ae in KANA for b, be in KANA2 if a != b]
        self.male_pool = [m for m in males if ok(m[1], m[0])]
        self.female_pool = [f for f in females if ok(f[1], f[0])]
        for pool in (self.sur_pool, self.male_pool, self.female_pool):
            rnd.shuffle(pool)
        self.sur, self.giv = {}, {}
        self.real_surnames: set[str] = set()   # last words of real full names
        self.real_given: set[str] = set()      # first words of real full names

    def surname(self, real: str) -> tuple[str, str]:
        k = real.lower()
        if k not in self.sur:
            if not self.sur_pool:
                raise SystemExit("ran out of invented surnames")
            self.sur[k] = self.sur_pool.pop()
        return self.sur[k]

    def given(self, real: str, sex: str | None) -> tuple[str, str]:
        k = real.lower()
        if k not in self.giv:
            pool = self.female_pool if sex == "F" else self.male_pool
            if not pool:
                raise SystemExit("ran out of invented given names")
            self.giv[k] = pool.pop()
        return self.giv[k]

    def full(self, name_en: str | None, sex: str | None) -> tuple[str | None, str | None]:
        """Invented (English, Japanese) for a real English name like 'Misa Kaneko' or 'Misa'."""
        w = (name_en or "").replace("(", " ").replace(")", " ").split()
        w = [x for x in w if re.fullmatch(r"[A-Za-z'-]+", x)]
        if not w:
            return None, None
        if len(w) == 1 and w[0].lower() in self.real_surnames and w[0].lower() not in self.real_given:
            s_ja, s_en = self.surname(w[0])
            return s_en, s_ja
        g_ja, g_en = self.given(w[0], sex)
        if len(w) == 1:
            return g_en, g_ja
        s_ja, s_en = self.surname(w[-1])
        return f"{g_en} {s_en}", s_ja + g_ja

    def text(self, s: str | None, real_en: set[str]) -> str | None:
        """Swap the real names inside a short phrase (relationship lines). A real name word not
        seen yet is a surname when it follows another name word, else a given name."""
        if not s:
            return s
        toks = re.split(r"([A-Za-z][A-Za-z'-]+)", s)
        out, prev_name = [], False
        for i, t in enumerate(toks):
            nxt = toks[i + 2].lower() if i + 2 < len(toks) and not toks[i + 1].strip() else ""
            next_is_name = nxt in real_en
            k = t.lower()
            if not t or not t[0].isalpha() or k not in real_en:
                out.append(t)
                prev_name = prev_name and not t.strip()
                continue
            if prev_name and k in self.sur:
                out.append(self.sur[k][1])
            elif k in self.giv:
                out.append(self.giv[k][1])
            elif prev_name or (k in self.sur and not next_is_name):
                out.append(self.surname(t)[1])
            else:  # "... of <father> & <mother> <Surname>": the name after "&" is the mother's
                before = "".join(out).rstrip()
                out.append(self.given(t, "F" if before.endswith("&") else "M")[1])
            prev_name = True
        return "".join(out)


GENERIC = {"birth", "marriage", "divorce", "death", "removed", "register", "from", "to", "in", "mother", "father", "eldest", "elder", "younger", "sister", "brother", "child",
           "children", "first", "second", "third", "fourth", "head", "household", "heir", "grandson", "granddaughter",
           "son", "daughter", "of", "the", "and", "adopted", "wife", "husband", "unknown", "name", "not", "recorded",
           "married", "with", "divorced", "died", "adoption", "on", "an", "date", "born", "st", "nd", "rd", "th",
           # the fixed phrases for household moves (MOVE_WORDS)
           "established", "branch", "succeeded", "as", "retired", "dissolved", "returned", "family", "moved", "new",
           "address", "left", "entered", "record"}


MOVE_WORDS = [(r"分家|branch", "Established a branch household"), (r"家督|相續|相続|succeed", "Succeeded as head of the household"),
              (r"隠居|retire", "Retired as head of the household"), (r"離縁", "Adoption dissolved"),
              (r"養子|adopt", "Adoption recorded"), (r"離婚|divorc", "Divorce recorded"), (r"婚姻|嫁|marri", "Marriage recorded"),
              (r"復籍|returned", "Returned to the family register"), (r"轉籍|転籍|transfer", "Register moved to a new address"),
              (r"除籍|removed|left", "Left the register"), (r"入籍|entered", "Entered the register")]


def build(tree_file: Path, out: Path, seed: int = 7) -> Path:
    tree = json.loads(tree_file.read_text())
    real_en, real_ja = real_vocab(tree)
    real_en -= GENERIC | {m.lower() for m in MONTHS}
    nm = Namer(real_en, real_ja, seed)
    P = {x["id"]: x for x in tree["people"]}
    # a parent's sex follows from being someone's father or mother
    sex = {x["id"]: x.get("sex") for x in tree["people"]}
    for r in tree["relationships"]:
        if r["type"] == "parent" and not sex.get(r["parent"]):
            sex[r["parent"]] = {"father": "M", "mother": "F"}.get(r.get("role"))
    for x in tree["people"]:
        names = [x.get("name_en")] + [e.get("spouse_en") for e in x["events"]]
        for n in names:
            w = (n or "").split()
            if len(w) > 1:
                nm.real_surnames.add(w[-1].lower())
                nm.real_given.add(w[0].lower())
    for x in sorted(tree["people"], key=lambda x: x["id"]):
        nm.full(x.get("name_en"), sex.get(x["id"]))
    regs = sorted({s["register"] for x in tree["people"] for s in x.get("sources") or []})
    reg_name = {r: f"register-{k:02d}" for k, r in enumerate(regs, 1)}
    fams = sorted({f for x in tree["people"] for f in x.get("families") or []})

    def fam_name(f):
        parts = re.split(r"([-_])", f)
        return "".join(nm.surname(p)[1].lower() if p.isalpha() and p not in ("maternal", "paternal") else p for p in parts)

    def page_name(page):
        reg = next((r for r in regs if page.startswith(r)), None)
        return reg_name[reg] + page[len(reg):] if reg else "page"

    people = []
    for x in tree["people"]:
        en, ja = nm.full(x.get("name_en"), sex.get(x["id"]))
        events = []
        for e in x["events"]:
            sp_en, sp_ja = nm.full(e.get("spouse_en"), None)
            d = shift(e.get("date_iso"))
            events.append({"type": e["type"], "date_iso": d, "date_ja": era_ja(d), "spouse_en": sp_en, "spouse_ja": sp_ja})
        story = " ".join(
            {"marriage": f"Married with {ev['spouse_en'] or 'someone not named'} on {en_date(ev['date_iso'])}.",
             "divorce": f"Divorced with {ev['spouse_en'] or 'someone not named'} on {en_date(ev['date_iso'])}.",
             "death": f"Died on {en_date(ev['date_iso'])}.",
             "adoption": f"Adopted on {en_date(ev['date_iso'])}."}.get(ev["type"], f"{ev['type'].title()} on {en_date(ev['date_iso'])}.")
            for ev in events) or None
        b = x.get("birth")
        birth = {"iso": shift(b["iso"]), "ja": era_ja(shift(b["iso"])), "lunisolar": False} if b and b.get("iso") else None
        d = x.get("death")
        death = {"date_iso": shift(d["date_iso"]), "date_ja": era_ja(shift(d["date_iso"]))} if d and d.get("date_iso") else None
        y = {"id": x["id"], "stub": x["stub"], "kind": x["kind"], "name_en": en, "name_ja": ja, "sex": x.get("sex"),
             "birth": birth, "death": death, "events": events,
             "sources": [{"page": page_name(s["page"]), "register": reg_name.get(s["register"], "register"),
                          "role_ja": s.get("role_ja")} for s in x.get("sources") or []],
             "families": [fam_name(f) for f in x.get("families") or []], "life_story_en": story,
             "notes": [], "flags": [], "father": x["father"], "mother": x["mother"], "spouses": x["spouses"],
             "children": x["children"], "married_surnames_en": [nm.surname(s)[1] for s in x.get("married_surnames_en") or []],
             "relationship_en": nm.text(x.get("relationship_en"), real_en), "birth_order": x.get("birth_order"),
             "mentioned_in": [page_name(m.split("#")[0]) for m in x.get("mentioned_in") or []]}
        if x.get("birth_range"):
            y["birth_range"] = {k: shift(v) for k, v in x["birth_range"].items()}
        for k in ("adoptive_parents", "adopted_children"):
            if x.get(k):
                y[k] = list(x[k])
        if x["kind"] == "inferred":
            y["notes"] = ["Not named in these registers; implied by a younger sibling's recorded birth order."]
        people.append(y)
    # households: links between them and who came and went, with invented names and no addresses;
    # what a move was is said in a fixed phrase (the registers' own wording names real people and places)
    def move(m):
        t = (m.get("text_ja") or "") + " " + (m.get("text_en") or "")
        what = next((w for k, w in MOVE_WORDS if re.search(k, t)), "Household record")
        return {"date_iso": shift(m.get("date_iso")), "type": m.get("type"), "text_en": what, "text_ja": ""}
    hh_name = {h["id"]: reg_name.get(h["id"], "register") for h in tree.get("households", [])}
    head_en = {x["id"]: x["name_en"] for x in people}
    head_ja = {x["id"]: x["name_ja"] for x in people}
    link = lambda v: {"household": hh_name.get(v["household"], "register"), "kind": v["kind"], "date_iso": shift(v.get("date_iso"))}  # noqa: E731
    households = [{
        "id": hh_name[h["id"]], "registers": [reg_name.get(r, "register") for r in h["registers"]], "head": h["head"],
        "head_name": head_en.get(h["head"]), "head_name_ja": head_ja.get(h["head"]), "family": fam_name(h["family"] or ""),
        "pages": [page_name(pg) for pg in h["pages"]], "addresses": [],
        "members": [{"person": m["person"], "role_ja": m.get("role_ja"), "moves": [move(v) for v in m["moves"]]} for m in h["members"]],
        "from": link(h["from"]) if h.get("from") else None, "successors": [link(v) for v in h["successors"]],
        "branches": [link(v) for v in h["branches"]],
        "external": [{"kind": v["kind"], "person": v["person"], "date_iso": shift(v.get("date_iso")), "text_en": "Established a branch household"}
                     for v in h["external"]]} for h in tree.get("households", [])]
    HD = {h["id"]: h for h in households}
    for y in people:
        hs = [{"household": h["id"], "head": h["head"], "head_name": h["head_name"], "role_ja": m["role_ja"],
               "is_head": h["head"] == y["id"], "moves": m["moves"]}
              for h in households for m in h["members"] if m["person"] == y["id"]]
        if hs:
            y["households"] = hs
    rels = [shift_all({k: v for k, v in r.items() if k not in ("detail", "evidence", "source", "sources", "date_ja")})
            for r in tree["relationships"]]
    families = [shift_all(f) for f in tree["families"]]
    demo = {"run": "demo (invented names)", "people": people, "relationships": rels, "families": families,
            "identity_candidates": [], "to_review": [], "other_named": [], "date_problems": [], "page_images": {},
            "households": households}
    blob = json.dumps(demo, ensure_ascii=False)
    # nothing real may be left: every real name word, Japanese name and register id
    words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'-]+", blob)}
    hits = sorted((words & real_en) - {s[1].lower() for s in nm.sur.values()} - {g[1].lower() for g in nm.giv.values()})
    hits += sorted(j for j in real_ja if j in blob)
    hits += sorted(r for r in regs if r in blob) + sorted(f for f in fams if re.search(rf"\b{re.escape(f)}\b", blob))
    hits += sorted(d for d in set(re.findall(r"\d{4}-\d{2}-\d{2}", blob)) if d not in MOVED)
    if hits:
        raise SystemExit(f"real names left in the demo, not written: {hits[:20]}")
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "pipeline" / "tree" / "index.html", out / "index.html")
    (out / "data.js").write_text("window.TREE = " + blob + ";\n")
    print(json.dumps({"out": str(out / "index.html"), "people": len(people), "surnames": len(nm.sur), "given_names": len(nm.giv),
                      "dates_moved_by_days": SHIFT_DAYS}))
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    opt = lambda flag, default=None: a[a.index(flag) + 1] if flag in a else default  # noqa: E731
    pos = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or not a[i - 1].startswith("--"))]
    build(Path(pos[0]) if pos else DATA / "tree" / "tree.json", ROOT / opt("--out", "demo"), int(opt("--seed", 7)))
