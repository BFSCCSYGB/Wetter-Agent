"""Kommandozeile.

  wetter Zürich                       # Tabelle, 7 Tage
  wetter "Paris, FR" -d 10 --detail   # + Matrix pro Modell
  wetter Tokio --format json          # maschinenlesbar
  wetter ask "Wird es am Wochenende in Wien wärmer als in Berlin?"
  wetter chat                         # interaktiv mit Claude
"""
from __future__ import annotations

import argparse
import sys

from . import render, service


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("ask", "chat"):
        from . import agent  # anthropic-SDK nur hier nötig
        verbose = "-v" in argv
        argv = [a for a in argv if a != "-v"]
        if argv[0] == "chat":
            agent.chat(verbose=verbose)
        else:
            print(agent.ask(" ".join(argv[1:]), verbose=verbose))
        return 0

    p = argparse.ArgumentParser(prog="wetter", description="Konsolidierte Multi-Modell-Wettervorhersage")
    p.add_argument("ort", nargs="+", help="Ort(e), z. B. 'Zürich' 'Paris, FR' '47.37,8.54'")
    p.add_argument("-d", "--days", type=int, default=7, help="Vorhersagetage (1-16, Standard 7)")
    p.add_argument("--format", choices=["table", "markdown", "json"], default="table")
    p.add_argument("--detail", action="store_true", help="Werte jedes einzelnen Modells zeigen")
    p.add_argument("--sources", default=",".join(service.ALL_SOURCES),
                   help="Kommagetrennt aus: models, ensemble, metno")
    args = p.parse_args(argv)

    sources = tuple(s.strip() for s in args.sources.split(",") if s.strip())
    rc = 0
    for i, ort in enumerate(args.ort):
        try:
            report = service.forecast(ort, days=args.days, sources=sources)
        except Exception as e:  # noqa: BLE001
            print(f"Fehler für {ort!r}: {e}", file=sys.stderr)
            rc = 1
            continue
        if i:
            print()
        if args.format == "json":
            print(render.render_json(report))
        elif args.format == "markdown":
            print(render.render_markdown(report))
        else:
            print(render.render_table(report, detail=args.detail))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
