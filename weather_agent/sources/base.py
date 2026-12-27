"""Gemeinsames Datenformat aller Quellen.

Jede Quelle liefert `SourceResult`-Objekte. Ein deterministisches Modell
(z. B. ECMWF IFS, GFS, ICON) liefert genau einen Wert pro Tag und Variable,
ein Ensemble liefert eine Liste von Member-Werten pro Tag und Variable.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# Kanonische Tagesvariablen
VARIABLES = (
    "temp_max",        # °C
    "temp_min",        # °C
    "precip_sum",      # mm
    "wind_max",        # km/h (10 m)
    "gust_max",        # km/h
    "cloud_cover",     # % Tagesmittel
    "sunshine_h",      # Sonnenscheindauer in Stunden
)


@dataclass
class SourceResult:
    source: str                 # z. B. "open-meteo", "met.no"
    model: str                  # z. B. "ecmwf_ifs025"
    kind: str = "deterministic"  # oder "ensemble"
    # daily[datum][variable] = float (deterministic) | list[float] (ensemble)
    daily: dict[str, dict[str, object]] = field(default_factory=dict)
    # optional: WMO-Wettercode pro Tag
    weather_code: dict[str, int] = field(default_factory=dict)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and bool(self.daily)
