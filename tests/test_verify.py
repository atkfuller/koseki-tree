from koseki.apply_verify import apply
from koseki.candidates import build, date_candidates, kana_candidates

BASE = {"people": [{"panel_label_ja": "妻", "name_ja": "チカ", "name_en": "Chika Yamada", "birth_ja": "明治拾八年七月廿壱日",
                    "birth_iso": "1885-07-21", "relationship_ja": "二女", "order": 2, "sex": "F",
                    "father_ja": "山田勘太郎", "father_en": "Kantaro", "mother_ja": "リセ", "mother_en": "Rise",
                    "parents_surname_en": "Yamada",
                    "events": [{"type": "death", "date_ja": "大正五年拾壱月八日", "date_iso": "1916-11-08"}]}]}


def test_candidates_cover_confusions():
    isos = {c["iso"] for c in date_candidates("明治拾八年七月廿壱日")}
    assert {"1885-07-21", "1885-07-11"} <= isos
    assert "ハジメ" in kana_candidates("フジノ")
    checks = build(BASE, [])
    assert {c["key"] for c in checks} >= {"birth_iso@day", "name_ja", "relationship_ja", "events[0].date_iso@day"}


def test_apply_rederives_dependents():
    verdicts = [
        {"person_index": 0, "key": "birth_iso", "choice": {"ja": "明治拾八年七月拾壱日", "iso": "1885-07-11"}, "confidence": "high"},
        {"person_index": 0, "key": "name_ja", "choice": "ナカ", "confidence": "medium"},
        {"person_index": 0, "key": "relationship_ja", "choice": "長女", "confidence": "high"},
        {"person_index": 0, "key": "events[0].date_iso", "choice": "大正五年拾月八日", "confidence": "low"},
    ]
    out, log = apply(BASE, verdicts)
    p = out["people"][0]
    assert p["birth_iso"] == "1885-07-11" and p["name_en"] == "Naka Yamada"
    assert (p["order"], p["sex"]) == (1, "F") and p["relationship_en"].startswith("1st Daughter of Kantaro & Rise")
    assert p["events"][0]["date_iso"] == "1916-10-08"  # low confidence is applied too
    assert len(log) == 4 and BASE["people"][0]["name_ja"] == "チカ"  # base untouched


def test_date_part_candidates_cover_one_glyph_edits():
    from koseki.candidates import date_part_candidates
    c = date_part_candidates("明治八年一月十五日")  # common numerals are canonicalised to daiji
    assert "廿五" in c["day"] and "拾" in c["month"] and "拾八" in c["year"]
    c = date_part_candidates("昭和六年弐月参日")
    assert "拾六" in c["year"]  # a dropped 拾 in the year
    assert date_part_candidates("not a date") == {}


def test_build_emits_part_checks():
    keys = {c["key"] for c in build(BASE, [])}
    assert {"birth_iso@day", "birth_iso@month", "events[0].date_iso@day"} <= keys
    assert not any(k == "birth_iso" for k in keys)


def test_apply_combines_date_parts():
    verdicts = [
        {"person_index": 0, "key": "birth_iso@day", "choice": "拾壱", "confidence": "high"},
        {"person_index": 0, "key": "birth_iso@month", "choice": "七", "confidence": "high"},
        {"person_index": 0, "key": "events[0].date_iso@year", "choice": "六", "confidence": "medium"},
        {"person_index": 0, "key": "events[0].date_iso@day", "choice": "拾八", "confidence": "low"},
        {"person_index": 0, "key": "events[0].date_iso@month", "choice": None, "confidence": "low"},
    ]
    out, log = apply(BASE, verdicts)
    p = out["people"][0]
    assert p["birth_iso"] == "1885-07-11" and p["birth_ja"] == "明治拾八年七月拾壱日"
    assert p["events"][0]["date_iso"] == "1917-11-18"
    assert len(log) == 2


def test_apply_skips_invalid_part_combination():
    verdicts = [{"person_index": 0, "key": "birth_iso@month", "choice": "弐", "confidence": "high"},
                {"person_index": 0, "key": "birth_iso@day", "choice": "参拾", "confidence": "high"}]
    out, log = apply(BASE, verdicts)  # 2/30 does not exist: leave the date alone
    assert out["people"][0]["birth_iso"] == "1885-07-21" and not log
