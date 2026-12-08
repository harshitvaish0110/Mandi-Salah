from datetime import date

import httpx
import pytest

from app.engine import weather


DAY = date(2026, 12, 9)
ORIGIN = {"lat": 26.84321, "lon": 80.93211}


def payload(mm):
    return {"daily": {"time": ["2026-12-09", "2026-12-10", "2026-12-11"], "precipitation_sum": mm},
            "daily_units": {"precipitation_sum": "mm"}}


@pytest.fixture(autouse=True)
def clear_cache():
    weather._cache.clear()
    yield
    weather._cache.clear()


def test_rain_check_uses_rounded_location_and_reuses_fresh_forecast(monkeypatch):
    now = 10_000
    monkeypatch.setattr(weather, "monotonic", lambda: now)
    calls = []

    def respond(req):
        calls.append(req)
        assert req.url.params["latitude"] == "26.8"
        assert req.url.params["longitude"] == "80.9"
        assert req.url.params["timezone"] == "Asia/Kolkata"
        assert req.url.params["forecast_days"] == "3"
        assert req.extensions["timeout"]["read"] <= 3
        return httpx.Response(200, json=payload([0, 10, 50] if len(calls) == 1 else [0, 9.9, 0]))

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        first = weather.forecast(client, ORIGIN, DAY)
        assert first["status"] == "rain"
        assert (first["risk_date"], first["rain_mm"]) == ("2026-12-10", 10)
        assert (first["source"], first["from_date"], first["to_date"]) == ("Open-Meteo", "2026-12-09", "2026-12-11")
        assert weather.forecast(client, {"lat": 26.84, "lon": 80.91}, DAY) == first
        assert len(calls) == 1
        now += 3601
        assert weather.forecast(client, ORIGIN, DAY)["status"] == "clear"
        assert len(calls) == 2


@pytest.mark.parametrize("body", [
    {}, [], {"daily": {}}, payload([0, None, 0]), payload([0, 0]), payload([0, False, 0]),
    payload([0, -1, 0]), payload([0, "12", 0]),
    {**payload([0, 0, 0]), "daily_units": {"precipitation_sum": "inch"}},
    {**payload([0, 0, 0]), "daily": {"time": ["2026-12-08", "2026-12-09", "2026-12-10"],
                                      "precipitation_sum": [0, 0, 0]}},
])
def test_incomplete_or_wrong_forecast_is_unavailable(body):
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))) as client:
        assert weather.forecast(client, ORIGIN, DAY)["status"] == "unavailable"


@pytest.mark.parametrize("outcome", ["timeout", "http_error", "broken_json"])
def test_provider_failure_is_temporarily_cached_then_recovers(outcome, monkeypatch):
    now = 100
    monkeypatch.setattr(weather, "monotonic", lambda: now)
    calls = []

    def respond(req):
        calls.append(req)
        if len(calls) > 1:
            return httpx.Response(200, json=payload([0, 1, 0]))
        if outcome == "timeout":
            raise httpx.ReadTimeout("timed out", request=req)
        return httpx.Response(429 if outcome == "http_error" else 200, content=b"unavailable")

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert weather.forecast(client, ORIGIN, DAY)["status"] == "unavailable"
        assert weather.forecast(client, ORIGIN, DAY)["status"] == "unavailable"
        assert len(calls) == 1
        now += 61
        assert weather.forecast(client, ORIGIN, DAY)["status"] == "clear"


def test_offline_or_invalid_coordinates_skip_provider():
    def unexpected(_):
        pytest.fail("A weather request requires both a live client and a valid location")

    with httpx.Client(transport=httpx.MockTransport(unexpected)) as client:
        for origin in (None, {}, {"lat": 91, "lon": 80}, {"lat": 26, "lon": float("nan")}):
            assert weather.forecast(client, origin, DAY)["status"] == "unavailable"
    assert weather.forecast(None, ORIGIN, DAY)["status"] == "unavailable"
