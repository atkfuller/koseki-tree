"""Cases from docs/findings.md Appendix B (all taken from a real register)."""
import pytest

from koseki.dates import find_dates, parse_date, parse_number


@pytest.mark.parametrize("text,iso", [
    ("昭和五年拾壱月弐拾九日", "1930-11-29"),
    ("昭和八年八月拾五日", "1933-08-15"),
    ("昭和拾壱年参月九日", "1936-03-09"),
    ("昭和拾四年壱月四日", "1939-01-04"),
    ("明治参拾六年七月参拾壱日", "1903-07-31"),
    ("明治32年3月15日", "1899-03-15"),
    ("明治３２年３月１５日", "1899-03-15"),
    ("令和六年壱月弐拾弐日", "2024-01-22"),
    ("大正元年七月参拾日", "1912-07-30"),
    ("昭和64年1月7日", "1989-01-07"),
    ("西暦1930年5月3日", "1930-05-03"),
])
def test_dates(text, iso):
    assert parse_date(text).iso == iso


def test_lunisolar_year_only():
    p = parse_date("慶応三年十月廿日")
    assert p.year == 1867 and p.lunisolar
    assert parse_date("天保九年壱月壱日").year == 1838


@pytest.mark.parametrize("bad", ["昭和五年拾参月弐拾九日", "昭和64年2月1日", "令和元年3月1日"])
def test_invalid(bad):
    with pytest.raises(ValueError):
        parse_date(bad)


@pytest.mark.parametrize("s,n", [("拾", 10), ("弐拾九", 29), ("参拾壱", 31), ("千弐百参拾参", 1233),
                                 ("三百五十二", 352), ("廿九", 29), ("卅壱", 31), ("元", 1)])
def test_numbers(s, n):
    assert parse_number(s) == n


def test_find_skips_bad_matches():
    found = find_dates("昭和五年拾参月弐拾九日出生 昭和八年八月拾五日婚姻")
    assert [p.iso for p in found] == ["1933-08-15"]
