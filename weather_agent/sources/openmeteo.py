"""Deterministische Globalmodelle über die Open-Meteo Forecast API.

Open-Meteo stellt die Rohausgaben vieler nationaler Wetterdienste bereit
(ECMWF, NOAA, DWD, Météo-France, UK Met Office, JMA, ...). Mit dem Parameter
`models=` kommen alle Modelle in einer Antwort, die Felder tragen dann das
Modell als Suffix, z. B. `temperature_2m_max_ecmwf_ifs025`.
"""
from __future__ import annotations

from ..http import HttpError, get_json
from .base import SourceResult

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# Modell-ID -> lesbarer Name
MODELS: dict[str, str] = {
    "ecmwf_ifs025": "ECMWF IFS (EU)",
    "ecmwf_aifs025_single": "ECMWF AIFS (KI)",
    "gfs_seamless": "NOAA GFS (US)",
    "icon_seamless": "DWD ICON (DE)",
    "gem_seamless": "GEM (CA)",
    "meteofrance_seamless": "Météo-France ARPEGE/AROME",
    "ukmo_seamless": "UK Met Office",
    "jma_seamless": "JMA (JP)",
    "cma_grapes_global": "CMA GRAPES (CN)",
    "bom_access_global": "BOM ACCESS (AU)",
    "knmi_seamless": "KNMI Harmonie (NL)",
    "dmi_seamless": "DMI Harmonie (DK)",
    "metno_seamless": "MET Nordic (NO)",
    "meteoswiss_icon_seamless": "MeteoSchweiz ICON-CH",
}

DAILY_MAP = {
    "temperature_2m_max": "temp_max",
    "temperature_2m_min": "temp_min",
    "precipitation_sum": "precip_sum",
    "wind_speed_10m_max": "wind_max",
    "wind_gusts_10m_max": "gust_max",
    "cloud_cover_mean": "cloud_cover",
    "sunshine_duration": "sunshine_h",
    "daylight_duration": "daylight_h",
}
# Umrechnung in die kanonische Einheit (Sekunden -> Stunden)
SCALE = {"sunshine_duration": 1 / 3600, "daylight_duration": 1 / 3600}
OPTIONAL = ("sunshine_duration", "daylight_duration")


def _parse(data: dict, models: list[str]) -> list[SourceResult]:
    daily = data.get("daily") or {}
    dates: list[str] = daily.get("time") or []
    out: list[SourceResult] = []
    for model in models:
        res = SourceResult(source="open-meteo", model=model)
        single = len(models) == 1
        for om_var, var in DAILY_MAP.items():
            key = om_var if single and om_var in daily else f"{om_var}_{model}"
            values = daily.get(key)
            if not values:
                continue
            for d, v in zip(dates, values):
                if v is not None:
                    res.daily.setdefault(d, {})[var] = float(v) * SCALE.get(om_var, 1)
        codes = daily.get("weather_code" if single and "weather_code" in daily else f"weather_code_{model}") or []
        for d, c in zip(dates, codes):
            if c is not None:
                res.weather_code[d] = int(c)
        if not res.daily:
            res.error = "keine Daten für diesen Ort/Zeitraum (Modellgebiet?)"
        out.append(res)
    return out


def fetch(lat: float, lon: float, days: int = 7, models: list[str] | None = None,
          timezone: str = "auto") -> tuple[list[SourceResult], str]:
    """Liefert (Ergebnisse pro Modell, aufgelöste Zeitzone)."""
    models = list(models or MODELS)
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": list(DAILY_MAP) + ["weather_code"],
        "models": models,
        "forecast_days": min(max(days, 1), 16),
        "timezone": timezone,
        "wind_speed_unit": "kmh",
    }
    try:
        data = get_json(FORECAST_URL, params)
        return _parse(data, models), data.get("timezone", "UTC")
    except HttpError as e:
        if e.status != 400:
            raise
    # Sonnenschein/Tageslänge sind Zusatzwerte: bei Ablehnung ohne sie erneut versuchen.
    params["daily"] = [v for v in params["daily"] if v not in OPTIONAL]
    try:
        data = get_json(FORECAST_URL, params)
        return _parse(data, models), data.get("timezone", "UTC")
    except HttpError as e:
        if e.status != 400 or len(models) == 1:
            raise
    # Ein unbekanntes Modell lässt die ganze Anfrage scheitern -> einzeln holen.
    results: list[SourceResult] = []
    tz = "UTC"
    for m in models:
        try:
            data = get_json(FORECAST_URL, params | {"models": [m]})
            tz = data.get("timezone", tz)
            results.extend(_parse(data, [m]))
        except Exception as exc:  # noqa: BLE001
            results.append(SourceResult(source="open-meteo", model=m, error=str(exc)))
    return results, tz
