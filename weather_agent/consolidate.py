"""Konsolidierung: aus vielen Modellen eine Sicht mit Streuung machen.

Pro Tag und Variable:
  * Konsens       = Median der deterministischen Modelle (robust gegen Ausreisser)
  * Modellspanne  = Min/Max, Standardabweichung, Anzahl Modelle
  * Ensemble      = P10/P50/P90 über alle Ensemble-Member (falls vorhanden)
  * Regenrisiko   = Anteil der Member (bzw. Modelle) mit >= 1 mm
  * Konfidenz     = hoch / mittel / niedrig, aus der Streuung abgeleitet
  * Ausreisser    = Modelle, die deutlich vom Konsens abweichen
"""
from __future__ import annotations

import statistics
from collections import Counter
from dataclasses import dataclass, field

from .sources.base import VARIABLES, SourceResult
from .weathercodes import derive_weather

RAIN_THRESHOLD_MM = 1.0

# Regionale Modelle rechnen nur wenige Tage voraus; danach füllt Open-Meteo sie mit
# einem Globalmodell (meist ECMWF/ICON) auf. Damit kein Globalmodell doppelt zählt,
# gehen sie nur innerhalb ihrer eigenen Reichweite ein (Tage inkl. heute).
REGIONAL_DAYS = {
    "knmi_seamless": 3,
    "dmi_seamless": 3,
    "metno_seamless": 3,
    "meteoswiss_icon_seamless": 5,
}

# Ab welcher Abweichung vom Median gilt ein Modell als Ausreisser (absolut)
OUTLIER_ABS = {"sunshine_h": 3.0, "temp_max": 3.0, "temp_min": 3.0, "precip_sum": 8.0, "wind_max": 15.0, "gust_max": 20.0, "cloud_cover": 40.0}


def percentile(xs: list[float], p: float) -> float:
    """Lineare Interpolation, p in [0, 100]."""
    s = sorted(xs)
    if not s:
        raise ValueError("leere Liste")
    k = (len(s) - 1) * p / 100
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


@dataclass
class VarStats:
    consensus: float | None = None
    model_min: float | None = None
    model_max: float | None = None
    model_std: float | None = None
    n_models: int = 0
    ens_p10: float | None = None
    ens_p50: float | None = None
    ens_p90: float | None = None
    n_members: int = 0
    per_model: dict[str, float] = field(default_factory=dict)
    outliers: dict[str, float] = field(default_factory=dict)

    @property
    def low(self) -> float | None:
        """Untere Bandgrenze: Ensemble-P10 (sonst Modellminimum), schliesst den Konsens immer ein."""
        v = self.ens_p10 if self.ens_p10 is not None else self.model_min
        return v if v is None or self.consensus is None else min(v, self.consensus)

    @property
    def high(self) -> float | None:
        v = self.ens_p90 if self.ens_p90 is not None else self.model_max
        return v if v is None or self.consensus is None else max(v, self.consensus)

    @property
    def spread(self) -> float | None:
        if self.low is None or self.high is None:
            return None
        return self.high - self.low

    def to_dict(self) -> dict:
        r = lambda v: None if v is None else round(v, 1)  # noqa: E731
        return {
            "konsens": r(self.consensus),
            "band_unten": r(self.low),
            "band_oben": r(self.high),
            "modelle": {"n": self.n_models, "min": r(self.model_min), "max": r(self.model_max),
                        "std": r(self.model_std)},
            "ensemble": {"n_member": self.n_members, "p10": r(self.ens_p10), "p50": r(self.ens_p50),
                         "p90": r(self.ens_p90)} if self.n_members else None,
            "pro_modell": {k: r(v) for k, v in self.per_model.items()},
            "ausreisser": {k: r(v) for k, v in self.outliers.items()},
        }


@dataclass
class DaySummary:
    date: str
    vars: dict[str, VarStats]
    weather: str                       # aus den konsolidierten Zahlen abgeleitet
    weather_icon: str
    votes: tuple[int, int] | None      # (Modelle, die das sehen, Modelle gesamt)
    rain_probability: float | None     # 0..1
    confidence: str
    confidence_reasons: list[str]
    daylight_h: float | None = None    # astronomische Tageslänge

    def to_dict(self) -> dict:
        return {
            "datum": self.date,
            "wetter": self.weather,
            "wetter_modelle": None if self.votes is None else {"dafuer": self.votes[0], "gesamt": self.votes[1]},
            "regenwahrscheinlichkeit": None if self.rain_probability is None else round(self.rain_probability, 2),
            "tageslaenge_h": None if self.daylight_h is None else round(self.daylight_h, 1),
            "konfidenz": self.confidence,
            "konfidenz_gruende": self.confidence_reasons,
            "variablen": {k: v.to_dict() for k, v in self.vars.items()},
        }


def _var_stats(var: str, det: dict[str, float], members: list[float]) -> VarStats:
    st = VarStats(per_model=det)
    if det:
        vals = list(det.values())
        st.n_models = len(vals)
        st.consensus = statistics.median(vals)
        st.model_min, st.model_max = min(vals), max(vals)
        st.model_std = statistics.pstdev(vals) if len(vals) > 1 else 0.0
        thr = max(OUTLIER_ABS.get(var, 0), 2.5 * (st.model_std or 0))
        if len(vals) >= 4:
            st.outliers = {m: v for m, v in det.items() if abs(v - st.consensus) > thr}
    if members:
        st.n_members = len(members)
        st.ens_p10 = percentile(members, 10)
        st.ens_p50 = percentile(members, 50)
        st.ens_p90 = percentile(members, 90)
        if st.consensus is None:
            st.consensus = st.ens_p50
    return st


