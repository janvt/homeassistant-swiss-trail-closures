"""Constants of the Swiss Trail Closures integration."""

import datetime

DOMAIN = "swiss_trail_closures"
TITLE = "Swiss Trail Closures"
USER_AGENT = (
    "homeassistant-swiss-trail-closures "
    "(github.com/janvt/homeassistant-swiss-trail-closures)"
)
ATTRIBUTION = "Data: FEDRO (ASTRA), Swiss Hiking Federation, SwitzerlandMobility"
# The source of the geo_location entities, which geo_location triggers name.
SOURCE = DOMAIN

CONF_ZONE = "zone"
CONF_RADIUS = "radius_km"
CONF_NETWORKS = "networks"
CONF_LANGUAGE = "language"
DEFAULT_ZONE = "zone.home"
DEFAULT_RADIUS = 10

HIKING = "hiking"
CYCLING = "cycling"
MOUNTAIN_BIKING = "mountain_biking"
SKATING = "skating"
DEFAULT_NETWORKS = [HIKING]

# Which language the closures are told in: Home Assistant's; the one spoken
# where each closure is, which is the one it was reported in (the others are
# translations); or one of the four.
HOME_ASSISTANT = "home_assistant"
LOCAL = "local"
LANGUAGE_CHOICES = [HOME_ASSISTANT, LOCAL, "de", "fr", "it", "en"]
DEFAULT_LANGUAGE = HOME_ASSISTANT

# Fired for a closure reported, started, changed or ended near the zone:
# changes.py.
EVENT_CLOSURE = "swiss_trail_closures_closure"
# How many days a mute is kept for a closure no longer seen, before it is
# forgotten: it outlives a read or two that miss it.
MUTE_KEPT = 14

# The closures are checked and published once a day, usually the day after
# they are reported.  The whole of Switzerland is downloaded each time (about
# 9 MB for all four networks, 7 MB of it hiking), so that where you are never
# goes to the API: not every hour.
UPDATE_INTERVAL = datetime.timedelta(hours=4)
# After a read that failed, the next comes sooner: 15 minutes, then twice as
# long after each further failure, up to UPDATE_INTERVAL.  A request that timed
# out once (geo.admin.ch on 14 December 2026) does not leave the closures
# unavailable for hours, and an outage that lasts is not downloaded from
# every 15 minutes.
RETRY_INTERVAL = datetime.timedelta(minutes=15)
