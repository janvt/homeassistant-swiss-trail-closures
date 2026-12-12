"""Writes custom_components/swiss_trail_closures/language_areas.json: where in
Switzerland German, French, Italian and Romansh are spoken, as simplified
polygons, so a closure's own language is found without asking anyone where it
is.

Each municipality's language area is the Federal Statistical Office's (BFS,
"SPRGEB2020", from the 2020 census, updated irregularly); its boundary is
swisstopo's (swissBOUNDARIES3D, this year's).  They are merged per language
and simplified to about 100 m.

    uv run --with shapely python scripts/make_language_areas.py

Shapely is needed here only, not by the integration.
"""

import csv
import datetime
import io
import json
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

ROOT = Path(__file__).parent.parent
OUT = ROOT / "custom_components" / "swiss_trail_closures" / "language_areas.json"

LEVELS = "https://www.agvchapp.bfs.admin.ch/api/communes/levels?date={date}"
IDENTIFY = "https://api3.geo.admin.ch/rest/services/api/MapServer/identify"
MUNICIPALITIES = "ch.swisstopo.swissboundaries3d-gemeinde-flaeche.fill"
SWITZERLAND = "5.9,45.8,10.5,47.9"
PAGE = 200
LANGUAGES = {"1": "de", "2": "fr", "3": "it", "4": "rm"}
# About 100 m: the language border runs along municipal borders, and a
# closure on the wrong side of it by less is told in the neighbour's language.
TOLERANCE = 0.001
DIGITS = 4


def language_by_municipality(today: datetime.date) -> dict[int, str]:
    url = LEVELS.format(date=today.strftime("%d-%m-%Y"))
    text = urllib.request.urlopen(url).read().decode("utf-8-sig")
    return {
        int(row["BfsCode"]): LANGUAGES[row["SPRGEB2020"]]
        for row in csv.DictReader(io.StringIO(text))
        if row["SPRGEB2020"] in LANGUAGES
    }


def municipalities(year: int) -> list[dict]:
    """Every municipality, once.  Not page by page: this layer's pages overlap
    and miss some (Poschiavo, once).  Tile by tile instead, each tile small
    enough for one page, split in four when it is not."""
    found: dict[int, dict] = {}

    def tile(west: float, south: float, east: float, north: float) -> None:
        box = f"{west},{south},{east},{north}"
        query = urllib.parse.urlencode(
            {
                "layers": f"all:{MUNICIPALITIES}",
                "timeInstant": str(year),
                "geometryType": "esriGeometryEnvelope",
                "geometry": box,
                "mapExtent": box,
                "imageDisplay": "1000,1000,96",
                "tolerance": "0",
                "sr": "4326",
                "returnGeometry": "true",
                "geometryFormat": "geojson",
                "limit": str(PAGE),
            }
        )
        page = json.load(urllib.request.urlopen(f"{IDENTIFY}?{query}"))["results"]
        if len(page) >= PAGE:
            x, y = (west + east) / 2, (south + north) / 2
            for quarter in (
                (west, south, x, y),
                (x, south, east, y),
                (west, y, x, north),
                (x, y, east, north),
            ):
                tile(*quarter)
            return
        for feature in page:
            found[feature["properties"]["gde_nr"]] = feature

    west, south, east, north = (float(v) for v in SWITZERLAND.split(","))
    tile(west, south, east, north)
    return list(found.values())


def rounded(geometry: dict) -> dict:
    def walk(value):
        if isinstance(value, (list, tuple)):
            if value and isinstance(value[0], float):
                return [round(c, DIGITS) for c in value]
            return [walk(v) for v in value]
        return value

    return {"type": geometry["type"], "coordinates": walk(geometry["coordinates"])}


def main() -> None:
    today = datetime.date.today()
    languages = language_by_municipality(today)
    shapes = defaultdict(list)
    unknown = []
    for feature in municipalities(today.year):
        number = feature["properties"]["gde_nr"]
        if number not in languages:
            unknown.append(feature["properties"]["gemname"])
            continue
        shapes[languages[number]].append(shape(feature["geometry"]))
    if unknown:
        print("No language area for:", ", ".join(sorted(unknown)))
    areas = {
        language: rounded(
            mapping(unary_union(parts).simplify(TOLERANCE, preserve_topology=True))
        )
        for language, parts in sorted(shapes.items())
    }
    OUT.write_text(
        json.dumps(
            {
                "source": "BFS SPRGEB2020, swisstopo swissBOUNDARIES3D "
                f"{today.year}; made by scripts/make_language_areas.py",
                "areas": areas,
            },
            separators=(",", ":"),
        )
        + "\n"
    )
    print(OUT.relative_to(ROOT), f"{OUT.stat().st_size // 1024} KB")
    for language, parts in sorted(shapes.items()):
        print(language, len(parts), "municipalities")


if __name__ == "__main__":
    main()
