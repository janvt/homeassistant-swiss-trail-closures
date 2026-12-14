"""Closures and detours of Switzerland's hiking trails, bike and skating routes.

They are the Federal Roads Office's (FEDRO / ASTRA) open data: reported by the
cantons' trail organisations, checked by the Swiss Hiking Federation and
SwitzerlandMobility, and shown on SchweizMobil's map and map.geo.admin.ch.
There is one layer per network on geo.admin.ch's API, each a set of lines:
the closed stretches (``closed_way``) and the detours around them
(``detour``).

The whole of Switzerland is read, 200 lines a page, and only then sorted by
distance here: where you are never goes to the API.

What is read, and why:

- One closure is several lines sharing one text: its closed stretches and its
  detours, and the same in more than one layer when it closes more than one
  network.  They are put back together by their text.  The lines' ids cannot
  be used: they are new every day.
- A closure is then known by its title and where its closed stretches start
  and end, not by its text: a closure extended ("bis 17.12." becoming "bis
  31.12.") or reworded is the same closure, which keeps its entity and its
  mute, and is told as changed rather than as one ending and another
  starting.
- The duration is free text ("01.10.2026 – 11.12.2026", "bis auf Weiteres",
  "bis Ende 2027").  Only dates written out are read: a vague one is not
  guessed at, as an end guessed too early ("bis Frühjahr 2026") would hide a
  closure still in force.  A closure whose end has passed is left out, as the
  site keeps some for weeks after.
- The text is in German, French, Italian and English; the German is what the
  reporters write, the others are translations of the set phrases.
- A layer that cannot be read is taken from the last read that worked, if
  there was one since Home Assistant started: one request that timed out does
  not make every closure unavailable.
"""

from __future__ import annotations

import datetime
import hashlib
import logging
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

import aiohttp

from .const import CYCLING, HIKING, MOUNTAIN_BIKING, SKATING, USER_AGENT

_LOGGER = logging.getLogger(__name__)

URL = "https://api3.geo.admin.ch/rest/services/api/MapServer/identify"
LAYERS = {
    HIKING: "ch.astra.wanderland-sperrungen_umleitungen",
    CYCLING: "ch.astra.veloland-sperrungen_umleitungen",
    MOUNTAIN_BIKING: "ch.astra.mountainbikeland-sperrungen_umleitungen",
    SKATING: "ch.astra.skatingland-sperrungen_umleitungen",
}
# The networks as a line's "land" names them: a closure of a route used by
# bikes and skaters is "veloland,skatingland".
LANDS = {
    "wanderland": HIKING,
    "veloland": CYCLING,
    "mtbland": MOUNTAIN_BIKING,
    "skatingland": SKATING,
}
# The API's most per request.
PAGE = 200
# Switzerland, and a little more, in WGS84.
SWITZERLAND = "5.9,45.8,10.5,47.9"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=60)

LANGUAGES = ("de", "fr", "it", "en")
CLOSED_WAY = "closed_way"
DETOUR = "detour"

# What is closed, from which lines a closure has.
CLOSED = "closed"
CLOSED_WITH_DETOUR = "closed_with_detour"
REROUTED = "rerouted"

# The reasons are a fixed list on the site; keys for automations, from the
# German.  Anything new is "other".
REASONS = {
    "Bau- & Unterhaltsarbeiten": "construction",
    "Forstarbeiten": "forestry",
    "Geänderte Streckenführung": "rerouted",
    "Steinschlag": "falling_rocks",
    "Felssturz / Steinschlag": "rockfall",
    "Weg unpassierbar": "impassable",
    "Baute demontiert oder gesperrt": "structure_closed",
    "Hangrutsch / Murgang": "landslide",
    "Sturmschäden": "storm_damage",
    "Wintersperre Passtrasse": "winter_pass_closure",
    "Veranstaltung": "event",
    "Andere": "other",
}
# The site's English for "Steinschlag" is "Stone chipping", which is damage to
# a car's paint.
ENGLISH = {"Stone chipping": "Falling rocks"}

DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")
# A single date is when it ends if it follows one of these, otherwise when it
# starts ("ab 01.12.2026", "30.11.2026 - bis auf Weiteres").
UNTIL = re.compile(r"\b(bis|until|jusqu|fino)\b", re.IGNORECASE)

EARTH_RADIUS = 6_371_000


class ClosuresError(Exception):
    """The closures could not be read."""


@dataclass(frozen=True)
class Point:
    latitude: float
    longitude: float


