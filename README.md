# Wetter-Agent

Konsolidierte Wettervorhersage für beliebige Orte weltweit: viele Wettermodelle und
Ensembles werden abgefragt und zu **einer** Sicht zusammengeführt, mit **Streuung
über die Modelle**. Optional beantwortet ein Claude-Agent Fragen in natürlicher Sprache.

```
Wetter für Zürich, Zürich, Schweiz  (47.37, 8.54, Europe/Zurich)
Quellen: 14 Modelle, 4 Ensembles (143 Member)

Tag        Wetter             Tmax °C   Tmin °C  Niederschlag mm P(≥1mm)  Böen km/h   Konfidenz
Mo 21.12.  Überwiegend klar   7 (6…8)   0 (-1…1) 0.0 (0.0…0.4)  4%       31 (25…36)  hoch
Di 22.12.  Regen              8 (6…10)  2 (0…3)  7.5 (2.0…14)   92%      48 (35…62)  mittel
...
Unsicherheiten:
  Di 22.12.: Tmax-Streuung mittel (4.0 °C); Niederschlagsmenge stark streuend (2–14 mm)
```
*(Beispiel zur Darstellung, keine echten Werte)*

## Webseite

Im Ordner `docs/` liegt eine Webseite, die ohne Installation im Browser läuft: Ort eingeben,
Tage wählen, fertig. Sie zeigt die Tabelle mit Bandbreiten, ein Temperaturdiagramm
(Konsens, P10–P90-Band, Punkte für jedes Modell), ein Niederschlagsdiagramm und auf Wunsch
die Werte jedes Modells. Links lassen sich teilen, z. B. `…/?ort=Wien&tage=10`. Mit „☆ Als Favorit speichern“ merkt sich die Seite Orte im Browser (pro Gerät, lokal, ohne Konto); sie erscheinen als Schaltflächen unter dem Suchfeld.

**Veröffentlichen mit GitHub Pages:** im Repository unter *Settings → Pages* bei *Source*
„Deploy from a branch“ wählen, Branch `main`, Ordner `/docs`, speichern. Nach etwa einer Minute
ist die Seite unter `https://<benutzername>.github.io/<repository>/` erreichbar.

Nach Änderungen an `app.js` oder `style.css` die Versionsnummer `?v=` in `docs/index.html` erhöhen, sonst laden Browser bis zu 10 Minuten lang die alte Datei aus dem Zwischenspeicher.

Lokal testen: `cd docs && python3 -m http.server` und http://localhost:8000 öffnen.

## Datenquellen

| Quelle | Was | Typ |
|---|---|---|
| Open-Meteo Forecast API | ECMWF IFS & AIFS, NOAA GFS, DWD ICON, MeteoSchweiz ICON-CH, Météo-France, UK Met Office, JMA, GEM, CMA, BOM, KNMI, DMI, MET Nordic | deterministisch, ~14 Modelle |
| Open-Meteo Ensemble API | ECMWF ENS (51), NOAA GEFS (31), ICON-EPS (40), GEM GEPS (21) | Ensemble, ~140 Member |
| MET Norway (api.met.no) | Locationforecast 2.0 | deterministisch, unabhängiger Anbieter |
| Open-Meteo Geocoding | Ortsname → Koordinaten + Zeitzone | |

Alle Quellen sind ohne API-Key nutzbar (Open-Meteo: kostenlos für nicht-kommerzielle Nutzung).
Regionale Modelle (KNMI, DMI, MET Nordic, ICON-CH, AROME) liefern nur in ihrem Gebiet Daten;
ausserhalb werden sie automatisch als „ohne Daten“ übersprungen.

Neue Quellen: ein Modul in `weather_agent/sources/` anlegen, das `SourceResult`-Objekte
liefert (Tageswerte pro Variable), und in `service.py` einhängen.

## So wird konsolidiert

Pro Tag und Variable (Tmax, Tmin, Niederschlag, Wind, Böen, Bewölkung):

- **Konsens** = Median der deterministischen Modelle (robust gegen einzelne Ausreisser)
- **Band** = Ensemble-P10…P90 über alle Member (ohne Ensembles: Modell-Min…Max)
- **Modellspanne** = Min, Max, Standardabweichung über die Modelle
- **Regenwahrscheinlichkeit** = Anteil der Ensemble-Member mit ≥ 1 mm
- **Ausreisser** = Modelle, die deutlich vom Konsens abweichen (z. B. > 3 °C bzw. > 2,5 σ)
- **Wetterlage** = häufigste Wetterkategorie über alle Modelle, mit Übereinstimmungsgrad
- **Konfidenz** hoch / mittel / niedrig aus Tmax-Band, Modell-σ, Regenrisiko nahe 50 % und Niederschlagsstreuung

## Installation

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e .            # nur Standardbibliothek
pip install -e ".[agent]"   # zusätzlich für den Claude-Agenten
```

## Nutzung

```bash
wetter Zürich                         # 7 Tage, Tabelle
wetter "Paris, FR" Tokio -d 10        # mehrere Orte, 10 Tage
wetter Bern --detail                  # zusätzlich jedes Modell einzeln (Ausreisser rot mit !)
wetter "47.37,8.54" --format json     # vollständige Statistik als JSON
wetter Wien --format markdown         # Markdown-Tabelle
wetter Oslo --sources models,metno    # ohne Ensembles (schneller)
```

### Claude-Agent

```bash
ant auth login        # oder: export ANTHROPIC_API_KEY=...
wetter ask "Brauche ich am Samstag in Hamburg einen Schirm?"
wetter ask "Wo ist es nächste Woche wärmer, Lissabon oder Malaga?" -v
wetter chat
```

Der Agent (`weather_agent/agent.py`) nutzt die Claude API mit dem Tool Runner des
Anthropic-SDK: Claude entscheidet selbst, für welche Orte und wie viele Tage es das Tool
`wettervorhersage` aufruft (bei Vergleichen parallel), und antwortet mit Werten samt Bandbreite
und einer Einordnung, wie einig sich die Modelle sind. Die Agentenschleife läuft lokal bei dir.

### Als Bibliothek

```python
from weather_agent import forecast
rep = forecast("Kapstadt", days=5)
for d in rep.days:
    t = d.vars["temp_max"]
    print(d.date, t.consensus, t.low, t.high, d.rain_probability, d.confidence)
```

## Tests

```bash
pip install -e ".[test]" && pytest
```

Die Tests laufen offline mit synthetischen API-Antworten.
