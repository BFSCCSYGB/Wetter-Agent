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
from .weathercodes import describe, category

RAIN_THRESHOLD_MM = 1.0

# Ab welcher Abweichung vom Median gilt ein Modell als Ausreisser (absolut)
OUTLIER_ABS = {"temp_max": 3.0, "temp_min": 3.0, "precip_sum": 8.0, "wind_max": 15.0, "gust_max": 20.0, "cloud_cover": 40.0}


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
    weather_code: int | None
    weather_agreement: float | None   # Anteil Modelle mit gleicher Wetterkategorie
    rain_probability: float | None     # 0..1
    confidence: str
    confidence_reasons: list[str]

    def to_dict(self) -> dict:
        return {
            "datum": self.date,
            "wetter": describe(self.weather_code) if self.weather_code is not None else None,
            "wettercode": self.weather_code,
            "wetter_uebereinstimmung": None if self.weather_agreement is None else round(self.weather_agreement, 2),
            "regenwahrscheinlichkeit": None if self.rain_probability is None else round(self.rain_probability, 2),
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
        reasons.append(f"Regen unsicher ({rain_prob:.0%})")
    p = vs.get("precip_sum")
    if p and p.high is not None and p.consensus is not None and p.high - (p.low or 0) > 10:
        score += 1
        reasons.append(f"Niederschlagsmenge stark streuend ({p.low:.0f}–{p.high:.0f} mm)")
    level = "hoch" if score == 0 else "mittel" if score <= 2 else "niedrig"
    return level, reasons or ["Modelle weitgehend einig"]


def consolidate(results: list[SourceResult]) -> list[DaySummary]:
    ok = [r for r in results if r.ok]
    dates = sorted({d for r in ok for d in r.daily})
    days: list[DaySummary] = []
    for d in dates:
        vs: dict[str, VarStats] = {}
        for var in VARIABLES:
            det = {r.model: r.daily[d][var] for r in ok
                   if r.kind == "deterministic" and d in r.daily and var in r.daily[d]}
            members = [x for r in ok if r.kind == "ensemble" and d in r.daily
                       for x in r.daily[d].get(var, [])]
            if det or members:
                vs[var] = _var_stats(var, det, members)  # type: ignore[arg-type]
        if "temp_max" not in vs:
            continue

        # Regenwahrscheinlichkeit: bevorzugt aus Ensemble-Membern
        members = [x for r in ok if r.kind == "ensemble" and d in r.daily
                   for x in r.daily[d].get("precip_sum", [])]
        if members:
            rain_prob = sum(x >= RAIN_THRESHOLD_MM for x in members) / len(members)
        elif "precip_sum" in vs and vs["precip_sum"].per_model:
            vals = list(vs["precip_sum"].per_model.values())
            rain_prob = sum(x >= RAIN_THRESHOLD_MM for x in vals) / len(vals)
        else:
            rain_prob = None

        # Wetterlage: häufigste Kategorie, darin der häufigste Code
        codes = [r.weather_code[d] for r in ok if d in r.weather_code]
        code, agreement = None, None
        if codes:
            cats = Counter(category(c) for c in codes)
            top_cat, n = cats.most_common(1)[0]
            code = Counter(c for c in codes if category(c) == top_cat).most_common(1)[0][0]
            agreement = n / len(codes)

        conf, reasons = _confidence(vs, rain_prob)
        days.append(DaySummary(d, vs, code, agreement, rain_prob, conf, reasons))
    return days