type Line = tuple[Point, ...]


@dataclass
class Closure:
    """One closure: its closed stretches, its detours, and its text."""

    key: str
    networks: set[str] = field(default_factory=set)
    closed_ways: list[Line] = field(default_factory=list)
    detours: list[Line] = field(default_factory=list)
    properties: dict = field(default_factory=dict)

    @property
    def kind(self) -> str:
        if self.closed_ways and self.detours:
            return CLOSED_WITH_DETOUR
        return CLOSED if self.closed_ways else REROUTED

    @property
    def reason(self) -> str:
        return REASONS.get(self.properties.get("reason_de") or "", "other")

    @property
    def validated(self) -> bool | None:
        """Hiking's are published at once and checked within a few working
        days; the others' have no such state (None)."""
        state = self.properties.get("state_validate_en")
        return None if state is None else state == "validated"

    @property
    def dates(self) -> tuple[datetime.date | None, datetime.date | None]:
        """When it starts and ends, where its duration says."""
        for language in LANGUAGES:
            if dates := parse_duration(self.properties.get(f"duration_{language}")):
                return dates
        return None, None

    def text(self, name: str, language: str, fallback: bool = True) -> str | None:
        """A text in the language, or else (with fallback) in German."""
        language = language[:2].lower()
        if language not in LANGUAGES:
            language = "en"
        value = self.properties.get(f"{name}_{language}")
        if not value and fallback:
            value = self.properties.get(f"{name}_de")
        if isinstance(value, str):
            value = value.strip()
            if language == "en":
                value = ENGLISH.get(value, value)
        return value or None

    def ended(self, today: datetime.date) -> bool:
        _, end = self.dates
        return end is not None and end < today

    def started(self, today: datetime.date) -> bool:
        start, _ = self.dates
        return start is None or start <= today

    @property
    def location(self) -> Point:
        """A point on it, for which language it is in: the middle of its first
        closed stretch, or of its detour when only the route changed."""
        line = (self.closed_ways or self.detours)[0]
        return line[len(line) // 2]

    def nearest(self, centre: Point) -> tuple[float, Point]:
        """The closed stretches' point nearest the centre, and how far it is in
        metres; the detour's when only the route changed."""
        best = (math.inf, centre)
        for line in self.closed_ways or self.detours:
            best = min(best, nearest_on_line(centre, line), key=lambda b: b[0])
        return best


def parse_duration(
    text: str | None,
) -> tuple[datetime.date | None, datetime.date | None] | None:
    """When a duration starts and ends, from the dates written out in it; None
    when it has none ("bis auf Weiteres", "bis Ende 2027")."""
    if not text:
        return None
    dates = []
    for day, month, year in DATE.findall(text):
        try:
            dates.append(datetime.date(int(year), int(month), int(day)))
        except ValueError:
            continue
    if len(dates) >= 2:
        return dates[0], dates[-1]
    if len(dates) == 1:
        before = text[: DATE.search(text).start()]
        return (None, dates[0]) if UNTIL.search(before) else (dates[0], None)
    return None


def nearest_on_line(centre: Point, line: Line) -> tuple[float, Point]:
    """The point of a line nearest the centre, and its distance in metres.

    Flat around the centre (equirectangular): the closures that matter are
    within tens of kilometres.
    """
    scale = math.cos(math.radians(centre.latitude))

    def xy(point: Point) -> tuple[float, float]:
        return (
            math.radians(point.longitude - centre.longitude) * scale * EARTH_RADIUS,
            math.radians(point.latitude - centre.latitude) * EARTH_RADIUS,
        )

    def point(x: float, y: float) -> Point:
        return Point(
            centre.latitude + math.degrees(y / EARTH_RADIUS),
            centre.longitude + math.degrees(x / (EARTH_RADIUS * scale)),
        )

    best = (math.inf, centre)
    xys = [xy(p) for p in line]
    for (ax, ay), (bx, by) in zip(xys, xys[1:] or xys, strict=False):
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        t = 0.0 if length == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length))
        x, y = ax + t * dx, ay + t * dy
        distance = math.hypot(x, y)
        if distance < best[0]:
            best = (distance, point(x, y))
    return best


def text_key(properties: dict) -> str:
    """What the lines of one closure share: its German text."""
    text = "\x1f".join(
        str(properties.get(name) or "").strip()
        for name in ("title_de", "abstract_de", "reason_de", "duration_de")
    )
    return hashlib.sha1(text.encode()).hexdigest()[:12]


