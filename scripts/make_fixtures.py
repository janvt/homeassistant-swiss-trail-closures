"""Writes tests/fixtures from the live API: the closures named below, as the
API answers them, in pages of tests' PAGE lines.

    python scripts/make_fixtures.py

The tests freeze the date to fit these closures' dates: after a new run,
check them.
"""

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from custom_components.swiss_trail_closures.closures import (  # noqa: E402
    LAYERS,
    PAGE,
    SWITZERLAND,
    URL,
)

# Around Andermatt, and one far one in two layers.
TITLES = {
    "hiking": [
        "Andermatt-Göschenen",
        "Göschenen-Wassen",
        "Oberalppass - Tomasee (Lai da Tuma)",
        "Meien Dörfli-Wassen",
        "Reussberücke Wassen-Pfaffensprung-Wiler b. Gurtnellen",
        "Airolo - Stalvedro",
    ],
    "cycling": ["Oberalppass", "Gotthardpass", "Furkapass", "Sierre"],
    "mountain_biking": ["Wassen-Gurtnellen", "Meiental"],
    "skating": ["Sierre"],
}
# The tests' page: small, so that hiking's take more than one.
TEST_PAGE = 5


def layer(name: str) -> list[dict]:
    features, offset = [], 0
    while True:
        query = urllib.parse.urlencode(
            {
                "layers": f"all:{name}",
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
        )
        page = json.load(urllib.request.urlopen(f"{URL}?{query}"))["results"]
        features += page
        if len(page) < PAGE:
            return features
        offset += PAGE


def main() -> None:
    out = ROOT / "tests" / "fixtures"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.json"):
        old.unlink()
    for network, titles in TITLES.items():
        features = [
            f for f in layer(LAYERS[network]) if f["properties"]["title_de"] in titles
        ]
        missing = set(titles) - {f["properties"]["title_de"] for f in features}
        if missing:
            sys.exit(f"{network}: not on the site any more: {sorted(missing)}")
        for number, start in enumerate(range(0, len(features), TEST_PAGE)):
            page = {"results": features[start : start + TEST_PAGE]}
            path = out / f"{network}-{number}.json"
            path.write_text(json.dumps(page, ensure_ascii=False) + "\n")
            print(path.relative_to(ROOT), len(page["results"]))
        if len(features) % TEST_PAGE == 0:
            # The last page is short, so the reading stops.
            path = out / f"{network}-{len(features) // TEST_PAGE}.json"
            path.write_text('{"results": []}\n')
            print(path.relative_to(ROOT), 0)


if __name__ == "__main__":
    main()
