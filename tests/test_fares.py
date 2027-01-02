from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
import responses

from tper_cli import fare_page
from tper_cli.errors import SetupError, UpstreamError, ValidationError
from tper_cli.fare_page import FareStore
from tper_cli.fares import FareBook, compare, monthly_rides
from tper_cli.http import Http

from . import fares_page
from .conftest import NOW


def sample_book() -> FareBook:
    return FareBook(fare_page.build(fares_page.lines(), "2026-10-22"))


def test_parser_reads_every_section() -> None:
    prices = {p.id: p.price for p in sample_book().products}
    assert prices["urban-bologna-single-ordinary"] == 2.0
    assert prices["urban-bologna-single_onboard-ordinary"] == 3.0
    assert prices["urban-bologna-carnet10-ordinary"] == 15.0
    assert prices["urban-bologna-annual-over70"] == 150.0
    assert prices["extraurban-ferrara-single-ordinary-4z"] == 4.25
    assert prices["extraurban-bologna-monthly-under27-3z"] == 39.0
    assert prices["ferrobus-bologna-ferrobus_monthly-ordinary-10z"] == 130.0


def test_the_page_is_downloaded_once_and_cached(
    mock_fares: responses.RequestsMock, tmp_path: Path
) -> None:
    store = FareStore(Http(), tmp_path, lambda: NOW)
    assert store.book().retrieved_at == "2026-10-22"
    assert store.book().products == FareStore(Http(), tmp_path, lambda: NOW).book().products
    assert len(mock_fares.calls) == 1
    store.now = lambda: NOW + timedelta(days=8)
    assert store.book().retrieved_at == "2026-10-30"
    assert len(mock_fares.calls) == 2
    assert (store.clear(), store.clear()) == (1, 0)


def test_an_old_price_list_is_used_with_a_warning_when_tper_is_down(
    rsps: responses.RequestsMock, tmp_path: Path
) -> None:
    rsps.add(responses.GET, fare_page.URL, body=fares_page.page())
    FareStore(Http(), tmp_path, lambda: NOW).book()
    rsps.replace(responses.GET, fare_page.URL, status=503)
    warnings: list[str] = []
    later = FareStore(Http(), tmp_path, lambda: NOW + timedelta(days=8), warn=warnings.append)
    assert later.book().retrieved_at == "2026-10-22"
    assert len(warnings) == 1 and "2026-10-22" in warnings[0]


def test_without_cache_or_network_the_error_says_what_to_do(
    rsps: responses.RequestsMock, tmp_path: Path
) -> None:
    rsps.add(responses.GET, fare_page.URL, status=503)
    with pytest.raises(SetupError) as err:
        FareStore(Http(), tmp_path, lambda: NOW).book()
    assert err.value.reason == "faresUnavailable"


@pytest.mark.parametrize("text", ["not json", "[]", "{}", '{"schemaVersion": 0}'])
def test_an_unusable_cache_is_replaced(
    mock_fares: responses.RequestsMock, tmp_path: Path, text: str
) -> None:
    (tmp_path / "fares.json").write_text(text, encoding="utf-8")
    assert FareStore(Http(), tmp_path, lambda: NOW).book().products
    assert len(mock_fares.calls) == 1


def test_parser_refuses_a_page_with_a_different_layout() -> None:
    with pytest.raises(UpstreamError, match="layout changed"):
        fare_page.build(["Area Urbana", "Bologna", "Biglietto ordinario 2,3€"], "x")


def test_clean_nulls_a_reduced_price_above_the_ordinary_one() -> None:
    base = {"area": "extraurban", "network": "bologna", "kind": "annual", "zones": 8, "rides": None,
            "validityMinutes": None}  # fmt: skip
    products = [
        {**base, "profile": "ordinary", "price": 660.0},
        {**base, "profile": "over70", "price": 665.0},
    ]
    cleaned = fare_page.clean(products)
    assert cleaned[1]["price"] is None
    assert "typo" in cleaned[1]["note"]


