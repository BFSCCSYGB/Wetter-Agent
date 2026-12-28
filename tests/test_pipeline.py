"""Offline-Tests mit synthetischen API-Antworten (gleiche Struktur wie die echten APIs)."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

import pytest

from weather_agent import render, service
from weather_agent.consolidate import percentile
from weather_agent.sources import ensemble, metno, openmeteo

DATES = [f"2026-12-{d:02d}" for d in range(21, 26)]


def fake_forecast(params):
    models = params["models"]
    daily = {"time": DATES}
    for i, m in enumerate(models):
        offset = 8.0 if m == "jma_seamless" else i * 0.3     # JMA als Ausreisser
        daily[f"temperature_2m_max_{m}"] = [5 + offset + k for k in range(len(DATES))]
        daily[f"temperature_2m_min_{m}"] = [-1 + offset / 2 for _ in DATES]
        daily[f"precipitation_sum_{m}"] = [0.0, 2.0 + i, 0.0, 10.0, 0.2]
        daily[f"wind_speed_10m_max_{m}"] = [10 + i] * len(DATES)
        daily[f"wind_gusts_10m_max_{m}"] = [25 + i] * len(DATES)
        daily[f"cloud_cover_mean_{m}"] = [50] * len(DATES)
        daily[f"weather_code_{m}"] = [1, 63, 2, 65, 3]
        daily[f"sunshine_duration_{m}"] = [3600.0 * (2 + i % 4)] * len(DATES)
        daily[f"daylight_duration_{m}"] = [9 * 3600.0] * len(DATES)
    # ein Modell ohne Daten (ausserhalb seines Gebiets)
    for k in list(daily):
        if k.endswith("_knmi_seamless"):
            daily[k] = [None] * len(DATES)
    return {"timezone": "Europe/Zurich", "daily": daily}


def fake_ensemble(params):
    rnd = random.Random(1)
    start = datetime(2026, 12, 21)
    times = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(24 * len(DATES))]
    hourly = {"time": times}
    for m, n in (("ecmwf_ifs025", 50), ("gfs025", 30)):
        for member in range(n + 1):
            suf = (f"_member{member:02d}" if member else "") + f"_{m}"
            hourly["temperature_2m" + suf] = [3 + 4 * ((h % 24) / 24) + rnd.gauss(0, 1) for h in range(len(times))]
            hourly["precipitation" + suf] = [max(0.0, rnd.gauss(0, 0.3)) for _ in times]
            hourly["wind_speed_10m" + suf] = [12.0] * len(times)
            hourly["wind_gusts_10m" + suf] = [30.0] * len(times)
            hourly["cloud_cover" + suf] = [60.0] * len(times)
            hourly["sunshine_duration" + suf] = [3600.0 if 9 <= h % 24 < 14 else 0.0 for h in range(len(times))]
    return {"timezone": "Europe/Zurich", "hourly": hourly}


def fake_metno():
    start = datetime(2026, 12, 20, 23, tzinfo=timezone.utc)
    ts = []
    for h in range(0, 60):
        t = start + timedelta(hours=h)
        ts.append({"time": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "data": {
            "instant": {"details": {"air_temperature": 4.0 + (h % 24) / 6, "wind_speed": 3.0, "cloud_area_fraction": 80}},
            "next_1_hours": {"summary": {"symbol_code": "lightrain"}, "details": {"precipitation_amount": 0.1}},
            "next_6_hours": {"summary": {"symbol_code": "rain"}, "details": {"precipitation_amount": 0.6}}}})
    for h in range(60, 120, 6):
        t = start + timedelta(hours=h)
        ts.append({"time": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "data": {
            "instant": {"details": {"air_temperature": 5.0, "wind_speed": 4.0}},
            "next_6_hours": {"summary": {"symbol_code": "cloudy"}, "details": {"precipitation_amount": 1.2}}}})
    return {"properties": {"timeseries": ts}}


@pytest.fixture
def fake_apis(monkeypatch):
    def get_json(url, params=None, **kw):
        if "geocoding" in url:
            return {"results": [{"name": "Zürich", "latitude": 47.37, "longitude": 8.54,
                                 "timezone": "Europe/Zurich", "country": "Schweiz", "admin1": "Zürich"}]}
        if "ensemble" in url:
            return fake_ensemble(params)
        if "api.open-meteo.com" in url:
            return fake_forecast(params)
        if "met.no" in url:
            return fake_metno()
        raise AssertionError(url)

    for mod in ("weather_agent.geocode", "weather_agent.sources.openmeteo",
                "weather_agent.sources.ensemble", "weather_agent.sources.metno"):
        monkeypatch.setattr(f"{mod}.get_json", get_json)


def test_percentile():
    assert percentile([1, 2, 3, 4, 5], 50) == 3
    assert percentile([0, 10], 10) == pytest.approx(1)


def test_full_pipeline(fake_apis):
    rep = service.forecast("Zürich", days=5)
    assert rep.location.name == "Zürich"
    assert len(rep.days) == 5
    status = {s.model: s.ok for s in rep.sources}
    assert status["ecmwf_ifs025"] and status["metno_locationforecast"] and status["gfs025"]
    assert status["knmi_seamless"] is False          # sauber als "keine Daten" markiert

    d0 = rep.days[0]
    t = d0.vars["temp_max"]
    # 13 Open-Meteo-Modelle + met.no
    assert t.n_models == len(openmeteo.MODELS) - 1 + 1
    assert t.n_members == 51 + 31
    assert t.ens_p10 < t.ens_p50 < t.ens_p90
    assert "jma_seamless" in t.outliers               # Ausreisser erkannt
    assert d0.weather and d0.votes and d0.votes[1] == t.n_models


def test_rain_probability_and_confidence(fake_apis):
    rep = service.forecast("Zürich", days=5)
    for d in rep.days:
        assert 0 <= d.rain_probability <= 1
        assert d.confidence in ("hoch", "mittel", "niedrig")


def test_renderers(fake_apis):
    rep = service.forecast("Zürich", days=5)
    table = render.render_table(rep, detail=True)
    assert "Zürich" in table and "Tmax" in table and "ECMWF IFS" in table
    assert "| Tag |" in render.render_markdown(rep)
    compact = render.compact_for_llm(rep)
    assert compact["tage"][0]["tmax_c"]["konsens"] is not None
    import json
    json.loads(render.render_json(rep))


def test_metno_precip_no_double_count():
    res = metno.parse(fake_metno(), "UTC")
    # 21.12. UTC: 24 Stundenschritte à 0.1 mm (nicht zusätzlich die 6h-Summen)
    assert res.daily["2026-12-21"]["precip_sum"] == pytest.approx(2.4)


def test_ensemble_key_split():
    assert ensemble._split_key("temperature_2m_member05_gfs025", ensemble.HOURLY, ["gfs025", "ecmwf_ifs025"]) \
        == ("temperature_2m", 5, "gfs025")
    assert ensemble._split_key("wind_gusts_10m_ecmwf_ifs025", ensemble.HOURLY, ["gfs025", "ecmwf_ifs025"]) \
        == ("wind_gusts_10m", 0, "ecmwf_ifs025")


def test_coordinates_input(fake_apis):
    rep = service.forecast("47.37, 8.54", days=3)
    assert rep.timezone == "Europe/Zurich"
    assert len(rep.days) == 3


def _det(model, daily):
    from weather_agent.sources.base import SourceResult
    return SourceResult("open-meteo", model, daily=daily)


def test_regional_models_only_within_range():
    from weather_agent.consolidate import _active_models
    dates = [f"2027-01-0{i}" for i in range(1, 8)]
    glob = _det("ecmwf_ifs025", {d: {"temp_max": 1.0, "temp_min": -3.0, "precip_sum": 0.0} for d in dates})
    reg = _det("knmi_seamless", {d: {"temp_max": 2.0 + i, "temp_min": -2.0, "precip_sum": 1.0} for i, d in enumerate(dates)})
    act = _active_models([glob, reg], dates)
    assert [r.model for r in act[dates[0]]] == ["ecmwf_ifs025", "knmi_seamless"]
    assert [r.model for r in act[dates[3]]] == ["ecmwf_ifs025"]       # ausserhalb der Reichweite


def test_identical_models_count_once():
    from weather_agent.consolidate import _active_models
    v = {"temp_max": 1.04, "temp_min": -3.0, "precip_sum": 2.0}
    act = _active_models([_det("gfs_seamless", {"2027-01-01": dict(v)}), _det("jma_seamless", {"2027-01-01": dict(v)})],
                         ["2027-01-01"])
    assert len(act["2027-01-01"]) == 1


def test_weather_label_consistent_with_precip():
    from weather_agent.weathercodes import derive_weather
    # Der gemeldete Fall: Median 0 mm, aber 72 % der Ensemble-Läufe nass, -4 °C
    assert derive_weather(0.0, 0.72, -4, -16, None, [75, 3, 3])[0] == "Leichter Schneefall"
    # Trocken, auch wenn einzelne Modelle "starken Schneefall" melden
    assert derive_weather(0.0, 0.1, -4, -16, 90, [75, 3, 3, 2])[0] == "Bedeckt"
    assert derive_weather(0.2, 0.4, -4, -16, 30, [])[0] == "Überwiegend klar, Schnee möglich"
    assert derive_weather(20.0, 0.95, -2, -8, 100, [])[0] == "Starker Schneefall"
    assert derive_weather(8.0, 0.9, 9, 4, 100, [])[0] == "Regen"
    assert derive_weather(3.0, 0.8, 3, -1, 100, [])[0] == "Leichter Schneeregen"


def test_sunshine(fake_apis):
    rep = service.forecast("Zürich", days=5)
    sun = rep.days[0].vars["sunshine_h"]
    assert sun.n_models >= 10 and sun.n_members == 82
    assert 2 <= sun.consensus <= 5 and sun.ens_p50 == pytest.approx(5)
    assert rep.days[0].daylight_h == pytest.approx(9)
    assert "Sonne h" in render.render_table(rep)


def test_sunshine_rejected_falls_back(monkeypatch):
    from weather_agent.http import HttpError

    def get_json(url, params=None, **kw):
        if "sunshine_duration" in params["daily"]:
            raise HttpError(400, url, "unknown variable")
        return fake_forecast(params)
    monkeypatch.setattr("weather_agent.sources.openmeteo.get_json", get_json)
    res, _ = openmeteo.fetch(47.37, 8.54, 5)
    assert sum(r.ok for r in res) >= 10


def test_outlier_text_names_variable_and_deviation(fake_apis):
    rep = service.forecast("Zürich", days=5)
    txt = " ".join(render.outlier_texts(rep.days[0]))
    assert "Tmax-Ausreisser" in txt and "JMA (JP) mit" in txt and "über dem Konsens" in txt
