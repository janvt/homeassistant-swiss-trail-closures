"""What the entities say about a closure."""

from __future__ import annotations

from typing import Any

from . import Nearby
from .closures import CLOSED_WITH_DETOUR, LANGUAGES, REROUTED, Closure

# The texts the site has in all four languages.
TEXTS = {
    "title": "title",
    "description": "abstract",
    "reason": "reason",
    "duration": "duration",
}


def describe(nearby: Nearby, language: str) -> dict[str, Any]:
    """A closure's details, in the language given where the site has it, else
    in German; and in every language the site has, under `texts`.

    `reason` and `kind` are keys, for automations; `reason_text` is the site's
    own words. `local_language` is the language it was reported in.
    """
    closure = nearby.closure
    start, end = closure.dates
    details = {
        "title": closure.text("title", language),
        "description": closure.text("abstract", language),
        "kind": closure.kind,
        "reason": closure.reason,
        "reason_text": closure.text("reason", language),
        "networks": sorted(closure.networks),
        "distance_km": nearby.distance_km,
        "started": nearby.started,
        "starts": start.isoformat() if start else None,
        "ends": end.isoformat() if end else None,
        "duration": closure.text("duration", language),
        "detour": closure.kind in (CLOSED_WITH_DETOUR, REROUTED),
        "validated": closure.validated,
        "reported_by": closure.text("content_provider", language),
        "link": closure.text("url1_link", language),
        "document": closure.text("file", language),
        "local_language": nearby.local_language,
        "texts": texts(closure),
    }
    return {name: value for name, value in details.items() if value is not None}


def texts(closure: Closure) -> dict[str, dict[str, str]]:
    """Every language's texts, as the site has them: no German stood in for a
    missing one."""
    every = {}
    for language in LANGUAGES:
        these = {
            name: text
            for name, field in TEXTS.items()
            if (text := closure.text(field, language, fallback=False))
        }
        if these:
            every[language] = these
    return every
