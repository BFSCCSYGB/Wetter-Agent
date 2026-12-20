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
