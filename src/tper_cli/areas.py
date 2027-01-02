"""Kinds of fare zone and the three urban areas.

TPER's zones are of three kinds (https://www.tper.it/mi-muovo/zone): *capital* zones have an
urban network of their own, *neutral* zones do not count when a trip crosses them, and every
*ordinary* zone crossed adds a step to the fare. A capital zone and the neutral zones around
it form an urban area, where the urban ticket is valid.

The codes are the ones listed on that page: the open data only has a partial reference, which
disagrees with the page around Imola.
"""

from __future__ import annotations

CITIES = ("bologna", "ferrara", "imola")
CAPITAL_ZONES = {"500": "bologna", "600": "ferrara", "510": "imola"}
NEUTRAL_ZONES = {
    **dict.fromkeys(("501", "502", "503", "504", "505", "506", "507", "509"), "bologna"),
    **dict.fromkeys(("640", "699"), "ferrara"),
    **dict.fromkeys(("514", "797"), "imola"),
}


def zone_kind(code: str | None) -> str | None:
    """``capital``, ``neutral`` or ``ordinary``; None when the zone is unknown."""
    if not code or code == "0":  # the open data uses 0 for "no zone"
        return None
    if code in CAPITAL_ZONES:
        return "capital"
    return "neutral" if code in NEUTRAL_ZONES else "ordinary"


def urban_area(code: str | None) -> str | None:
    """The city whose urban area includes the zone, if any."""
    return CAPITAL_ZONES.get(code or "") or NEUTRAL_ZONES.get(code or "")
