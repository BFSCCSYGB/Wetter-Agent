"""Ensemble-Vorhersagen (Open-Meteo Ensemble API).

Ensembles rechnen dasselbe Modell 20-50x mit leicht gestörten
Anfangsbedingungen. Die Streuung der Member ist das beste Mass für die
Unsicherheit einer Vorhersage. Die API liefert Stundenwerte; wir
aggregieren pro Member auf Tageswerte (Ortszeit).
"""
from __future__ import annotations

import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from ..http import HttpError, get_json
from .base import SourceResult

ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"

MODELS: dict[str, str] = {
    "ecmwf_ifs025": "ECMWF ENS (51 Member)",
    "gfs025": "NOAA GEFS (31 Member)",
    "icon_seamless": "DWD ICON-EPS (40 Member)",
    "gem_global": "GEM GEPS (21 Member)",
}

HOURLY = ["temperature_2m", "precipitation", "wind_speed_10m", "wind_gusts_10m", "cloud_cover", "sunshine_duration"]

# Stundenvariable -> [(Tagesvariable, Aggregation)]
AGG = {
    "temperature_2m": [("temp_max", max), ("temp_min", min)],
    "precipitation": [("precip_sum", sum)],
    "wind_speed_10m": [("wind_max", max)],
    "wind_gusts_10m": [("gust_max", max)],
    "cloud_cover": [("cloud_cover", lambda xs: sum(xs) / len(xs))],
    "sunshine_duration": [("sunshine_h", lambda xs: sum(xs) / 3600)],
}

def _split_key(key: str, hourly_vars: list[str], models: list[str]):
    """'temperature_2m_member05_gfs025' -> ('temperature_2m', 5, 'gfs025')."""
    for var in sorted(hourly_vars, key=len, reverse=True):
        if not key.startswith(var):
            continue
        rest = key[len(var):]
        member = 0
        m = re.match(r"^_member(\d+)", rest)
        if m:
            member = int(m.group(1))
            rest = rest[m.end():]
        model = rest[1:] if rest.startswith("_") else (models[0] if len(models) == 1 else "")
        if model in models:
            return var, member, model
    return None


def _parse(data: dict, models: list[str], min_hours: int = 18) -> list[SourceResult]:
    hourly = data.get("hourly") or {}
    times: list[str] = hourly.get("time") or []
    dates = [t[:10] for t in times]
    # series[model][member][var] = list of values per hour
    per_model: dict[str, dict[int, dict[str, list]]] = defaultdict(lambda: defaultdict(dict))
    for key, values in hourly.items():
        if key == "time":
            continue
        parsed = _split_key(key, HOURLY, models)
        if not parsed:
            continue
        var, member, model = parsed
        per_model[model][member][var] = values

    out = []
    for model in models:
        res = SourceResult(source="open-meteo-ensemble", model=model, kind="ensemble")
        members = per_model.get(model, {})
        for member, series in sorted(members.items()):
            for var, values in series.items():
                by_day: dict[str, list[float]] = defaultdict(list)
                for d, v in zip(dates, values):
                    if v is not None:
                        by_day[d].append(float(v))
                for d, xs in by_day.items():
                    if len(xs) < min_hours:   # angeschnittene Tage verwerfen
                        continue
                    for daily_var, fn in AGG[var]:
                        res.daily.setdefault(d, {}).setdefault(daily_var, []).append(round(fn(xs), 2))
        if not res.daily:
            res.error = "keine Ensemble-Daten"
        out.append(res)
    return out


def _fetch_one(params: dict, model: str) -> SourceResult:
    try:
        try:
            data = get_json(ENSEMBLE_URL, params | {"models": [model]}, timeout=40)
        except HttpError as e:   # Sonnenschein nicht verfügbar -> ohne erneut
            if e.status != 400:
                raise
            data = get_json(ENSEMBLE_URL, params | {"models": [model],
                            "hourly": [v for v in HOURLY if v != "sunshine_duration"]}, timeout=40)
        return _parse(data, [model])[0]
    except Exception as exc:  # noqa: BLE001
        return SourceResult(source="open-meteo-ensemble", model=model, kind="ensemble", error=str(exc))


def fetch(lat: float, lon: float, days: int = 7, models: list[str] | None = None,
          timezone: str = "auto") -> list[SourceResult]:
    """Ein Request pro Ensemble (parallel): bei Mehrfach-Abfragen benennt die API
    die Feld-Suffixe anders als die angefragten IDs (z. B. ncep_gefs025)."""
    models = list(models or MODELS)
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": HOURLY,
        "forecast_days": min(max(days, 1), 16),
        "timezone": timezone,
        "wind_speed_unit": "kmh",
    }
    with ThreadPoolExecutor(max_workers=len(models)) as pool:
        return list(pool.map(lambda m: _fetch_one(params, m), models))
