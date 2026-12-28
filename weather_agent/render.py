"""Ausgabe: Konsolen-Tabelle, Markdown, JSON."""
from __future__ import annotations

import json
import os
import sys
from datetime import date

from .consolidate import DaySummary, VarStats
from .service import Report
from .sources import ensemble, openmeteo

WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
MODEL_NAMES = {**openmeteo.MODELS, "metno_locationforecast": "MET Norway (met.no)"}
ENS_NAMES = ensemble.MODELS

_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def _weather(d: DaySummary, icon: bool = False) -> str:
    txt = f"{d.weather_icon} {d.weather}" if icon else d.weather
    if d.votes:
        txt += f" ({d.votes[0]}/{d.votes[1]})"
    return txt


def _sun(d: DaySummary) -> str:
    s = _band(d.vars.get("sunshine_h"), "{:.1f}")
    if s != "–" and d.daylight_h is not None:
        s += f" /{d.daylight_h:.0f}"
    return s


OUTLIER_VARS = (("temp_max", "Tmax", "°C"), ("temp_min", "Tmin", "°C"),
                ("precip_sum", "Niederschlag", "mm"), ("sunshine_h", "Sonne", "h"))


def outlier_texts(d: DaySummary) -> list[str]:
    """Ausreisser je Grösse: Modell, Wert und Abweichung vom Konsens."""
    out = []
    for var, label, unit in OUTLIER_VARS:
        st = d.vars.get(var)
        if not st or not st.outliers or st.consensus is None:
            continue
        items = "; ".join(f"{MODEL_NAMES.get(m, m)} mit {x:.1f} {unit}, {abs(x - st.consensus):.1f} {unit} "
                          f"{'über' if x > st.consensus else 'unter'} dem Konsens" for m, x in st.outliers.items())
        out.append(f"{label}-Ausreisser (Konsens {st.consensus:.1f} {unit}): {items}")
    return out


def _day_label(d: str) -> str:
    dt = date.fromisoformat(d)
    return f"{WEEKDAYS[dt.weekday()]} {dt.day:02d}.{dt.month:02d}."


def _band(v: VarStats | None, fmt: str = "{:.0f}") -> str:
    if v is None or v.consensus is None:
        return "–"
    s = fmt.format(v.consensus)
    if v.low is not None and v.high is not None:
        s += f" ({fmt.format(v.low)}…{fmt.format(v.high)})"
    return s


def _conf(level: str) -> str:
    return {"hoch": _c("hoch", "32"), "mittel": _c("mittel", "33"), "niedrig": _c("niedrig", "31")}[level]


def _visible_len(s: str) -> int:
    import re
    return len(re.sub(r"\033\[[0-9;]*m", "", s))


def _table(rows: list[list[str]], header: list[str]) -> str:
    widths = [max(_visible_len(r[i]) for r in rows + [header]) for i in range(len(header))]
    def line(r):
        return "  ".join(c + " " * (w - _visible_len(c)) for c, w in zip(r, widths))
    sep = "  ".join("─" * w for w in widths)
    return "\n".join([_c(line(header), "1"), sep] + [line(r) for r in rows])


def _sources_line(report: Report) -> str:
    det = [s for s in report.sources if s.ok and s.kind == "deterministic"]
    ens = [s for s in report.sources if s.ok and s.kind == "ensemble"]
    n_members = sum(len(next(iter(s.daily.values())).get("temp_max", [])) for s in ens if s.daily)
    failed = [s.model for s in report.sources if not s.ok]
    txt = f"{len(det)} Modelle, {len(ens)} Ensembles ({n_members} Member)"
    if failed:
        txt += _c(f" · ohne Daten: {', '.join(failed)}", "2")
    return txt


def render_table(report: Report, detail: bool = False) -> str:
    loc = report.location
    out = [
        _c(f"Wetter für {loc.label}", "1;36") + f"  ({loc.latitude:.2f}, {loc.longitude:.2f}, {report.timezone})",
        "Quellen: " + _sources_line(report),
        "Werte: Konsens = Median der Modelle; Klammer = Ensemble P10…P90 (sonst Modell-Min…Max); Wetter (x/n) = so viele Modelle sehen das",
        "",
    ]
    rows = []
    for d in report.days:
        v = d.vars
        rows.append([
            _day_label(d.date),
            _weather(d),
            _band(v.get("temp_max")),
            _band(v.get("temp_min")),
            _sun(d),
            _band(v.get("precip_sum"), "{:.1f}"),
            "–" if d.rain_probability is None else f"{d.rain_probability:.0%}",
            _band(v.get("gust_max")),
            _conf(d.confidence),
        ])
    out.append(_table(rows, ["Tag", "Wetter", "Tmax °C", "Tmin °C", "Sonne h", "Niederschlag mm", "P(≥1mm)", "Böen km/h", "Konfidenz"]))

    notes = []
    for d in report.days:
        out_t = outlier_texts(d)
        if d.confidence != "hoch" or out_t:
            parts = (d.confidence_reasons if d.confidence != "hoch" else []) + out_t
            n = f"  {_day_label(d.date)}: " + "; ".join(parts)
            notes.append(n)
    if notes:
        out += ["", _c("Unsicherheiten:", "1")] + notes

    if detail:
        out.append("")
        out.append(render_model_detail(report))
    return "\n".join(out)


