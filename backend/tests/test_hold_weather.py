from datetime import timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import main, market_plan
from app.config import settings
from app.engine import decide as engine
from app.language.slots import Slots
from test_decide import NEAR, TODAY, con, roads  # noqa: F401 (shared DB and road fixtures)
from test_msp import paddy


@pytest.fixture
def rising_prices(monkeypatch):
    outcome = {"horizon": 30, "q10": 0.2, "q50": 0.2, "q90": 0.2, "n": 40,
               "pooled": False, "returns": np.full(40, 0.2)}
    monkeypatch.setattr(engine.forecast, "outlook", lambda *args, **kwargs: outcome)
    monkeypatch.setattr(engine.forecast, "path", lambda *args, **kwargs: [{**outcome, "h": 1}])


@pytest.mark.parametrize("status,exposure,action,effect", [
    ("rain", "exposed", "move", "sell"),
    ("rain", "covered", "store", "protected"),
    ("rain", None, "store", "conditional"),
    ("clear", "exposed", "store", "none"),
    ("unavailable", "exposed", "store", "none"),
])
def test_weather_and_exposure_reach_the_farmer_and_saved_plan(
        con, roads, rising_prices, monkeypatch, tmp_path, status, exposure, action, effect):
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    monkeypatch.setattr(market_plan, "today_ist", lambda: TODAY)
    local = {"status": status, "source": "Open-Meteo", "from_date": TODAY.isoformat(),
             "to_date": (TODAY + timedelta(days=2)).isoformat()}
    if status == "rain":
        local.update(risk_date=TODAY.isoformat(), rain_mm=12)
    monkeypatch.setattr(engine.weather, "forecast", lambda *args: local)
    slots = {"crop": "potato", "quantity": 40, "vehicle": "tractor_trolley", "storage_exposure": exposure}
    api = TestClient(main.app)
    record = api.post("/api/ask", json={"slots": slots, "lang": "en", **NEAR}).json()
    facts = record["facts"]
    assert (facts["action"], facts["hold_weather"]) == (action, {**local, "effect": effect})
    assert facts["hold_wins"] == 10 and facts["hold_median_gain"] > 0
    assert facts["sell_on"] == (None if effect == "sell" else (TODAY + timedelta(days=30)).isoformat())
    assert facts["calendar"]["sell_window"] == (engine.this_week(TODAY) if effect == "sell" else [])
    restored, pin, lang = main.from_code(record["q"])
    assert (restored.storage_exposure, pin["lat"], pin["lon"], lang) == (exposure, NEAR["lat"], NEAR["lon"], "en")
    assert api.get(f"/api/answer/{record['id']}").json()["facts"]["hold_weather"] == facts["hold_weather"]
    market = api.post("/api/market-plan", json={**slots, **NEAR}).json()["facts"]
    assert (market["action"], market["hold_weather"]) == (action, facts["hold_weather"])


def test_historical_decision_never_looks_up_live_weather(con, roads, rising_prices, monkeypatch):
    monkeypatch.setattr(engine.weather, "forecast", lambda *args: pytest.fail("live forecast in a historical decision"))
    slots = Slots(crop="potato", quantity=40, storage_exposure="exposed")
    facts = engine.decide(con, slots, today=TODAY, origin=NEAR, weigh_msp=False)
    assert facts["action"] == "store" and "hold_weather" not in facts


def test_changing_storage_cover_keeps_the_selling_deadline(con, roads, rising_prices, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    monkeypatch.setattr(engine.weather, "forecast", lambda *args: pytest.fail("deadline already rules out holding"))
    api = TestClient(main.app)
    slots = {"crop": "potato", "quantity": 40, "sell_within_days": 0, "storage_exposure": "exposed"}
    record = api.post("/api/ask", json={"slots": slots, "lang": "en", **NEAR}).json()
    restored, _, _ = main.from_code(record["q"])
    assert (restored.sell_within_days, restored.storage_exposure) == (0, "exposed")
    changed = api.post("/api/followup", json={"id": record["id"], "text": "my crop is under cover",
                                               "q": record["q"]}).json()
    assert changed["changed"] == ["storage_exposure"]
    updated = api.get(f"/api/answer/{changed['id']}").json()
    assert updated["slots"]["sell_within_days"] == 0 and updated["slots"]["storage_exposure"] == "covered"
    assert updated["facts"]["hold_ruled_out"] and "hold_weather" not in updated["facts"]


def test_exposure_rechecks_open_procurement_without_credit_for_waiting(con, roads, rising_prices, monkeypatch):
    monkeypatch.setattr(engine.msp, "nearest_centre", lambda *args: None)
    paddy(con, 2100, 2150)
    slots = Slots(crop="paddy", quantity=40, vehicle="tractor_trolley", district="Lucknow")
    monkeypatch.setattr(engine.weather, "forecast", lambda *args: {"status": "rain"})
    def plan(exposure):
        return engine.decide(con, slots.model_copy(update={"storage_exposure": exposure}),
                             today=TODAY, origin=NEAR, check_weather=True)
    protected = plan("covered")
    assert protected["action"] == "hold"
    exposed = plan("exposed")
    assert exposed["action"] == "sell_msp" and exposed["hold_weather"]["effect"] == "sell"
    assert exposed["sell_on"] is None and exposed["calendar"]["sell_window"] == engine.this_week(TODAY)
    assert exposed["msp_centre"]["gain_per_qtl"] > protected["msp_centre"]["gain_per_qtl"]

    # The centre can also beat holding outright, before there is a reason to consult the weather.
    paddy(con, 1500, 1520)
    monkeypatch.setattr(engine.weather, "forecast", lambda *args: pytest.fail("procurement already won"))
    assert "hold_weather" not in plan("exposed")


def test_a_sell_decision_without_a_price_outlook_skips_weather(con, roads, monkeypatch):
    monkeypatch.setattr(engine.weather, "forecast", lambda *args: pytest.fail("no holding option to assess"))
    facts = engine.decide(con, Slots(crop="potato", quantity=40), today=TODAY, origin=NEAR, check_weather=True)
    assert facts["action"] == "move" and "hold_weather" not in facts
