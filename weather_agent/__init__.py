"""Wetter-Agent: konsolidierte Multi-Modell-Wettervorhersagen mit Streuung."""
from .service import forecast, Report

__all__ = ["forecast", "Report"]
__version__ = "0.1.0"