def test_flatten_extracts_visible_text() -> None:
    lines = fare_page.flatten(
        "<html><main><p>Uno</p><div>Due &amp; tre<br>quattro</div><script>x</script>"
    )
    assert lines == ["Uno", "Due & tre", "quattro"]


def test_every_extraurban_group_is_complete() -> None:
    book = sample_book()
    for network in ("bologna", "ferrara"):
        for zones in range(1, 11):
            kinds = {
                p.kind for p, _ in book.select(area="extraurban", network=network, zones=zones)
            }
            assert {"single", "single_onboard", "carnet10", "monthly", "annual"} <= kinds, (
                network,
                zones,
            )


def test_prices_grow_with_the_number_of_zones() -> None:
    book = sample_book()
    for network in ("bologna", "ferrara"):
        for kind in ("single", "single_onboard", "carnet10", "monthly", "annual"):
            prices = [
                next(
                    p.price
                    for p, _ in book.select(area="extraurban", network=network, zones=z)
                    if p.kind == kind
                )
                for z in range(1, 11)
            ]
            assert prices == sorted(prices), (network, kind)


def test_select_prefers_the_profile_and_falls_back_to_ordinary() -> None:
    book = sample_book()
    chosen = {
        p.kind: (p.price, applied)
        for p, applied in book.select(area="urban", network="bologna", profile="under27")
    }
    assert chosen["annual"] == (210.0, "under27")
    assert chosen["single"] == (2.0, "ordinary")  # no reduced single ticket
    over70 = {
        p.kind: applied
        for p, applied in book.select(area="urban", network="bologna", profile="over70")
    }
    assert over70["annual"] == "over70"


def test_a_distrusted_price_is_never_offered_as_a_reduced_one() -> None:
    book = sample_book()
    picked = {
        p.kind: (p.price, applied)
        for p, applied in book.select(
            area="extraurban", network="bologna", profile="over70", zones=8
        )
    }
    assert picked["annual"] == (600.0, "ordinary")


def test_product_to_dict_shows_price_per_ride() -> None:
    book = sample_book()
    carnet = next(
        p for p, _ in book.select(area="urban", network="bologna") if p.kind == "carnet10"
    )
    data = carnet.to_dict()
    assert data["rides"] == 10 and data["pricePerRide"] == 1.5


def test_monthly_rides() -> None:
    assert monthly_rides(30, 5, 2) == 30
    assert monthly_rides(None, 5, 2) == pytest.approx(43.33, abs=0.01)


def options(
    area: str = "urban",
    network: str = "bologna",
    profile: str = "ordinary",
    zones: int | None = None,
):  # type: ignore[no-untyped-def]
    return sample_book().select(area=area, network=network, profile=profile, zones=zones)


def test_compare_picks_singles_for_rare_trips_and_a_pass_for_commuters() -> None:
    rare = compare(options(), 4, travel_days=4)
    assert rare["cheapest"]["kind"] in {"single", "carnet10"}
    commuter = compare(options(), 44, travel_days=22)
    assert commuter["cheapest"]["kind"] in {"annual", "annual_anonymous", "monthly_anonymous"}
    assert [o["monthlyCost"] for o in commuter["options"]] == sorted(
        o["monthlyCost"] for o in commuter["options"]
    )


def test_compare_break_even() -> None:
    result = compare(options(), 30, travel_days=15)
    assert result["breakEvenRidesPerMonth"] == 15  # 30 EUR monthly / 2 EUR single


def test_compare_needs_positive_rides() -> None:
    with pytest.raises(ValidationError):
        compare(options(), 0)


def test_compare_skips_day_tickets_without_travel_days() -> None:
    kinds = {o["kind"] for o in compare(options(), 10)["options"]}
    assert "day" not in kinds and "ecoticket" not in kinds
