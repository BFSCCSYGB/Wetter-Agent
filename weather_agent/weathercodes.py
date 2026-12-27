"""WMO-Wettercodes -> deutscher Text, Symbol und Grobkategorie."""

_CODES = {
    0: ("Klar", "☀️"), 1: ("Überwiegend klar", "🌤"), 2: ("Teilweise bewölkt", "⛅"), 3: ("Bedeckt", "☁️"),
    45: ("Nebel", "🌫"), 48: ("Raureifnebel", "🌫"),
    51: ("Leichter Niesel", "🌦"), 53: ("Niesel", "🌦"), 55: ("Starker Niesel", "🌧"),
    56: ("Gefrierender Niesel", "🌧"), 57: ("Gefrierender Niesel", "🌧"),
    61: ("Leichter Regen", "🌦"), 63: ("Regen", "🌧"), 65: ("Starker Regen", "🌧"),
    66: ("Gefrierender Regen", "🌧"), 67: ("Gefrierender Regen", "🌧"),
    71: ("Leichter Schneefall", "🌨"), 73: ("Schneefall", "🌨"), 75: ("Starker Schneefall", "❄️"),
    77: ("Schneegriesel", "🌨"),
    80: ("Leichte Schauer", "🌦"), 81: ("Schauer", "🌧"), 82: ("Heftige Schauer", "⛈"),
    85: ("Schneeschauer", "🌨"), 86: ("Starke Schneeschauer", "❄️"),
    95: ("Gewitter", "⛈"), 96: ("Gewitter mit Hagel", "⛈"), 99: ("Schweres Gewitter mit Hagel", "⛈"),
}


def describe(code: int, with_icon: bool = True) -> str:
    text, icon = _CODES.get(code, (f"Code {code}", "?"))
    return f"{icon} {text}" if with_icon else text


def category(code: int) -> str:
    if code <= 1:
        return "sonnig"
    if code == 2:
        return "wechselhaft"
    if code == 3:
        return "bedeckt"
    if code in (45, 48):
        return "nebel"
    if code in (71, 73, 75, 77, 85, 86):
        return "schnee"
    if code >= 95:
        return "gewitter"
    return "regen"


# ---- Wetterlage aus konsolidierten Zahlen ableiten --------------------------

WET_PROB = 0.5        # ab dieser Regenwahrscheinlichkeit gilt der Tag als nass
WET_MM = 0.5          # oder ab diesem Konsens-Niederschlag
MAYBE_PROB = 0.3      # darunter: trocken; dazwischen: "... möglich"


def _phase(tmax: float | None, tmin: float | None) -> str:
    """Schnee / Regen / Schneeregen aus Tagestemperaturen (grobe Faustregel)."""
    if tmax is None:
        return "regen"
    if tmax <= 1.5:
        return "schnee"
    if tmax >= 5 and (tmin is None or tmin >= 1):
        return "regen"
    return "mix"


_WET = {
    ("schnee", 0): ("Leichter Schneefall", "🌨"), ("schnee", 1): ("Schneefall", "🌨"), ("schnee", 2): ("Starker Schneefall", "❄️"),
    ("regen", 0): ("Leichter Regen", "🌦"), ("regen", 1): ("Regen", "🌧"), ("regen", 2): ("Starker Regen", "🌧"),
    ("mix", 0): ("Leichter Schneeregen", "🌨"), ("mix", 1): ("Schneeregen", "🌨"), ("mix", 2): ("Starker Schneeregen", "🌨"),
}
_MAYBE = {"schnee": "Schnee möglich", "regen": "Regen möglich", "mix": "Schneeregen möglich"}


def _sky(cloud: float | None, codes: list[int]) -> tuple[str, str]:
    if codes and sum(c in (45, 48) for c in codes) / len(codes) >= 0.4:
        return "Nebel", "🌫"
    if cloud is None:   # ohne Bewölkung: häufigste trockene Wetterlage der Modelle
        dry = [c for c in codes if c <= 3] or [3]
        c = max(set(dry), key=dry.count)
        return _CODES[c][0], _CODES[c][1]
    if cloud < 20:
        return "Klar", "☀️"
    if cloud < 45:
        return "Überwiegend klar", "🌤"
    if cloud < 75:
        return "Teilweise bewölkt", "⛅"
    return "Bedeckt", "☁️"


def derive_weather(precip: float | None, rain_prob: float | None, tmax: float | None, tmin: float | None,
                   cloud: float | None, codes: list[int]) -> tuple[str, str]:
    """Liefert (Text, Symbol), konsistent mit Niederschlagsmenge und -wahrscheinlichkeit."""
    p = precip or 0.0
    prob = rain_prob if rain_prob is not None else (1.0 if p >= 1 else 0.0)
    phase = _phase(tmax, tmin)
    thunder = bool(codes) and sum(c >= 95 for c in codes) / len(codes) >= 0.3
    if prob >= WET_PROB or p >= WET_MM:
        level = 0 if p < 5 else 1 if p <= 15 else 2
        if thunder and phase != "schnee":
            return ("Gewitter", "⛈")
        return _WET[(phase, level)]
    text, icon = _sky(cloud, codes)
    if prob >= MAYBE_PROB:
        return f"{text}, {_MAYBE[phase]}", icon
    return text, icon
