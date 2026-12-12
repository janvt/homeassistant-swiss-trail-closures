"""Which language a closure was written in: the one spoken where it is.

The closures are published in German, French, Italian and English, and none
says which of them is the original: the reporters write in their region's
language and the rest are translations.  A closure in Valais has "Entlang der
Rhône" for its German title.  So the original is taken to be the language
spoken where the closure is, from the language areas in language_areas.json
(scripts/make_language_areas.py).

They are read here, not asked of an API by the closure's location: that would
tell it where the closures that matter are, and so roughly where you are.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from .closures import Point

AREAS = Path(__file__).parent / "language_areas.json"
GERMAN = "de"
# The closures have no Romansh: in Romansh-speaking areas they are reported in
# German.
WRITTEN_AS = {"rm": GERMAN}

type Ring = list[tuple[float, float]]


@dataclass(frozen=True)
class Polygon:
    """An outer ring and its holes (lakes, enclaves), in (longitude, latitude)."""

    outer: Ring
    holes: list[Ring]
    bbox: tuple[float, float, float, float]

    def contains(self, x: float, y: float) -> bool:
        west, south, east, north = self.bbox
        if not (west <= x <= east and south <= y <= north):
            return False
        return _inside(self.outer, x, y) and not any(
            _inside(hole, x, y) for hole in self.holes
        )


def _inside(ring: Ring, x: float, y: float) -> bool:
    inside = False
    for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1], strict=False):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


def _polygons(geometry: dict) -> list[Polygon]:
    parts = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        parts = [parts]
    polygons = []
    for outer, *holes in parts:
        ring = [(float(x), float(y)) for x, y in outer]
        xs, ys = [x for x, _ in ring], [y for _, y in ring]
        polygons.append(
            Polygon(
                outer=ring,
                holes=[[(float(x), float(y)) for x, y in h] for h in holes],
                bbox=(min(xs), min(ys), max(xs), max(ys)),
            )
        )
    return polygons


class LanguageAreas:
    """Switzerland's language areas, and which one a point is in."""

    def __init__(self, areas: dict[str, dict]) -> None:
        self._areas = {
            language: _polygons(geometry) for language, geometry in areas.items()
        }

    @classmethod
    def load(cls) -> LanguageAreas:
        """From the file: blocking, so in an executor."""
        return cls(json.loads(AREAS.read_text())["areas"])

    def language(self, point: Point) -> str:
        """The language a closure at this point is written in: that of the
        area it is in, or, on a lake or just across the border, the nearest."""
        x, y = point.longitude, point.latitude
        for language, polygons in self._areas.items():
            if any(polygon.contains(x, y) for polygon in polygons):
                return WRITTEN_AS.get(language, language)
        nearest = self._nearest(x, y)
        return WRITTEN_AS.get(nearest, nearest)

    def _nearest(self, x: float, y: float) -> str:
        scale = math.cos(math.radians(y))
        best, nearest = math.inf, GERMAN
        for language, polygons in self._areas.items():
            for polygon in polygons:
                for px, py in polygon.outer:
                    distance = ((px - x) * scale) ** 2 + (py - y) ** 2
                    if distance < best:
                        best, nearest = distance, language
        return nearest
