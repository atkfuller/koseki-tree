from koseki.checks import check


def person(i, born=None, died=None, sex="F", father=None, mother=None, order=None, events=(), kind="entry"):
    return {"id": i, "kind": kind, "name_en": i, "sex": sex, "father": father, "mother": mother, "birth_order": order,
            "birth": {"iso": born} if born else None, "death": {"date_iso": died} if died else None,
            "events": [dict(e, sources=[f"pg#{i}"]) for e in events], "sources": [{"record": f"pg#{i}"}]}


def records(*people):
    return {f"pg#{p['id']}": {"record_id": f"pg#{p['id']}", "page_id": "pg", "name_ja": p["id"], "relationship_ja": "長女",
                              "birth_iso": (p["birth"] or {}).get("iso"), "birth_ja": "x",
                              "events": [{"type": e["type"], "date_iso": e["date_iso"], "date_ja": "x"} for e in p["events"]]}
            for p in people}


def kinds(people):
    return sorted({i["check"] for i in check({"people": people, "relationships": []}, records(*people))})


def test_parent_ages_and_deaths():
    mum = person("mum", born="1880-01-01", died="1900-01-01")
    kid = person("kid", born="1889-06-01", mother="mum")          # mother aged 9
    late = person("late", born="1901-01-01", mother="mum")        # born after she died
    assert kinds([mum, kid, late]) == ["after_mother", "mother_age"]


def test_events_birth_order_and_twins():
    a = person("a", born="1900-01-01", father="dad", order=1, sex="M",
               events=[{"type": "marriage", "date_iso": "1899-05-05"}])           # married before birth
    b = person("b", born="1898-01-01", father="dad", order=2, sex="M")            # 2nd son born before the 1st
    dad = person("dad", born="1870-01-01", sex="M")
    assert kinds([a, b, dad]) == ["before_birth", "birth_order"]
    c = person("c", born="1910-01-01", father="dad", mother="mum2", sex="F")
    d = person("d", born="1910-03-01", father="dad", mother="mum2", sex="F")     # 59 days apart, not twins
    e = person("e", born="1910-01-01", father="dad", mother="mum2", sex="M")      # twin of c: fine
    assert "close_births" in kinds([c, d, e, dad, person("mum2", born="1885-01-01")])


def test_consistent_family_has_no_problems():
    dad = person("dad", born="1850-01-01", sex="M")
    mum = person("mum", born="1855-01-01")
    kids = [person(f"k{i}", born=f"18{80 + 2 * i}-01-01", father="dad", mother="mum", order=i + 1) for i in range(3)]
    assert kinds([dad, mum] + kids) == []
