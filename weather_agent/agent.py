"""Claude-Agent: beantwortet Wetterfragen in natürlicher Sprache.

Claude entscheidet selbst, für welche Orte und Zeiträume es das Tool
`wettervorhersage` aufruft (auch mehrere Orte parallel), und formuliert
aus den konsolidierten Daten eine Antwort inkl. Unsicherheit.
"""
from __future__ import annotations

import json
from datetime import date

import anthropic
from anthropic import beta_tool

from . import service
from .render import compact_for_llm

MODEL = "claude-opus-5-5"

SYSTEM = """Du bist ein Wetter-Assistent. Du beantwortest Fragen zu Wettervorhersagen für beliebige Orte weltweit.

Datenquelle ist ausschliesslich das Tool `wettervorhersage`. Es fasst viele Wettermodelle zusammen \
(ECMWF, GFS, ICON, Météo-France, UK Met Office, JMA, GEM u. a., plus MET Norway) und ergänzt Ensemble-Läufe \
mit insgesamt über 100 Membern. Pro Tag bekommst du Konsens (Median), Band P10–P90, Modellspanne, \
Regenwahrscheinlichkeit (Anteil Ensemble-Member mit ≥1 mm) und eine Konfidenz.

So antwortest du:
- Auf Deutsch, knapp und konkret. Beginne mit der direkten Antwort auf die Frage.
- Nenne Werte mit ihrer Bandbreite, z. B. „um 14 °C (12–17 °C)“, und sag, wie einig sich die Modelle sind.
- Wenn die Konfidenz mittel oder niedrig ist, erkläre in einem Satz, worin die Modelle uneinig sind.
- Rechne relative Angaben („morgen“, „am Wochenende“) mit dem heutigen Datum auf konkrete Tage um.
- Für mehrere Orte rufe das Tool für jeden Ort auf; Vergleiche gern als kleine Tabelle.
- Erfinde keine Werte. Liegt ein Tag ausserhalb des Vorhersagezeitraums (max. 16 Tage), sag das.
- Ist ein Ort mehrdeutig, nimm den bekanntesten und nenne, welchen du verwendet hast."""


@beta_tool
def wettervorhersage(ort: str, tage: int = 7) -> str:
    """Konsolidierte Multi-Modell-Wettervorhersage für einen Ort, mit Streuung über die Modelle.

    Args:
        ort: Ortsname, optional mit Land ("Bern", "Paris, FR", "Springfield, Illinois") oder Koordinaten "47.37,8.54".
        tage: Anzahl Vorhersagetage ab heute (1-16). Ab ca. Tag 7 steigt die Unsicherheit deutlich.
    """
    try:
        report = service.forecast(ort, days=max(1, min(int(tage), 16)))
    except LookupError as e:
        return json.dumps({"fehler": str(e)}, ensure_ascii=False)
    return json.dumps(compact_for_llm(report), ensure_ascii=False)


def ask(question: str, client: anthropic.Anthropic | None = None, verbose: bool = False) -> str:
    client = client or anthropic.Anthropic()
    runner = client.beta.messages.tool_runner(
        model=MODEL,
        max_tokens=16000,
        system=SYSTEM + f"\n\nHeute ist {date.today():%A, %d.%m.%Y}.",
        tools=[wettervorhersage],
        thinking={"type": "adaptive"},
        output_config={"effort": "medium"},
        # Falls ein Sicherheitsfilter eine Anfrage ablehnt, beantwortet ein anderes Modell sie.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": question}],
        max_iterations=10,
    )
    final = None
    for message in runner:
        final = message
        if verbose:
            for block in message.content:
                if block.type == "tool_use":
                    print(f"  → {block.name}({json.dumps(block.input, ensure_ascii=False)})")
    if final is None:
        return ""
    if final.stop_reason == "refusal":
        return "Die Anfrage wurde vom Modell abgelehnt."
    return "".join(b.text for b in final.content if b.type == "text").strip()


def chat(verbose: bool = False) -> None:
    """Einfache interaktive Schleife (jede Frage wird unabhängig beantwortet)."""
    client = anthropic.Anthropic()
    print("Wetter-Agent – frag z. B. „Regnet es am Wochenende in Hamburg?“ (leer = Ende)")
    while True:
        try:
            q = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            break
        print("\n" + ask(q, client, verbose=verbose))
