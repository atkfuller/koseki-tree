from koseki.check import check

GOOD = {"name_ja": "ハナヲ", "name_en": "Hanao Yamada", "birth_ja": "明治参拾年四月弐日", "birth_iso": "1897-04-02",
        "relationship_ja": "二女", "order": 2, "sex": "F", "father_en": "Taichi",
        "events": [{"type": "death", "date_ja": "大正五年拾壱月八日", "date_iso": "1916-11-08"}],
        "life_story_en": "Died on Nov 8, 1916."}


def test_clean_person_passes():
    assert check({"people": [GOOD]}) == []


def test_each_planted_error_is_reported():
    bad = dict(GOOD, birth_iso="1897-04-03", order=1, name_en="Hana Yamada",
               events=[{"type": "wedding", "date_ja": "大正五年拾参月八日", "date_iso": "1916-11-08"}])
    probs = " | ".join(check({"people": [bad]}))
    for needle in ["converts to 1897-04-02", "means order 2", "romanises to 'Hanao'", "type 'wedding'",
                   "does not convert"]:
        assert needle in probs, needle


def test_empty_prediction():
    assert check({"people": []}) == ["no people listed"]
