"""The demo tree keeps the shape and invents every name and date (koseki.demo)."""
import json

from koseki import demo


def person(pid, en, ja, sex, birth, **kw):
    return {"id": pid, "stub": False, "kind": "entry", "name_en": en, "name_ja": ja, "sex": sex,
            "birth": {"iso": birth, "ja": "x", "lunisolar": False}, "death": None, "events": [],
            "sources": [{"page": "zzfam_head_1-1", "register": "zzfam_head_1", "role_ja": "戸主"}],
            "families": ["zzfam"], "life_story_en": "Moved to 12, Somewhere, Placename.", "notes": ["a note"],
            "flags": [], "father": None, "mother": None, "spouses": [], "children": [], "married_surnames_en": [], **kw}


def test_demo_invents_names_and_moves_dates(tmp_path):
    tree = {"people": [
        person("P1", "Gorobei Zzfam", "架空五郎兵衛", "M", "1870-01-02", spouses=["P2"], children=["P3"],
               events=[{"type": "marriage", "date_iso": "1890-05-06", "spouse_en": "Okiyo Qqsur", "description": "of Placename"}]),
        person("P2", "Okiyo Qqsur", "オキヨ", "F", "1872-03-04", spouses=["P1"], children=["P3"]),
        person("P3", "Hanzaemon Zzfam", "半左衛門", "M", "1893-07-08", father="P1", mother="P2",
               relationship_en="1st Son of Gorobei & Okiyo Zzfam"),
    ], "relationships": [
        {"type": "parent", "parent": "P1", "child": "P3", "role": "father"},
        {"type": "parent", "parent": "P2", "child": "P3", "role": "mother"},
        {"type": "spouse", "people": ["P1", "P2"], "marriage": ["1890-05-06"], "divorce": [], "detail": "Placename"},
    ], "families": [{"id": "F1", "husband": "P1", "wife": "P2", "children": ["P3"], "marriage": ["1890-05-06"], "divorce": []}],
        "identity_candidates": [], "to_review": [], "other_named": [], "date_problems": []}
    src = tmp_path / "tree.json"
    src.write_text(json.dumps(tree, ensure_ascii=False))
    demo.build(src, tmp_path / "demo")
    text = (tmp_path / "demo" / "data.js").read_text()
    for real in ("Gorobei", "Zzfam", "Okiyo", "Qqsur", "Hanzaemon", "架空五郎兵衛", "オキヨ", "Placename", "1890-05-06", "zzfam_head_1"):
        assert real not in text, real
    d = json.loads(text[len("window.TREE = "):].rstrip().rstrip(";"))
    P = {x["id"]: x for x in d["people"]}
    assert P["P3"]["father"] == "P1" and P["P3"]["mother"] == "P2"      # the shape stays
    surname = P["P1"]["name_en"].split()[1]
    assert P["P3"]["name_en"].endswith(surname)                         # the same swap everywhere
    assert P["P3"]["relationship_en"] == f"1st Son of {P['P1']['name_en'].split()[0]} & {P['P2']['name_en'].split()[0]} {surname}"
    assert P["P1"]["birth"]["iso"] != "1870-01-02" and P["P1"]["birth"]["ja"]
