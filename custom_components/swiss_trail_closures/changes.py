"""What changed among the closures near a zone since the last read, for the
`swiss_trail_closures_closure` event.

Each closure seen is remembered (in the entry's store, across restarts) as a
snapshot: whether it had started, its dates, and enough text to tell of it
once it is gone.  Comparing the closures read with the snapshots gives:

- `reported`: a new closure, announced but not in force yet;
- `started`: a closure in force, new or one announced that now started;
- `changed`: its start or end moved (extended, mostly);
- `ended`: it is gone: it ended, or the site no longer has it.

Nothing is told the first time, or when the zone, radius or networks changed:
then everything would be new, or gone.
"""

from __future__ import annotations

from typing import Any

REPORTED = "reported"
STARTED = "started"
CHANGED = "changed"
ENDED = "ended"

type Snapshot = dict[str, Any]


def snapshot(details: dict[str, Any]) -> Snapshot:
    """What is remembered of a closure: from the entities' details."""
    return {
        name: details.get(name)
        for name in (
            "title",
            "description",
            "reason",
            "reason_text",
            "kind",
            "detour",
            "networks",
            "distance_km",
            "started",
            "starts",
            "ends",
            "duration",
        )
    }


def changes(
    known: dict[str, Snapshot], current: dict[str, Snapshot]
) -> list[tuple[str, str, Snapshot, Snapshot | None]]:
    """(type, key, the closure now or as last seen, as before) for each change,
    nearest first, the gone ones last."""
    told = []
    for key, now in current.items():
        before = known.get(key)
        if before is None:
            told.append((STARTED if now["started"] else REPORTED, key, now, None))
        elif now["started"] and not before.get("started"):
            told.append((STARTED, key, now, before))
        elif (now["starts"], now["ends"]) != (before.get("starts"), before.get("ends")):
            told.append((CHANGED, key, now, before))
    for key, before in known.items():
        if key not in current:
            told.append((ENDED, key, before, None))
    return told
