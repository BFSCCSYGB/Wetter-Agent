"""Orchestrierung: Ort auflösen, Quellen parallel abfragen, konsolidieren."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone

from . import geocode
from .consolidate import DaySummary, consolidate
from .sources import ensemble, metno, openmeteo
from .sources.base import SourceResult

ALL_SOURCES = ("models", "ensemble", "metno")


@dataclass
class Report:
    location: geocode.Location
    timezone: str
    days: list[DaySummary]
    sources: list[SourceResult]
    generated_at: str

    def source_status(self) -> list[dict]:
        return [{"quelle": s.source, "modell": s.model, "typ": s.kind,
                 "ok": s.ok, "fehler": s.error} for s in self.sources]

    def to_dict(self) -> dict:
        return {
            "ort": self.location.to_dict(),
            "zeitzone": self.timezone,
            "erstellt": self.generated_at,
            "quellen": self.source_status(),
            "tage": [d.to_dict() for d in self.days],
        }


def forecast(query: str, days: int = 7, sources: tuple[str, ...] = ALL_SOURCES,
             models: list[str] | None = None) -> Report:
    loc = geocode.resolve(query)
    lat, lon = loc.latitude, loc.longitude
    results: list[SourceResult] = []
    tz = loc.timezone

    with ThreadPoolExecutor(max_workers=4) as pool:
        f_models = pool.submit(openmeteo.fetch, lat, lon, days, models, tz) if "models" in sources else None
        f_ens = pool.submit(ensemble.fetch, lat, lon, days, None, tz) if "ensemble" in sources else None
        f_metno = pool.submit(metno.fetch_raw, lat, lon) if "metno" in sources else None

        if f_models:
            try:
                res, tz_resolved = f_models.result()
                results += res
                if tz == "auto":
                    tz = tz_resolved
            except Exception as e:  # noqa: BLE001
                results.append(SourceResult("open-meteo", "multi-model", error=str(e)))
        if f_ens:
            try:
                results += f_ens.result()
            except Exception as e:  # noqa: BLE001
                results.append(SourceResult("open-meteo-ensemble", "ensemble", kind="ensemble", error=str(e)))
        if f_metno:
            try:
                results.append(metno.parse(f_metno.result(), tz if tz != "auto" else "UTC"))
            except Exception as e:  # noqa: BLE001
                results.append(SourceResult("met.no", "metno_locationforecast", error=str(e)))

    summaries = consolidate(results)[:days]
    if not summaries:
        errors = "; ".join(f"{r.model}: {r.error}" for r in results if r.error)
        raise RuntimeError(f"Keine Quelle lieferte Daten. {errors}")
    return Report(loc, tz, summaries, results, datetime.now(timezone.utc).isoformat(timespec="minutes"))
