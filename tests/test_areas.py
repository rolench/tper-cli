from __future__ import annotations

import pytest

from tper_cli.areas import urban_area, zone_kind
from tper_cli.data.catalog import Stop, split_by_city

BOLOGNA = (44.49, 11.34)
FERRARA = (44.83, 11.62)


def stop(code: str, zone: str, at: tuple[float, float] | None, town: str = "") -> Stop:
    lat, lon = at or (None, None)
    return Stop(code, code, "", town, lat, lon, zone)


@pytest.mark.parametrize(
    ("zone", "kind", "area"),
    [
        ("500", "capital", "bologna"),
        ("507", "neutral", "bologna"),
        ("640", "neutral", "ferrara"),
        ("514", "neutral", "imola"),
        ("513", "ordinary", None),  # the open data ties it to Imola, TPER's page does not
        ("0", None, None),
        ("", None, None),
    ],
)
def test_zone_kind_and_area(zone: str, kind: str | None, area: str | None) -> None:
    assert (zone_kind(zone), urban_area(zone)) == (kind, area)


def codes(split: dict[str, list[Stop]]) -> dict[str, list[str]]:
    return {city: sorted(s.code for s in stops) for city, stops in split.items()}


def test_lines_sharing_a_number_are_separated_with_their_suburbs() -> None:
    stops = [
        stop("b1", "500", BOLOGNA, "BOLOGNA"),
        stop("f1", "600", FERRARA, "FERRARA"),
        stop("b2", "591", (44.43, 11.34), "PIANORO"),
        stop("far", "594", (44.30, 11.33), "LOIANO"),
        stop("nowhere", "600", None, "FERRARA"),
    ]
    assert codes(split_by_city(stops)) == {
        "bologna": ["b1", "b2", "far"],
        "ferrara": ["f1", "nowhere"],
    }


def test_a_line_that_links_two_cities_is_one_line() -> None:
    path = [stop(str(i), "531", (44.49 + 0.034 * i, 11.34 + 0.028 * i)) for i in range(1, 10)]
    ends = [stop("b", "500", BOLOGNA), stop("f", "600", FERRARA)]
    assert split_by_city([*ends, *path]) == {}


def test_a_gap_alone_does_not_make_two_lines() -> None:
    assert split_by_city([stop("b", "500", BOLOGNA), stop("x", "597", (44.2, 11.2))]) == {}
