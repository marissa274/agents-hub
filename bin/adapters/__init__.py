"""Adaptateurs d'outils (Codex, Cursor, Gemini, ...). Voir adapters/codex.py pour l'interface."""
from . import codex, cursor, gemini

ADAPTERS = [codex, cursor, gemini]
