"""Households: each register is one household (戸). Who headed it, where, how it began and ended,
who belonged to it and who came and went, and how households connect to each other.

    python -m koseki.households [tree_dir]      # prints the households of tree/tree.json

`build(tree, recs)` is called by koseki.tree.build and adds to the tree:
  tree["households"]   one entry per register (see `build`)
  person["households"] the households each person belonged to, with their role and moves
  person["adoptive_parents"] / person["adopted_children"]   from the adoption relationships

How one household came from another is read from the people, not guessed from names:
  succession  the head of B was a member of A and took over as head (家督相続, 隠居, 相続)
  branch      the head of B left A to found a household of their own (分家)
  from        the head of B appears in A, with no recorded reason
A branch or succession written in a register whose new household is not in the collection is
listed under the household it left ("external").
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SUCCESSION = re.compile(r"家督|相續|相続|隠居|succeed|succession|retire")
BRANCH = re.compile(r"分家|branch famil|branch household|established a branch|founded a branch")
FOLLOWER = re.compile(r"together|because|with (?:her|his) (?:husband|father|mother)|共ニ|ト共|ニ付キ|ニ随")
MOVE = re.compile(r"入籍|除籍|復籍|分家|家督|相續|相続|隠居|轉籍|転籍|離縁|養子|婚姻|嫁|入夫|"
                  r"entered|removed|returned|branch|succeed|retire|adopt|transfer|moved the register|married into|married out")


def _page_no(page_id: str) -> tuple:
    m = re.search(r"-(\d+)$", page_id)
    return (int(m.group(1)) if m else 0, page_id)


def _event_text(e: dict) -> str:
    return " ".join(str(e.get(k) or "") for k in ("text_ja", "text_en", "description"))


def build(tree: dict, recs: list[dict]) -> dict:
    P = {p["id"]: p for p in tree["people"]}
    rec_person = {s["record"]: p["id"] for p in tree["people"] for s in p.get("sources", [])}
    by_reg = defaultdict(list)
    for r in recs:
        if r.get("register_id"):
            by_reg[r["register_id"]].append(r)

    # a register's head; registers with the same head (a register rewritten, or moved) are one household
    groups = defaultdict(list)
    for reg, rs in sorted(by_reg.items()):
        ordered = sorted(rs, key=lambda r: (_page_no(r["page_id"]), int(r["record_id"].split("#")[1])))
        head_rec = next((r for r in ordered if (r.get("role_ja") or "").strip() in ("戸主", "筆頭者")), None)
        if not head_rec:  # postwar registers: the head (筆頭者) is named at the top, their entry says 夫 or nothing
            hj = re.sub(r"\s", "", ((rs[0].get("head_of_household") or {}).get("ja") or ""))
            head_rec = next((r for r in ordered if r.get("name_ja") and hj and
                             (hj == r["name_ja"] or hj.endswith(r["name_ja"]))), None)
        head = rec_person.get(head_rec["record_id"]) if head_rec else None
        groups[head or reg].append(reg)
    households = []
    for gkey, regs in groups.items():
        regs = sorted(regs)
        rs = [r for reg in regs for r in by_reg[reg]]
        rs.sort(key=lambda r: (r["register_id"], _page_no(r["page_id"]), int(r["record_id"].split("#")[1])))
        pages = [pg for reg in regs for pg in sorted({r["page_id"] for r in by_reg[reg]}, key=_page_no)]
        head = gkey if gkey in P else None
        addresses = []
        for r in rs:
            a = r.get("address") or {}
            if (a.get("en") or a.get("ja")) and a not in addresses:
                addresses.append(a)
        members, seen = [], set()
        for r in rs:
            pid = rec_person.get(r["record_id"])
            if not pid or pid in seen:
                continue
            seen.add(pid)
            moves = []
            for e in r.get("events") or []:
                if e.get("type") in ("marriage", "divorce", "adoption", "other") and MOVE.search(_event_text(e)):
                    moves.append({"date_iso": e.get("date_iso"), "type": e.get("type"),
                                  "text_en": e.get("text_en") or "", "text_ja": e.get("text_ja") or ""})
            members.append({"person": pid, "role_ja": r.get("role_ja"), "record": r["record_id"],
                            "moves": sorted(moves, key=lambda m: m["date_iso"] or "")})
        head_p = P.get(head) or {}
        households.append({
            "id": regs[0], "registers": regs, "head": head, "head_name": head_p.get("name_en") or (rs[0].get("head_of_household") or {}).get("en"),
            "head_name_ja": head_p.get("name_ja") or (rs[0].get("head_of_household") or {}).get("ja"),
            "family": rs[0].get("family"), "pages": pages, "addresses": addresses, "members": members,
            "from": None, "successors": [], "branches": [], "external": []})

    H = {h["id"]: h for h in households}
    # every event written in any of a person's entries (the tree keeps only some event types)
    rec_events = defaultdict(list)
    for r in recs:
        pid = rec_person.get(r["record_id"])
        if pid:
            rec_events[pid] += r.get("events") or []
    member_of = defaultdict(set)  # person -> households they appear in
    for h in households:
        for m in h["members"]:
            member_of[m["person"]].add(h["id"])

    # how each household began: its head as a member (not head) of another household
    for h in households:
        if not h["head"]:
            continue
        mine = next(m for m in h["members"] if m["person"] == h["head"])
        texts = " ".join(_event_text(e) for e in rec_events[h["head"]] + P[h["head"]].get("events", []))
        texts += " " + " ".join(m["text_ja"] + " " + m["text_en"] for m in mine["moves"])
        def earlier(o):
            oh = P.get(H[o]["head"]) or {}
            if not oh or oh.get("father") == h["head"] or oh.get("mother") == h["head"]:
                return False  # that household's head is this head's child: it came from here, not the reverse
            yo, ym = ((oh.get("birth") or {}).get("iso") or "")[:4], ((P[h["head"]].get("birth") or {}).get("iso") or "")[:4]
            return not (yo and ym and yo > ym)
        cands = [o for o in member_of[h["head"]] if o != h["id"] and H[o]["head"] != h["head"] and earlier(o)]
        if not cands:
            continue
        # prefer the household headed by the head's father, then the earliest register
        father = P[h["head"]].get("father")
        cands.sort(key=lambda o: (H[o]["head"] != father, H[o]["id"]))
        src = cands[0]
        kind = "branch" if BRANCH.search(texts) else "succession" if SUCCESSION.search(texts) else "from"
        when = None
        # the date sits with the new head (家督相続) or with the old one (隠居, 分家 written in their entry)
        old = P.get(H[src]["head"]) or {}
        for e in rec_events[h["head"]] + (rec_events[old["id"]] if kind == "succession" and old else []):
            if (kind == "branch" and BRANCH.search(_event_text(e))) or (kind == "succession" and SUCCESSION.search(_event_text(e))):
                when = e.get("date_iso")
                break
        h["from"] = {"household": src, "kind": kind, "date_iso": when}
        (H[src]["branches"] if kind == "branch" else H[src]["successors"]).append(
            {"household": h["id"], "kind": kind, "date_iso": when})

    # branches and successions written down whose new household is not in the collection
    in_collection = {h["head"] for h in households if h["head"]}
    for h in households:
        for m in h["members"]:
            if m["person"] in in_collection and m["person"] != h["head"]:
                continue
            for mv in m["moves"]:
                t = mv["text_ja"] + " " + mv["text_en"]
                if BRANCH.search(t) and m["person"] != h["head"] and not FOLLOWER.search(t):
                    h["external"].append({"kind": "branch", "person": m["person"], "date_iso": mv["date_iso"], "text_en": mv["text_en"]})
                    break

    # each person's households, in order
    for p in tree["people"]:
        hs = []  # noqa
        for h in households:
            m = next((m for m in h["members"] if m["person"] == p["id"]), None)
            if m:
                hs.append({"household": h["id"], "head": h["head"], "head_name": h["head_name"], "role_ja": m["role_ja"],
                           "is_head": h["head"] == p["id"], "moves": m["moves"]})
        hs.sort(key=lambda x: (min([mv["date_iso"] for mv in x["moves"] if mv["date_iso"]] or ["9999"]) if not x["is_head"] else "9998",
                               x["household"]))
        if hs:
            p["households"] = hs

    # adoption, both ways, for the chart
    for r in tree["relationships"]:
        if r["type"] == "adoptive_parent":
            par, child = r.get("from"), r.get("to")
        elif r["type"] == "adoptive_child":
            child, par = r.get("from"), r.get("to")
        else:
            continue
        if par in P and child in P and par != child:
            P[child].setdefault("adoptive_parents", [])
            P[par].setdefault("adopted_children", [])
            if par not in P[child]["adoptive_parents"]:
                P[child]["adoptive_parents"].append(par)
            if child not in P[par]["adopted_children"]:
                P[par]["adopted_children"].append(child)
    tree["households"] = households
    return tree


def describe(tree: dict) -> str:
    P = {p["id"]: p for p in tree["people"]}
    nm = lambda i: (P.get(i) or {}).get("name_en") or i  # noqa: E731
    out = []
    for h in tree["households"]:
        a = h["addresses"][0]["en"] if h["addresses"] else "?"
        out.append(f"{h['id']}: head {h['head_name']} at {a}; {len(h['members'])} members, pages {len(h['pages'])}")
        if h["from"]:
            f = h["from"]
            out.append(f"   began: {f['kind']} from {f['household']} ({nm(tree and next(x for x in tree['households'] if x['id'] == f['household'])['head'])}) {f['date_iso'] or ''}")
        for s in h["successors"] + h["branches"]:
            out.append(f"   -> {s['kind']}: {s['household']} {s['date_iso'] or ''}")
        for x in h["external"]:
            out.append(f"   -> branch outside the collection: {nm(x['person'])} {x['date_iso'] or ''}: {x['text_en'][:80]}")
    return "\n".join(out)


if __name__ == "__main__":
    d = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "tree"
    print(describe(json.loads((d / "tree.json").read_text())))
