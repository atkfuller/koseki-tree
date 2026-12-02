from koseki.tree import _gdate, resolve, to_gedcom


def rec(rid, page, name, sex, birth, father=None, mother=None, role="長男", events=(), reg="yamada_taichi_1", fam="yamada"):
    return {"record_id": f"{page}#{rid}", "page_id": page, "register_id": reg, "family": fam, "role_ja": role,
            "name_ja": name, "name_en": None, "sex": sex, "birth_ja": None, "birth_iso": birth,
            "relationship_en": None, "order": 1, "father_ja": father, "father_en": None, "mother_ja": mother,
            "mother_en": None, "parents_surname_en": "Yamada", "events": list(events), "life_story_en": None,
            "uncertain": []}


RECS = [
    rec(1, "p1", "山田太一", "M", "1850-01-02", father="勘太郎", role="戸主",
        events=[{"type": "marriage", "date_iso": "1875-03-04", "date_ja": None, "spouse_ja": "リセ"}]),
    rec(2, "p1", "リセ", "F", "1855-05-06", father="山本伊之吉", role="妻"),
    rec(3, "p1", "花男", "M", "1880-07-08", father="山田太一", mother="リセ"),
    rec(4, "p1", "ツキノ", "F", "1882-09-10", father="山田太一", mother="リセ", role="長女"),
    # the son again on his own register, birth read identically -> merged (strict)
    rec(1, "p2", "山田花男", "M", "1880-07-08", father="太一", mother="リセ", role="戸主", reg="yamada_hanao_1"),
    # the daughter again with the day misread -> merged and flagged (same father, 1 year apart)
    rec(5, "p2", "ツキノ", "F", "1882-09-20", father="太一", mother="リセ", role="妹", reg="yamada_hanao_1"),
    # a namesake two generations later: must stay a different person
    rec(6, "p2", "太一", "M", "1910-02-03", father="山田花男", reg="yamada_hanao_1"),
]


def test_merges_and_links():
    t = resolve(RECS)
    people = {p["id"]: p for p in t["people"]}
    real = [p for p in t["people"] if not p["stub"]]
    assert len(real) == 5  # 7 records: son and daughter appear twice
    by = {p["name_ja"]: p for p in real}
    taichi = next(p for p in real if p["birth"]["iso"] == "1850-01-02")
    young = next(p for p in real if p["birth"]["iso"] == "1910-02-03")
    assert taichi["id"] != young["id"]
    hanao = next(p for p in real if p["birth"]["iso"] == "1880-07-08")
    assert len(hanao["sources"]) == 2 and young["father"] == hanao["id"]
    assert hanao["father"] == taichi["id"] and people[hanao["mother"]]["name_ja"] == "リセ"
    assert by["リセ"]["id"] in taichi["spouses"]
    tsukino = by["ツキノ"]
    assert len(tsukino["sources"]) == 2 and any("birth date" in f for f in tsukino["flags"])
    stubs = {p["name_ja"] for p in t["people"] if p["stub"]}
    assert {"勘太郎", "山本伊之吉"} <= stubs  # named only as parents


def test_gedcom_shape():
    t = {"run": "x", **resolve(RECS)}
    g = to_gedcom(t, "x")
    assert g.startswith("0 HEAD") and g.rstrip().endswith("0 TRLR")
    assert "1 MARR" in g and all(len(line) <= 255 for line in g.splitlines())
    assert _gdate("1846-01-11", "弘化三年一月十一日").startswith("INT 1846")
    assert _gdate("1904-02-11") == "11 FEB 1904"


