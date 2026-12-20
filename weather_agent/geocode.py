"""Ortsname -> Koordinaten (Open-Meteo Geocoding API)."""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict

from .http import get_json

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"


@dataclass
class Location:
    name: str
    latitude: float
    longitude: float
    timezone: str = "auto"
    country: str = ""
    admin1: str = ""
    elevation: float | None = None

    @property
    def label(self) -> str:
        parts = [self.name, self.admin1, self.country]
        return ", ".join(p for p in parts if p)

    def to_dict(self) -> dict:
        return asdict(self) | {"label": self.label}


_COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*[,; ]\s*(-?\d+(?:\.\d+)?)\s*$")


def resolve(query: str, language: str = "de") -> Location:
    """Akzeptiert 'Zürich', 'Paris, FR' oder '47.37,8.54'."""
    m = _COORD_RE.match(query)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        return Location(name=f"{lat:.3f}, {lon:.3f}", latitude=lat, longitude=lon)

    name, _, country = query.partition(",")
    params = {"name": name.strip(), "count": 10, "language": language, "format": "json"}
    data = get_json(GEOCODE_URL, params)
    results = data.get("results") or []
    if country.strip():
        c = country.strip().lower()
        filtered = [
            r for r in results
            if c in (r.get("country_code", "").lower(), r.get("country", "").lower(), r.get("admin1", "").lower())
        ]
        results = filtered or results
    if not results:
        raise LookupError(f"Ort nicht gefunden: {query!r}")
    r = results[0]
    return Location(
        name=r["name"],
        latitude=r["latitude"],
        longitude=r["longitude"],
        timezone=r.get("timezone") or "auto",
        country=r.get("country", ""),
        admin1=r.get("admin1", ""),
        elevation=r.get("elevation"),
    )
