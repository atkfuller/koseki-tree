from koseki.households import build


def rec(reg, page, k, name, role, head_ja, events=()):
    return {"record_id": f"{page}#{k}", "page_id": page, "register_id": reg, "family": "yamada", "role_ja": role,
            "name_ja": name, "head_of_household": {"ja": head_ja, "en": None},
            "address": {"ja": "某村一番地", "en": "1, Somemura"}, "events": list(events)}


def person(pid, name, recs, father=None, born=None, events=()):
    return {"id": pid, "name_en": name, "name_ja": None, "father": father, "mother": None,
            "birth": {"iso": born} if born else None, "events": list(events),
            "sources": [{"record": r, "page": r.split("#")[0], "register": r.split("-")[0]} for r in recs]}


SUCC = {"type": "other", "date_iso": "1911-06-07", "text_ja": "父隠居ニ付キ家督相続", "text_en": "Succeeded as head"}
BRANCH = {"type": "other", "date_iso": "1930-01-01", "text_ja": "分家届出", "text_en": "Established a branch household"}
WITH = {"type": "other", "date_iso": "1930-01-01", "text_ja": "夫分家ニ付キ共ニ除籍",
        "text_en": "Removed together with her husband when he established a branch household"}
OUT = {"type": "other", "date_iso": "1925-01-01", "text_ja": "分家届出除籍", "text_en": "Established a branch household and left"}

RECS = [
    # A: the grandfather's register, with his son Taro (later head of B) and a younger son Jiro
    rec("a_1", "a_1-1", 1, "山田一郎", "戸主", "山田一郎"),
    rec("a_1", "a_1-1", 2, "太郎", "長男", "山田一郎", [SUCC]),
    rec("a_1", "a_1-1", 3, "次郎", "二男", "山田一郎", [OUT]),
    rec("a_1", "a_1-1", 4, "ハナ", "二男妻", "山田一郎", [WITH]),
    # B: Taro's register after he succeeded; his son Saburo founds C
    rec("b_1", "b_1-1", 1, "山田太郎", "戸主", "山田太郎", [SUCC]),
    rec("b_1", "b_1-1", 2, "三郎", "長男", "山田太郎", [BRANCH]),
    # C: Saburo's own branch household, a postwar register whose head is marked 夫
    rec("c_1", "c_1-1", 1, "三郎", "夫", "山田三郎", [BRANCH]),
    # D: the same Saburo again, his register rewritten: same household
    rec("d_1", "d_1-1", 1, "三郎", "戸籍に記録されている者", "山田三郎"),
]
TREE = {"people": [
    person("A", "Ichiro", ["a_1-1#1"], born="1840-01-01"),
    person("B", "Taro", ["a_1-1#2", "b_1-1#1"], father="A", born="1870-01-01", events=[SUCC]),
    person("J", "Jiro", ["a_1-1#3"], father="A", born="1872-01-01"),
    person("H", "Hana", ["a_1-1#4"]),
    person("C", "Saburo", ["b_1-1#2", "c_1-1#1", "d_1-1#1"], father="B", born="1900-01-01", events=[BRANCH]),
], "relationships": [{"type": "adoptive_parent", "from": "B", "to": "J", "detail": "", "date_iso": None}]}


def test_households_succession_branch_and_rewritten_registers():
    t = build({**TREE, "people": [dict(p) for p in TREE["people"]]}, RECS)
    H = {h["head"]: h for h in t["households"]}
    assert set(H) == {"A", "B", "C"}                          # C's two registers are one household
    assert H["C"]["registers"] == ["c_1", "d_1"]
    assert H["B"]["from"]["household"] == "a_1" and H["B"]["from"]["kind"] == "succession"
    assert H["C"]["from"]["household"] == "b_1" and H["C"]["from"]["kind"] == "branch"
    assert H["A"]["from"] is None                              # never "from" his own son's household
    assert [x["person"] for x in H["A"]["external"]] == ["J"]  # Jiro's branch is outside; his wife only followed
    P = {p["id"]: p for p in t["people"]}
    assert [h["household"] for h in P["C"]["households"]] == ["b_1", "c_1"]
    assert P["J"]["adoptive_parents"] == ["B"] and P["B"]["adopted_children"] == ["J"]
