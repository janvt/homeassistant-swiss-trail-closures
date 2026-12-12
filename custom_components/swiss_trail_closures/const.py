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
DEFAULT_ZONE = "zone.home"
DEFAULT_RADIUS = 10

HIKING = "hiking"
CYCLING = "cycling"
MOUNTAIN_BIKING = "mountain_biking"
SKATING = "skating"
DEFAULT_NETWORKS = [HIKING]

# The closures are checked and published once a day, usually the day after
# they are reported.  The whole of Switzerland is downloaded each time (about
# 9 MB for all four networks, 7 MB of it hiking), so that where you are never
# goes to the API: not every hour.
UPDATE_INTERVAL = datetime.timedelta(hours=4)