def test_grandson_namesake_is_not_the_husband():
    # On the son's register the mother's marriage names her husband 太一; the only 太一 in that
    # register is her grandson, born decades after the wedding. He must not become her husband.
    recs = [
        rec(1, "r1", "山田花男", "M", "1880-07-08", father="太一", mother="リセ", role="戸主", reg="yamada_hanao_1"),
        rec(2, "r1", "リセ", "F", "1855-05-06", role="母", reg="yamada_hanao_1",
            events=[{"type": "marriage", "date_iso": "1875-03-04", "date_ja": None, "spouse_ja": "太一"}]),
        rec(3, "r2", "太一", "M", "1910-02-03", father="山田花男", reg="yamada_hanao_1"),
    ]
    P = {p["name_ja"]: p for p in resolve(recs)["people"] if p["name_ja"]}
    grandson = next(p for p in resolve(recs)["people"] if (p.get("birth") or {}).get("iso") == "1910-02-03")
    assert grandson["id"] not in P["リセ"]["spouses"]


def test_wife_at_birth_spouse_records_and_inferred_children():
    from koseki.tree import infer_children
    recs = [
        rec(1, "q1", "山田太一", "M", "1850-01-02", role="戸主",
            events=[{"type": "marriage", "date_iso": "1890-04-01", "date_ja": None, "spouse_ja": "ウメ"}]),
        rec(2, "q1", "キク", "F", "1852-02-03", role="妻",
            events=[{"type": "death", "date_iso": "1889-05-05", "date_ja": None, "spouse_ja": None}]),
        rec(3, "q1", "ウメ", "F", "1860-03-04", role="妻"),
        # first wife's daughter, mother's name misread (ヤク for キク): the father's wife at the birth decides
        dict(rec(4, "q1", "ハナ", "F", "1880-01-01", father="山田太一", mother="ヤク", role="三女"), order=3),
        # second wife's son, mother not recorded at all
        rec(5, "q1", "次郎", "M", "1892-01-01", father="山田太一", role="長男"),
        # a daughter who married out: her husband is named only in her marriage record
        dict(rec(6, "q1", "ツル", "F", "1882-06-06", father="山田太一", mother="キク", role="四女",
                 events=[{"type": "marriage", "date_iso": "1900-01-01", "date_ja": None, "spouse_ja": "田中仁吉",
                          "spouse_en": "Jinkichi Tanaka"}]), order=4),
    ]
    t = infer_children(resolve(recs))
    P = {p["id"]: p for p in t["people"]}
    by = {p["name_ja"]: p for p in t["people"] if p["name_ja"]}
    assert P[by["ハナ"]["mother"]]["name_ja"] == "キク" and any("ヤク" in f for f in by["ハナ"]["flags"])
    assert P[by["次郎"]["mother"]]["name_ja"] == "ウメ"
    husband = by["田中仁吉"]
    assert husband["kind"] == "mentioned" and husband["sex"] == "M" and by["ツル"]["id"] in husband["spouses"]
    inferred = [p for p in t["people"] if p["kind"] == "inferred"]
    # daughters 3 and 4 are recorded, so the 1st and 2nd are inferred, born before Hana
    assert sorted(p["birth_order"] for p in inferred) == [1, 2]
    assert all(p["father"] == by["山田太一"]["id"] and p["birth_range"]["before"] == "1880-01-01" for p in inferred)


def test_reviewer_decisions_override_identity_choices():
    from koseki.tree import _pair
    base = resolve(RECS)
    keys = {c["kind"]: k for k, c in base["identity_candidates"].items()}
    assert "merge" in keys  # the daughter's two entries were merged although the pages disagree
    split = resolve(RECS, decisions={keys["merge"]: {"decision": "different"}})
    assert len([p for p in split["people"] if p["name_ja"] == "ツキノ"]) == 2
    # a reviewer can also merge a pair the rules left apart
    recs = RECS + [rec(9, "p3", "ツキヨ", "F", "1883-02-01", father="太一", mother="リセ", role="妹", reg="yamada_x_1")]
    near = [c for c in resolve(recs)["identity_candidates"].values() if c["kind"] == "possible"]
    assert near and not near[0]["default"]
    merged = resolve(recs, decisions={near[0]["key"]: "same"})
    assert any(len(p["sources"]) == 3 and p["name_ja"] in ("ツキノ", "ツキヨ") for p in merged["people"])
