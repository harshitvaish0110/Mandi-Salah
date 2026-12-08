import json
from contextlib import nullcontext
from datetime import date, timedelta
from urllib.parse import parse_qs

import httpx
import pytest

from app import db
from app.collectors import enam, run


START, END = date(2026, 12, 2), date(2026, 12, 8)


@pytest.fixture
def con(tmp_path):
    connection = db.connect(tmp_path / "test.db")
    connection.executemany("INSERT INTO mandis (name) VALUES (?)", [("Lucknow APMC",), ("Hardoi APMC",)])
    connection.commit()
    yield connection
    connection.close()


def row(**changes):
    return {"state": "UTTAR PRADESH", "apmc": "LUCKNOW", "commodity": "WHEAT",
            "Commodity_Uom": "Qtl", "commodity_arrivals": "1,020.50", "commodity_traded": "900",
            "created_at": "2026-12-08 00:00:00", **changes}


def report(*rows):
    return {"status": 200, "data": list(rows)}


def test_public_form_and_collection_window(con, monkeypatch):
    def serve(request):
        assert request.method == "POST" and str(request.url) == enam.URL
        assert parse_qs(request.content.decode()) == {
            "language": ["en"], "stateName": ["UTTAR PRADESH"], "apmcName": ["-- Select APMCs --"],
            "commodityName": ["-- Select Commodity --"], "fromDate": ["2026-12-02"], "toDate": ["2026-12-08"]}
        return httpx.Response(200, json=report(row(), row()))

    monkeypatch.setattr(run, "make_client", lambda: httpx.Client(transport=httpx.MockTransport(serve)))
    assert run.cmd_enam(con, date(2026, 12, 9)) == 1
    assert tuple(con.execute("SELECT date,market,commodity,quantity,unit,source FROM quantities").fetchone()) == (
        "2026-12-08", "Lucknow APMC", "Wheat", 1020.5, "quintal", "enam")


def test_requires_identified_mass_date_crop_and_market(con):
    con.execute("INSERT INTO mandis (name) VALUES ('Hardoi')")
    invalid = [row(Commodity_Uom="Crates"), row(commodity_arrivals=None), row(commodity_arrivals=-2),
               row(commodity_arrivals="NaN"), row(commodity_arrivals="9" * 400), row(commodity_arrivals="99,1"),
               row(commodity="Paddy"), row(commodity="Unknown"), row(apmc="Unmapped"), row(apmc="Hardoi"),
               row(state="Punjab"), row(created_at="2026-12-01"), row(created_at="2026-12-09"),
               row(created_at="unreported"), row(Commodity_Uom=""), row(Commodity_Uom=45)]
    assert enam.store(con, report(*invalid), START, END) == 0
    valid = report(row(commodity="Paddy (Common)", Commodity_Uom="kg", commodity_arrivals=0),
                   row(commodity="Paddy (Basmati)", Commodity_Uom="MT", commodity_arrivals=5))
    assert enam.store(con, valid, START, END) == 2
    assert set(map(tuple, con.execute("SELECT commodity,quantity,unit FROM quantities"))) == {
        ("Paddy", 0, "kg"), ("Paddy(Basmati)", 5, "tonne")}


def test_corrections_ambiguities_and_failed_reports(con):
    enam.store(con, report(row()), START, END)
    corrected = row(commodity_arrivals=77)
    for _ in range(2):
        assert enam.store(con, report(corrected, corrected), START, END) == 1
        assert [r[0] for r in con.execute("SELECT quantity FROM quantities")] == [77]
    with pytest.raises(ValueError):
        enam.store(con, {"status": 500, "data": []}, START, END)
    assert con.execute("SELECT COUNT(*) FROM quantities").fetchone()[0] == 1
    con.execute("INSERT INTO quantities (date,market,commodity,quantity,unit,source,pulled_at) "
                "VALUES ('2026-12-08','Lucknow APMC','Wheat',15,'metric tonnes','other','earlier')")
    assert enam.store(con, report(row(), corrected, corrected), START, END) == 0
    assert [tuple(r) for r in con.execute("SELECT quantity,source FROM quantities")] == [(15, "other")]


def test_saved_dashboard_response_cli(con, tmp_path, monkeypatch):
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report(row(), row(created_at="2027-01-01"))))
    monkeypatch.setattr(run.db, "connect", lambda: con)
    monkeypatch.setattr(run, "today_ist", lambda: date(2026, 12, 9))
    monkeypatch.setattr(run, "make_client", lambda: pytest.fail("saved report contacted the network"))
    assert run.main(["arrivals", "--input", str(path), "--to", "2026-12-08"]) == 0
    assert [tuple(r) for r in con.execute("SELECT source,rows,status FROM fetch_log")] == [("arrivals", 1, "ok")]
    path.write_text("upstream returned HTML")
    assert run.main(["arrivals", "--input", str(path)]) == 1
    assert [r[0] for r in con.execute("SELECT quantity FROM quantities")] == [1020.5]


@pytest.mark.parametrize(("up_count", "enam_count"), [(3, None), (None, 2), (None, None), (3, 2)])
def test_arrivals_attempts_both_sources_independently(con, monkeypatch, capsys, up_count, enam_count):
    today = END + timedelta(days=1)
    calls = []

    def up(connection, client, end):
        assert connection is con and end == END
        calls.append("UP")
        if up_count is None:
            raise ValueError("invalid report")
        return up_count

    def enam_daily(connection, day):
        assert connection is con and day == today
        calls.append("e-NAM")
        if enam_count is None:
            raise httpx.ReadTimeout("provider timed out")
        return enam_count

    monkeypatch.setattr(run, "make_client", nullcontext)
    monkeypatch.setattr(run.up_arrivals, "refresh", up)
    monkeypatch.setattr(run, "cmd_enam", enam_daily)
    if up_count is None and enam_count is None:
        with pytest.raises(ValueError, match="Neither source"):
            run.cmd_arrivals(con, today)
    else:
        assert run.cmd_arrivals(con, today) == (up_count or 0) + (enam_count or 0)
    assert calls == ["UP", "e-NAM"]
    errors = capsys.readouterr().err
    assert ("UP Krishi Vipran unavailable" in errors) == (up_count is None)
    assert ("e-NAM unavailable" in errors) == (enam_count is None)
