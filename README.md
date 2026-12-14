# Swiss Trail Closures

A Home Assistant integration for the closures and detours of Swiss hiking
trails, bike, mountain bike and skating routes near you: which are closed, how
far away, why, until when, and whether there is a detour. They are the same
closures as on [SchweizMobil's map](https://schweizmobil.ch/en/closures-detours)
and [map.geo.admin.ch](https://map.geo.admin.ch).

Not affiliated with SwitzerlandMobility, the Swiss Hiking Federation or FEDRO.
The data is the Federal Roads Office's (FEDRO / ASTRA) open data, on
[opendata.swiss](https://opendata.swiss/en/dataset/sperrungen-umleitungen-wanderwege-und-wanderland):
reported by the cantons' trail organisations, checked by the Swiss Hiking
Federation and SwitzerlandMobility.

## Installation

With [HACS](https://hacs.xyz): add this repository as a custom repository of
type *Integration*, install *Swiss Trail Closures*, and restart Home Assistant.

Or copy `custom_components/swiss_trail_closures` into your configuration's
`custom_components` folder and restart.

## Configuration

*Settings → Devices & services → Add integration → Swiss Trail Closures*:

| | |
|---|---|
| Around | A zone: Home by default. Its centre is read at every update, so moving the zone moves the search |
| Radius | Closures whose closed stretch comes this close, 1–100 km (10 by default) |
| Networks | Hiking (the hiking trails and the Hiking in Switzerland routes), Cycling, Mountain biking, Skating |
| Language | Home Assistant's (the default); the region's own, in which each closure was reported (German, French or Italian, by where it is); or German, French, Italian or English |

One entry per zone: add another for a holiday flat, or for the trailhead you
drive to. The radius, networks and language can be changed later under **Configure**.
The integration's own screens are in English, German, French and Italian.

## Entities

Each entry has a device, *Trail closures near Home* (or the zone's name), with
a sensor, and one `geo_location` entity per closure within the radius.

| Entity | |
|---|---|
| `sensor.trail_closures_near_home` | How many closures are in force within the radius, the muted ones left out. `closures` lists them, nearest first; `upcoming` those announced but not started yet (the site announces up to a week ahead); `muted` the muted ones |
| `geo_location.trail_closure_<title>` | One per closure, at the closed stretch's point nearest the zone. Its state is the distance in km |

A closure's attributes:

| Attribute | |
|---|---|
| `kind` | `closed`; `closed_with_detour`; or `rerouted`, when the route only changed |
| `reason` | `construction`, `forestry`, `falling_rocks`, `rockfall`, `landslide`, `storm_damage`, `impassable`, `structure_closed` (a bridge removed, say), `winter_pass_closure`, `event`, `rerouted` or `other` |
| `reason_text`, `description`, `duration` | The site's own words, in the language chosen where the site has it, else German |
| `starts`, `ends` | The dates, where the duration gives them (`02.11.2026 – 14.05.2027`) |
| `started` | Whether it is in force yet |
| `detour` | Whether there is a detour |
| `networks` | `hiking`, `cycling`, `mountain_biking`, `skating` |
| `validated` | Hiking only: new closures are published at once and checked within a few working days |
| `reported_by`, `link`, `document` | Where given |
| `local_language` | The language it was reported in: `de`, `fr` or `it` |
| `texts` | The title, description, reason and duration in every language the site has: `texts.fr.description` |
| `muted` | Whether it is muted |

Closures come and go: one that ends, or is no longer reported, is removed, from
the entity registry too.

When a network's closures cannot be fetched from geo.admin.ch, those fetched
last are kept (the entities are unavailable only if none were fetched since
Home Assistant started), and a notice in Settings → Repairs says which entries
failed and why. The next try comes after 15 minutes, then 30, 60 and
120, then every 4 hours again; the notice goes away by itself once one works.

### On a map

```yaml
type: map
geo_location_sources:
  - swiss_trail_closures
entities:
  - zone.home
```

## Muting a closure

Some closures last months on a trail you never take. Mute one and it stays on
the map, marked `muted`, but leaves the sensor's count and its events say it is
muted, so notifications can skip it:

```yaml
action: swiss_trail_closures.mute          # or unmute, or toggle_mute
target:
  entity_id: geo_location.trail_closure_andermatt_goschenen
```

A mute holds through the closure being extended or reworded, and through
restarts. It is forgotten two weeks after the closure was last seen.

## Notifications

The integration sends no notifications itself: it fires events (below), and
the **Trail closure notifications** blueprint turns them into notifications
on your phones.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjanvt%2Fhomeassistant-swiss-trail-closures%2Fblob%2Fmain%2Fblueprints%2Ftrail_closure_notifications.yaml)

Then Settings → Automations → Create automation → Trail closure notifications.
It asks for:

| | |
|---|---|
| Phones | The Home Assistant apps to notify, one or more |
| When | A closure is announced, a trail is closed, a closure moves its dates, a trail is open again (all by default) |
| Networks | Only closures of these (all by default) |
| Within | Only closures this near, tighter than the integration's radius (0: all) |
| Zone | Only one entry's closures, when you have several |
| Language | Of the notification's own words: English, German, French or Italian. The reason and description come in the integration's language |
| With the description | The canton's own words too |
| Mute button | Mutes the closure from the notification (on by default) |
| Opens | A dashboard path the notification opens when tapped |

> **Trail closed: Andermatt-Göschenen** <br> Felssturz / Steinschlag · until 14 May · 1.2 km away · detour signposted

Muted closures are never notified. Make several automations from it for
different phones or rules.

## Events

`swiss_trail_closures_closure` is fired when a closure within the radius:

| `type` | |
|---|---|
| `reported` | is new, announced but not in force yet |
| `started` | is in force: new, or announced before and now started |
| `changed` | starts or ends on another day: extended, mostly. `previous_starts` and `previous_ends` say what they were |
| `ended` | is gone: it ended, or is no longer reported |

Its data has the closure's `entity_id` (none once it ended), `title`,
`description`, `reason`, `reason_text`, `kind`, `detour`, `networks`,
`distance_km`, `started`, `starts`, `ends`, `duration`, whether it is `muted`,
and the entry's `zone` and `entry_id`. Nothing is fired for what was already
there when the integration was set up, after a restart, or when the zone,
radius or networks change. For anything the blueprint doesn't do, trigger
your own automation on it:

```yaml
triggers:
  - trigger: event
    event_type: swiss_trail_closures_closure
    event_data:
      muted: false
      type: started
```

## What it does not know

- Short closures: the reports are above all of closures of a week or more.
- Paths that are not official hiking trails, and winter and snowshoe trails.
- Anything not reported: the data is only as complete as the cantons' reports.

## Development

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements_test.txt
.venv/bin/pytest                                              # against the fixtures
.venv/bin/pytest -p no:homeassistant -p no:socket tests_live  # against the real API
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

The fixtures are the API's own answers, around Andermatt:
`scripts/make_fixtures.py` writes them again. The language areas are the
Federal Statistical Office's, on swisstopo's municipal boundaries:
`uv run --with shapely python scripts/make_language_areas.py` writes them
again.

## Licence

MIT. The data: FEDRO (ASTRA), open use, with the source named. The language
areas: Federal Statistical Office (BFS) and swisstopo.
