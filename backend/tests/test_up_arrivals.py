import json
from datetime import date

import httpx
import pytest

from app import db
from app.collectors import up_arrivals

DAY = date(2026, 12, 8)
CENTRE = "ct_Barabanki"
MARKET = "Barabanki APMC"


def row(group, product, quantity):
    return {"UID": CENTRE, "MainProductCode": group, "ProductName": product, "aavakRate": quantity,
            "WholeSeleRate": "999", "PhutKarRate": "99"}


@pytest.fixture
def con(tmp_path):
    with db.connect(tmp_path / "arrivals.db") as conn:
        conn.executemany("INSERT INTO mandis (name,district) VALUES (?,?)",
                         [(MARKET, "Barabanki"), ("Safdarganj APMC", "Wrong district")])
        conn.commit()
        yield conn


def report_client(report, calls):
    def handle(request):
        payload = json.loads(request.content)
        assert request.method == "POST" and str(request.url) == up_arrivals.URL
        assert payload["CentreCode"] == CENTRE
        calls.append(payload)
        return httpx.Response(200, json={"d": report[payload["SpeciesGroupCode"]]})

    return httpx.Client(transport=httpx.MockTransport(handle))


def stored(con):
    return [tuple(r) for r in con.execute("SELECT commodity,quantity,unit,source FROM quantities ORDER BY commodity")]


def test_store_scoped_products_only_once_and_apply_revised_reports(con):
    report = {"01": [row("01", "धान कॉमन", "64"), row("01", "चावल कॉमन", "700"),
                     row("01", "धान बासमती", "100")],
              "05": [row("05", "आलू (सफेद)", "20.00"), row("05", "आलू (सफेद)", 20), row("05", "आलू (लाल)", 90),
                     row("05", "प्याज (लाल)", "0.00"), row("05", "हरी (मिर्च)", 15), row("05", "लहसुन", ""),
                     row("05", "अदरक", 3), row("05", "अदरक", 12)]}
    calls = []
    with report_client(report, calls) as client:
        assert up_arrivals.refresh(con, client, DAY, days=1) == 4
        assert len(calls) == 2 and all(call["BhavDate"] == "08/12/2026" for call in calls)
        assert stored(con) == [
            ("Green Chilli", 15, "quintal", "upkrishivipran"), ("Onion", 0, "quintal", "upkrishivipran.red_onion"),
            ("Paddy", 64, "quintal", "upkrishivipran.common_paddy"),
            ("Potato", 20, "quintal", "upkrishivipran.white_potato"),
        ]
        report["05"] = [row("05", "अदरक", 0), row("05", "हरी (मिर्च)", "-13"),
                        row("05", "प्याज (लाल)", "nan"), row("05", "आलू (सफेद)", "12 bags"),
                        row("05", "लहसुन", "9" * 500)]
        for _ in range(2):
            assert up_arrivals.refresh(con, client, DAY, days=1) == 2
        assert stored(con) == [("Ginger(Green)", 0, "quintal", "upkrishivipran"),
                               ("Paddy", 64, "quintal", "upkrishivipran.common_paddy")]


def test_fetch_window_backfills_and_rereads_recent_days(con):
    calls = []
    report = {"01": [row("01", "धान कॉमन", 10)], "05": [row("05", "लहसुन", 1)]}
    with report_client(report, calls) as client:
        assert up_arrivals.refresh(con, client, DAY) == 14
        assert len(calls) == 14 and len({c["BhavDate"] for c in calls}) == 7
        calls.clear()
        assert up_arrivals.refresh(con, client, date(2026, 12, 9)) == 4
        assert {c["BhavDate"] for c in calls} == {"08/12/2026", "09/12/2026"}
        calls.clear()
        assert up_arrivals.refresh(con, client, date(2026, 12, 13)) == 10
        assert len({c["BhavDate"] for c in calls}) == 5
        with pytest.raises(ValueError, match="1 to 14 days"):
            up_arrivals.refresh(con, client, DAY, days=15)


def test_incomplete_or_misdirected_response_preserves_previous_reports(con):
    report = {"01": [row("01", "धान कॉमन", 10)], "05": [row("05", "लहसुन", 1)]}
    with report_client(report, []) as client:
        up_arrivals.refresh(con, client, DAY, days=1)
        original = stored(con)
        report["01"] = [row("01", "धान कॉमन", 55)]
        for invalid in (None, [{"UID": "ct_Lucknow", "MainProductCode": "05"}],
                        [row("01", "लहसुन", "3")]):
            report["05"] = invalid
            with pytest.raises(ValueError, match="report"):
                up_arrivals.refresh(con, client, DAY, days=1)
            assert stored(con) == original
        report.update({"01": [], "05": []})
        assert up_arrivals.refresh(con, client, DAY, days=1) == 0
        assert not stored(con)