def render_model_detail(report: Report) -> str:
    """Matrix Modell x Tag für Tmax / Niederschlag."""
    blocks = []
    for var, label, fmt in (("temp_max", "Tmax °C", "{:.1f}"), ("temp_min", "Tmin °C", "{:.1f}"),
                            ("precip_sum", "Niederschlag mm", "{:.1f}"), ("sunshine_h", "Sonne h", "{:.1f}")):
        models = sorted({m for d in report.days if var in d.vars for m in d.vars[var].per_model})
        header = [label] + [_day_label(d.date) for d in report.days]
        rows = []
        for m in models:
            row = [MODEL_NAMES.get(m, m)]
            for d in report.days:
                vs = d.vars.get(var)
                val = vs.per_model.get(m) if vs else None
                cell = "–" if val is None else fmt.format(val)
                if vs and m in vs.outliers:
                    cell = _c(cell + "!", "31")
                row.append(cell)
            rows.append(row)
        rows.append([_c("Ensemble P10…P90", "2")] + [
            (f"{fmt.format(d.vars[var].ens_p10)}…{fmt.format(d.vars[var].ens_p90)}"
             if var in d.vars and d.vars[var].ens_p10 is not None else "–") for d in report.days])
        blocks.append(_table(rows, header))
    return "\n\n".join(blocks)


def render_markdown(report: Report) -> str:
    loc = report.location
    lines = [f"## Wetter für {loc.label}", "",
             f"Quellen: {_sources_line(report)}  ", f"Erstellt: {report.generated_at} (UTC)", "",
             "| Tag | Wetter | Tmax °C | Tmin °C | Sonne h | Niederschlag mm | P(≥1mm) | Böen km/h | Konfidenz |",
             "|---|---|---|---|---|---|---|---|---|"]
    for d in report.days:
        v = d.vars
        lines.append("| " + " | ".join([
            _day_label(d.date),
            _weather(d, icon=True),
            _band(v.get("temp_max")), _band(v.get("temp_min")), _sun(d), _band(v.get("precip_sum"), "{:.1f}"),
            "–" if d.rain_probability is None else f"{d.rain_probability:.0%}",
            _band(v.get("gust_max")), d.confidence]) + " |")
    lines += ["", "_Konsens = Median der Modelle; Klammer = Ensemble P10…P90._"]
    return "\n".join(lines)


def render_json(report: Report) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)


def compact_for_llm(report: Report) -> dict:
    """Kompakte Fassung für das LLM (ohne Einzel-Member, mit Modellwerten)."""
    def var(v: VarStats | None, nd: int = 1):
        if v is None or v.consensus is None:
            return None
        r = lambda x: None if x is None else round(x, nd)  # noqa: E731
        return {"konsens": r(v.consensus), "p10": r(v.low), "p90": r(v.high),
                "modell_min": r(v.model_min), "modell_max": r(v.model_max), "n_modelle": v.n_models,
                **({"ausreisser": {MODEL_NAMES.get(k, k): r(x) for k, x in v.outliers.items()}} if v.outliers else {})}
    return {
        "ort": report.location.label,
        "koordinaten": [report.location.latitude, report.location.longitude],
        "zeitzone": report.timezone,
        "quellen": _sources_line(report),
        "tage": [{
            "datum": d.date,
            "wochentag": _day_label(d.date)[:2],
            "wetter": d.weather,
            "modelle_die_das_sehen": None if d.votes is None else f"{d.votes[0]} von {d.votes[1]}",
            "regenwahrscheinlichkeit": None if d.rain_probability is None else round(d.rain_probability, 2),
            "tmax_c": var(d.vars.get("temp_max")),
            "tmin_c": var(d.vars.get("temp_min")),
            "niederschlag_mm": var(d.vars.get("precip_sum")),
            "wind_kmh": var(d.vars.get("wind_max"), 0),
            "boeen_kmh": var(d.vars.get("gust_max"), 0),
            "bewoelkung_pct": var(d.vars.get("cloud_cover"), 0),
            "sonnenschein_h": var(d.vars.get("sunshine_h")),
            "tageslaenge_h": None if d.daylight_h is None else round(d.daylight_h, 1),
            "konfidenz": d.confidence,
            "konfidenz_gruende": d.confidence_reasons,
        } for d in report.days],
    }
