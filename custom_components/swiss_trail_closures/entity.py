"""What the entities say about a closure."""

from __future__ import annotations

from typing import Any

from . import Nearby
from .closures import CLOSED_WITH_DETOUR, REROUTED


def describe(nearby: Nearby, language: str) -> dict[str, Any]:
    """A closure's details, in Home Assistant's language where the site has it.

    `reason` and `kind` are keys, for automations; `reason_text` is the site's
    own words.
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
    }
    return {name: value for name, value in details.items() if value is not None}
