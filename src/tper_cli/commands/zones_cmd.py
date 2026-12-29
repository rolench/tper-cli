"""``tper zones``: the fare zones of a city, and what each zone contains."""

from __future__ import annotations

from collections import Counter
from typing import Any

import click

from tper_cli import search
from tper_cli.areas import CITIES, urban_area, zone_kind
from tper_cli.commands._common import pass_app
from tper_cli.context import AppContext
from tper_cli.data.catalog import Catalog, Zone
from tper_cli.data.opendata import ATTRIBUTION
from tper_cli.errors import AmbiguousError, NotFoundError
from tper_cli.output import info
from tper_cli.views import ZONES
from tper_cli.zones import match_key


@click.group("zones")
def group() -> None:
    """Fare zones: which ones a city has, and what is in each (TPER open data)."""


def line_key(line: str) -> tuple[int, str]:
    return (len(line), line)


def find_zone(catalog: Catalog, ref: str) -> Zone:
    """A zone by code (501), by name (San Lazzaro) or by a locality in it (Ponticella)."""
    ref = ref.strip()
    zones = catalog.zones
    if ref.isdigit():
        if ref in zones:
            return zones[ref]
        raise NotFoundError(
            f"No fare zone {ref}", hint="List them with `tper zones list`.", reason="zoneNotFound"
        )
    key = match_key(ref)
    for zone in zones.values():  # a zone's own name wins over a hamlet with the same name
        if match_key(zone.name) == key:
            return zone
    places = [loc for loc in catalog.localities if loc.zone in zones]
    ranked = search.rank(key, places, lambda loc: (match_key(loc.name),))
    if not ranked:
        raise NotFoundError(
            f"No fare zone or locality matches {ref!r}",
            hint="List the zones with `tper zones list`.",
            reason="zoneNotFound",
        )
    top = ranked[0][0]
    # Several localities of one zone are the same answer; an exact name beats partial ones.
    close = [loc for score, loc in ranked if (score == top if top >= 100 else top - score < 10)]
    if len({loc.zone for loc in close}) == 1:
        return zones[close[0].zone]
    raise AmbiguousError(
        f"{ref!r} matches places in several fare zones",
        hint="Re-run with the zone code, e.g. `tper zones get 501`.",
        details={
            "candidates": [
                {"name": loc.name, "zone": loc.zone, "zoneName": zones[loc.zone].name}
                for loc in close[:8]
            ]
        },
    )


@group.command("list")
@click.option(
    "--city",
    type=click.Choice(CITIES, case_sensitive=False),
    default=None,
    help="Only the urban area of this city, where its urban ticket is valid.",
)
@click.option(
    "--all", "show_all", is_flag=True, help="Also zones without bus stops (mostly rail stations)."
)
@pass_app
def list_zones(app: AppContext, city: str | None, show_all: bool) -> None:
    """The fare zones, with their kind and how many stops and lines they have.

    Kinds: capital (a city with its urban network), neutral (its suburbs, not counted when
    crossed), ordinary (extra-urban, each one crossed adds to the fare).
    """
    catalog = app.catalog
    stops = Counter(s.zone for s in catalog.stops)
    lines = catalog.lines_by_zone
    items: list[dict[str, Any]] = [
        {
            "zone": z.code,
            "name": z.name,
            "kind": zone_kind(z.code),
            "urbanArea": urban_area(z.code),
            "stops": stops[z.code],
            "lines": len(lines.get(z.code, ())),
        }
        for z in sorted(catalog.zones.values(), key=lambda z: line_key(z.code))
        if (urban_area(z.code) == city if city else show_all or stops[z.code] or urban_area(z.code))
    ]
    if city and app.printer.fmt == "table":
        info(f"{city} urban area: the urban ticket is valid in all these zones")
    app.printer.items(
        items,
        ZONES,
        kind="zones",
        extra={"city": city, "count": len(items), "source": ATTRIBUTION},
    )


@group.command("get")
@click.argument("zone")
@pass_app
def get_zone(app: AppContext, zone: str) -> None:
    """What is in ZONE: a code (501), a zone name or a locality (Ponticella)."""
    catalog = app.catalog
    found = find_zone(catalog, zone)
    app.printer.item(
        {
            "zone": found.code,
            "name": found.name,
            "kind": zone_kind(found.code),
            "urbanArea": urban_area(found.code),
            "localities": sorted(
                loc.name
                for loc in catalog.localities
                if loc.zone == found.code and loc.name != found.name
            ),
            "stops": sum(s.zone == found.code for s in catalog.stops),
            "lines": sorted(catalog.lines_by_zone.get(found.code, ()), key=line_key),
            "source": ATTRIBUTION,
        }
    )
