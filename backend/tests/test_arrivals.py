from datetime import date

import pytest

from app import db
from app.engine.arrivals import compare

TODAY = date(2026, 12, 9)


@pytest.fixture
def con(tmp_path):
    with db.connect(tmp_path / "market.db") as conn:
        yield conn


def report(con, day, value, unit="qtl", market="Near", crop="Potato", source="agmarknet"):
    con.execute("INSERT INTO quantities (date, market, commodity, quantity, unit, source, pulled_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'now')", (day, market, crop, value, unit, source))


def test_per_mandi_median_uses_mass_units_and_distinct_reported_days(con):
    report(con, "2026-11-26", 10)  # first day in the 14-day window
    report(con, "2026-12-02", 3, "TONNES")
    report(con, "2026-12-02", 3000, "kg", source="ceda")  # same reported day
    report(con, "2026-12-03", 2500, "kg")
    report(con, "2026-12-04", 160)
    report(con, "2026-11-25", 1000)
    report(con, "2026-12-10", 1000)
    for day in ("2026-12-01", "2026-12-03", "2026-12-09"):
        report(con, day, 5, market="Far")
        report(con, day, 50, crop="Sweet Potato")
    stats = compare(con, "potato", ["Near", "Far", "Missing"], TODAY, 27.5)
    assert stats["Near"] == {"typical_qtl": 27.5, "days": 4, "first_date": "2026-11-26", "last_date": "2026-12-04",
                             "source": "Agmarknet", "above_typical": False}
    assert stats["Far"]["typical_qtl"] == 5 and stats["Far"]["above_typical"] is True
    assert stats["Missing"] is None


def test_only_explicit_zero_is_counted_and_fresh_coverage_is_required(con):
    for day, value, unit in [("2026-11-28", 0, "qtl"), ("2026-12-01", 0, "tonnes"), ("2026-12-02", 3, "qtl"),
                             ("2026-12-03", 200, "bags"), ("2026-12-04", 120, "as published (possibly tonnes)"),
                             ("2026-12-05", None, "qtl"), ("2026-12-06", float("inf"), "qtl"),
                             ("2026-12-07", -10, "qtl"), ("2026-12-08", "unknown", "qtl")]:
        report(con, day, value, unit)
    observed = compare(con, "potato", ["Near"], TODAY, 10)["Near"]
    assert (observed["days"], observed["typical_qtl"], observed["last_date"], observed["above_typical"]) == (
        3, 0, "2026-12-02", True)
    assert compare(con, "potato", ["Near"], date(2026, 12, 10), 10)["Near"] is None
    con.execute("DELETE FROM quantities WHERE date = '2026-11-28'")
    assert compare(con, "potato", ["Near"], TODAY, 10)["Near"] is None


def test_shared_commodity_cannot_be_attributed_to_a_specific_crop(con):
    for day in ("2026-12-05", "2026-12-06", "2026-12-07"):
        report(con, day, 200, crop="Paddy(Common)")
        report(con, day, 15, crop="Paddy(Basmati)")
    assert compare(con, "paddy", ["Near"], TODAY, 20)["Near"] is None
    assert compare(con, "basmati", ["Near"], TODAY, 20)["Near"]["typical_qtl"] == 15


def test_spelling_aliases_do_not_double_count_arrivals(con):
    for day in ("2026-12-05", "2026-12-06", "2026-12-07"):
        report(con, day, 80, crop="Barley(Jau)")
        report(con, day, 8000, "kg", crop="Barley (Jau)")
    report(con, "2026-12-08", 100, crop="Barley(Jau)")
    report(con, "2026-12-08", 20, crop="Barley (Jau)")  # conflicting totals
    got = compare(con, "barley", ["Near"], TODAY, 60)["Near"]
    assert (got["typical_qtl"], got["days"], got["above_typical"]) == (80, 3, False)


def test_enam_platform_reports_do_not_fill_gaps_in_other_series(con):
    for day in ("2026-12-04", "2026-12-05"):
        report(con, day, 1000)
    for day in ("2026-12-05", "2026-12-06"):
        report(con, day, 2, "tonne", source="enam")
    assert compare(con, "potato", ["Near"], TODAY, 40)["Near"] is None
    report(con, "2026-12-07", 10, source="enam")
    got = compare(con, "potato", ["Near"], TODAY, 40)["Near"]
    assert (got["source"], got["typical_qtl"], got["days"], got["above_typical"]) == ("e-NAM", 20, 3, True)


def test_named_product_is_labelled_and_incompatible_varieties_are_excluded(con):
    for day in ("2026-12-05", "2026-12-06", "2026-12-07"):
        report(con, day, 30, crop="Onion", source="upkrishivipran.red_onion")
    for variety in (None, "red"):
        result = compare(con, "onion", ["Near"], TODAY, 40, variety)["Near"]
        assert result["source"] == "UP Krishi Vipran" and result["above_typical"]
        assert result["reported_product"] == {"en": "Red onion", "hi": "लाल प्याज"}
    assert compare(con, "onion", ["Near"], TODAY, 40, "white")["Near"] is None
