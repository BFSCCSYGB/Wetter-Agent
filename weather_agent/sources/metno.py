"""MET Norway Locationforecast 2.0 (api.met.no) – unabhängiger zweiter Anbieter.

Liefert weltweit Vorhersagen (ECMWF-basiert, in Skandinavien hochaufgelöst).
Nutzungsbedingungen verlangen einen aussagekräftigen User-Agent.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone as dt_tz
from zoneinfo import ZoneInfo

from ..http import get_json
from .base import SourceResult

URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"

# met.no symbol_code -> grober WMO-Code (für die Konsens-Wetterlage)
_SYMBOL_TO_WMO = {
    "clearsky": 0, "fair": 1, "partlycloudy": 2, "cloudy": 3, "fog": 45,
    "lightrain": 61, "rain": 63, "heavyrain": 65,
    "lightrainshowers": 80, "rainshowers": 81, "heavyrainshowers": 82,
    "lightsleet": 66, "sleet": 67, "heavysleet": 67,
    "lightsnow": 71, "snow": 73, "heavysnow": 75,
    "lightsnowshowers": 85, "snowshowers": 86, "heavysnowshowers": 86,
    "rainandthunder": 95, "heavyrainandthunder": 95, "lightrainandthunder": 95,
    "rainshowersandthunder": 95, "snowandthunder": 95,
}


def _symbol_to_wmo(symbol: str | None) -> int | None:
    if not symbol:
        return None
    base = symbol.split("_")[0]
    return _SYMBOL_TO_WMO.get(base)


def parse(data: dict, tz_name: str) -> SourceResult:
    tz = ZoneInfo(tz_name) if tz_name and tz_name != "auto" else dt_tz.utc
    series = data["properties"]["timeseries"]
    temps: dict[str, list[float]] = defaultdict(list)
    winds: dict[str, list[float]] = defaultdict(list)
    clouds: dict[str, list[float]] = defaultdict(list)
    precip: dict[str, float] = defaultdict(float)
    symbols: dict[str, list[int]] = defaultdict(list)

    parsed_times = [datetime.fromisoformat(s["time"].replace("Z", "+00:00")) for s in series]
    for i, step in enumerate(series):
        t = parsed_times[i].astimezone(tz)
        d = t.date().isoformat()
        inst = step["data"]["instant"]["details"]
        if "air_temperature" in inst:
            temps[d].append(inst["air_temperature"])
        if "wind_speed" in inst:
            winds[d].append(inst["wind_speed"] * 3.6)   # m/s -> km/h
        if "cloud_area_fraction" in inst:
            clouds[d].append(inst["cloud_area_fraction"])
        # Niederschlag: Schrittweite bestimmt, welches Intervall wir nehmen
        dt_h = (parsed_times[i + 1] - parsed_times[i]).total_seconds() / 3600 if i + 1 < len(series) else None
        block = None
        if dt_h == 1:
            block = step["data"].get("next_1_hours")
        elif dt_h == 6:
            block = step["data"].get("next_6_hours")
        if block:
            precip[d] += block.get("details", {}).get("precipitation_amount", 0.0)
            code = _symbol_to_wmo(block.get("summary", {}).get("symbol_code"))
            if code is not None and 8 <= t.hour <= 20:
                symbols[d].append(code)

    res = SourceResult(source="met.no", model="metno_locationforecast")
    for d, ts in temps.items():
        # Tage mit zu wenigen Stützpunkten (Anfang/Ende) auslassen
        if len(ts) < 4:
            continue
        res.daily[d] = {
            "temp_max": round(max(ts), 1),
            "temp_min": round(min(ts), 1),
            "precip_sum": round(precip.get(d, 0.0), 1),
        }
        if winds.get(d):
            res.daily[d]["wind_max"] = round(max(winds[d]), 1)
        if clouds.get(d):
            res.daily[d]["cloud_cover"] = round(sum(clouds[d]) / len(clouds[d]), 0)
        if symbols.get(d):
            res.weather_code[d] = max(symbols[d])   # "schlimmstes" Wetter des Tages
    return res


def fetch_raw(lat: float, lon: float) -> dict:
    return get_json(URL, {"lat": round(lat, 4), "lon": round(lon, 4)})


def fetch(lat: float, lon: float, tz_name: str = "UTC") -> list[SourceResult]:
    return [parse(fetch_raw(lat, lon), tz_name)]