def closure_key(closure: Closure) -> str:
    """Who a closure is, through edits to its text and dates: its title and
    the ends of its closed stretches (of its detours, when only the route
    changed), to about 10 m."""
    ends = sorted(
        (round(p.latitude, 4), round(p.longitude, 4))
        for line in closure.closed_ways or closure.detours
        for p in (line[0], line[-1])
    )
    title = str(closure.properties.get("title_de") or "").strip()
    return hashlib.sha1(f"{title}\x1f{ends}".encode()).hexdigest()[:12]


def group(features: Iterable[dict]) -> list[Closure]:
    """Lines into closures, each known by its closure_key."""
    closures: dict[str, Closure] = {}
    seen: set[tuple[str, str, tuple]] = set()
    for feature in features:
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        line = _line(geometry)
        if not line:
            continue
        key = text_key(properties)
        closure = closures.setdefault(key, Closure(key=key, properties=properties))
        closure.networks.update(
            LANDS[land]
            for land in str(properties.get("land") or "").split(",")
            if land.strip() in LANDS
        )
        label = properties.get("label")
        # The same line in two layers, with the same text.  With another (one
        # layer edited before the other), merging by closure_key below drops it.
        if (key, label, line) in seen:
            continue
        seen.add((key, label, line))
        if label == DETOUR:
            closure.detours.append(line)
        else:
            closure.closed_ways.append(line)
    # The same closure twice, under two texts: one, with the lines of both.
    by_key: dict[str, Closure] = {}
    for closure in closures.values():
        closure.key = closure_key(closure)
        if (first := by_key.get(closure.key)) is None:
            by_key[closure.key] = closure
            continue
        first.networks |= closure.networks
        first.closed_ways += [
            w for w in closure.closed_ways if w not in first.closed_ways
        ]
        first.detours += [d for d in closure.detours if d not in first.detours]
    return list(by_key.values())


def _line(geometry: dict) -> Line | None:
    coordinates = geometry.get("coordinates") or []
    if geometry.get("type") == "MultiLineString":
        coordinates = [c for part in coordinates for c in part]
    elif geometry.get("type") == "Point":
        coordinates = [coordinates]
    try:
        return tuple(Point(float(c[1]), float(c[0])) for c in coordinates) or None
    except (TypeError, ValueError, IndexError):
        return None


class TrailClosures:
    """Reads the closures of the networks asked for."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session
        # Each layer's lines, as last read.
        self._last: dict[str, list[dict]] = {}
        # Why each layer taken from the last read could not be read now.
        self.kept: list[ClosuresError] = []

    async def async_get(self, networks: Iterable[str]) -> list[Closure]:
        """The closures; ClosuresError if a layer cannot be read and was
        never read before.  Those read before are in kept."""
        features: list[dict] = []
        kept: list[ClosuresError] = []
        for network in networks:
            layer = LAYERS[network]
            try:
                self._last[layer] = await self._async_layer(layer)
            except ClosuresError as err:
                if layer not in self._last:
                    raise
                _LOGGER.debug("%s; keeping the last lines read", err)
                kept.append(err)
            features += self._last[layer]
        self.kept = kept
        closures = group(features)
        _LOGGER.debug("%d lines, %d closures", len(features), len(closures))
        return closures

    async def _async_layer(self, layer: str) -> list[dict]:
        features: list[dict] = []
        offset = 0
        while True:
            page = await self._async_page(layer, offset)
            features += page
            if len(page) < PAGE:
                return features
            offset += PAGE

    async def _async_page(self, layer: str, offset: int) -> list[dict]:
        params = {
            "layers": f"all:{layer}",
            "geometryType": "esriGeometryEnvelope",
            "geometry": SWITZERLAND,
            "mapExtent": SWITZERLAND,
            "imageDisplay": "1000,1000,96",
            "tolerance": "0",
            "sr": "4326",
            "returnGeometry": "true",
            "geometryFormat": "geojson",
            "limit": str(PAGE),
            "offset": str(offset),
        }
        try:
            async with self._session.get(
                URL,
                params=params,
                headers={"User-Agent": USER_AGENT},
                timeout=REQUEST_TIMEOUT,
            ) as response:
                if response.status != 200:
                    raise ClosuresError(f"{layer}: HTTP {response.status}")
                data = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise ClosuresError(f"{layer}: {err!r}") from err
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list):
            raise ClosuresError(f"{layer}: no results in the answer")
        return results