def _confidence(vs: dict[str, VarStats], rain_prob: float | None) -> tuple[str, list[str]]:
    score = 0
    reasons: list[str] = []
    t = vs.get("temp_max")
    if t and t.spread is not None:
        if t.spread > 6:
            score += 2
            reasons.append(f"Tmax-Streuung gross ({t.spread:.1f} °C)")
        elif t.spread > 3:
            score += 1
            reasons.append(f"Tmax-Streuung mittel ({t.spread:.1f} °C)")
    if t and t.model_std is not None and t.n_models >= 3 and t.model_std > 2:
        score += 1
        reasons.append(f"Modelle uneinig bei Tmax (σ {t.model_std:.1f} °C)")
    if rain_prob is not None and 0.3 <= rain_prob <= 0.7:
        score += 1
        reasons.append(f"Niederschlag unsicher ({rain_prob:.0%})")
    p = vs.get("precip_sum")
    if p and p.high is not None and p.consensus is not None and p.high - (p.low or 0) > 10:
        score += 1
        reasons.append(f"Niederschlagsmenge stark streuend ({p.low:.0f}–{p.high:.0f} mm)")
    level = "hoch" if score == 0 else "mittel" if score <= 2 else "niedrig"
    return level, reasons or ["Modelle weitgehend einig"]


def _cap(st: VarStats, limit: float) -> None:
    """Sonnenstunden können die Tageslänge nicht übersteigen (Rundung/Modellartefakte)."""
    for k in ("consensus", "model_min", "model_max", "ens_p10", "ens_p50", "ens_p90"):
        v = getattr(st, k)
        if v is not None:
            setattr(st, k, min(v, limit))


def _active_models(ok: list[SourceResult], dates: list[str]) -> dict[str, list[SourceResult]]:
    """Pro Tag die deterministischen Modelle, die eigenständig zählen.

    1. Regionale Modelle nur innerhalb ihrer Reichweite.
    2. Liefert ein Modell an einem Tag exakt dieselben Werte wie ein bereits
       gezähltes (z. B. weil es intern auf dasselbe Globalmodell zurückfällt),
       zählt es an diesem Tag nicht.
    """
    det = [r for r in ok if r.kind == "deterministic"]
    out: dict[str, list[SourceResult]] = {}
    for i, d in enumerate(dates):
        seen: set[tuple] = set()
        keep: list[SourceResult] = []
        for r in det:
            if d not in r.daily or i >= REGIONAL_DAYS.get(r.model, 99):
                continue
            v = r.daily[d]
            key = tuple(round(v[k], 1) if v.get(k) is not None else None
                        for k in ("temp_max", "temp_min", "precip_sum"))
            if key in seen:
                continue
            seen.add(key)
            keep.append(r)
        out[d] = keep
    return out


def consolidate(results: list[SourceResult]) -> list[DaySummary]:
    ok = [r for r in results if r.ok]
    ens = [r for r in ok if r.kind == "ensemble"]
    dates = sorted({d for r in ok for d in r.daily})
    active = _active_models(ok, dates)
    days: list[DaySummary] = []
    for d in dates:
        det_models = active[d]
        vs: dict[str, VarStats] = {}
        for var in VARIABLES:
            det = {r.model: r.daily[d][var] for r in det_models if var in r.daily[d]}
            members = [x for r in ens if d in r.daily for x in r.daily[d].get(var, [])]
            if det or members:
                vs[var] = _var_stats(var, det, members)  # type: ignore[arg-type]
        if "temp_max" not in vs:
            continue

        # Regenwahrscheinlichkeit: bevorzugt aus Ensemble-Membern
        members = [x for r in ens if d in r.daily for x in r.daily[d].get("precip_sum", [])]
        det_p = [r.daily[d]["precip_sum"] for r in det_models if "precip_sum" in r.daily[d]]
        if members:
            rain_prob = sum(x >= RAIN_THRESHOLD_MM for x in members) / len(members)
        elif det_p:
            rain_prob = sum(x >= RAIN_THRESHOLD_MM for x in det_p) / len(det_p)
        else:
            rain_prob = None

        # Wetterlage aus den konsolidierten Zahlen (nicht aus einer Mehrheitswahl der Codes)
        g = lambda var: vs[var].consensus if var in vs else None  # noqa: E731
        codes = [r.weather_code[d] for r in det_models if d in r.weather_code]
        text, icon = derive_weather(g("precip_sum"), rain_prob, g("temp_max"), g("temp_min"),
                                    g("cloud_cover"), codes)
        votes = None
        if det_p:
            wet_day = (rain_prob or 0) >= 0.5 or (g("precip_sum") or 0) >= 0.5
            n_wet = sum(x >= RAIN_THRESHOLD_MM for x in det_p)
            votes = (n_wet if wet_day else len(det_p) - n_wet, len(det_p))

        conf, reasons = _confidence(vs, rain_prob)
        daylight = next((r.daily[d]["daylight_h"] for r in ok
                         if d in r.daily and r.daily[d].get("daylight_h") is not None), None)
        if daylight is not None and "sunshine_h" in vs:
            _cap(vs["sunshine_h"], daylight)
        days.append(DaySummary(d, vs, text, icon, votes, rain_prob, conf, reasons, daylight))
    return days
