"""The scorer gives an oracle built from the truth 100%, and loses exactly what we break."""
import copy
import json

from koseki.score import NameJudge, score_page, score_run
from koseki.truth import truth_people

PAGE = "tagomori_tokichi_1-1"


def oracle(page_id):
    people = []
    for t in truth_people(page_id):
        r = t.relationship
        parents = (r.parents if r else []) + [None, None]
        people.append({"name_en": t.name, "name_ja": None, "birth_iso": t.birth_iso,
                       "order": r.order if r else None, "sex": r.sex if r else None,
                       "father_en": parents[0], "mother_en": parents[1],
                       "events": [{"type": e.type, "date_iso": e.date} for e in t.events]})
    return {"people": people}


def test_oracle_is_perfect():
    s = score_page(PAGE, oracle(PAGE), NameJudge())
    assert s["correct"] == s["fields"] and not s["spurious"] and s["accuracy"] == 1.0


def test_breakage_is_counted():
    pred = oracle(PAGE)
    base = score_page(PAGE, pred, NameJudge())
    broken = copy.deepcopy(pred)
    broken["people"][0]["birth_iso"] = "1800-01-01"      # -1 birth
    broken["people"][1]["order"] = 9                      # -1 rel_order
    broken["people"].append({"name_en": "Nobody Atall"})  # +1 spurious
    s = score_page(PAGE, broken, NameJudge())
    assert s["correct"] == base["correct"] - 2
    assert s["spurious"] == ["Nobody Atall"]


def test_romanisation_variants_match():
    pred = oracle(PAGE)
    pred["people"][0]["name_en"] = pred["people"][0]["name_en"].replace("Tokichi", "Tôkichi")
    s = score_page(PAGE, pred, NameJudge())
    assert s["accuracy"] == 1.0


def test_unknown_reading_goes_to_pending():
    j = NameJudge()
    j.cache = {}
    pred = oracle(PAGE)
    pred["people"][0].update(name_en="Fujikichi Tagomori", name_ja="田篭藤吉")
    s = score_page(PAGE, pred, j)
    assert s["correct"] == s["fields"] - 1 and len(j.pending) == 1


def test_all_pages_oracle(tmp_path):
    import csv
    ids = [r["page_id"] for r in csv.DictReader(open("dataset/manifest.csv")) if r["kind"] == "koseki"]
    (tmp_path / "pred").mkdir()
    for i in ids:
        (tmp_path / "pred" / f"{i}.json").write_text(json.dumps(oracle(i)))
    s = score_run(tmp_path)
    assert s["accuracy"] == 1.0, s["by_page"]
