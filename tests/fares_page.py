"""An invented TPER fares page: the structure the parser relies on, with made-up prices."""

from __future__ import annotations


def _euro(value: float) -> str:
    return f"{value:g}".replace(".", ",") + "€"


def _zones(n: int) -> str:
    return "1 zona" if n == 1 else f"{n} zone"


def _reduced(age: str, price: float) -> str:
    return f"Per età {age} anni. Il costo dell'abbonamento ridotto è di {_euro(price)}"


def lines() -> list[str]:
    out = [
        "Area Urbana",
        "Bologna",
        "Biglietto ordinario 2€",
        "Il biglietto acquistato a bordo è di 3€",
        "Carnet da 10 viaggi (CityPass) 1,5€ a viaggio",
        "Giornaliero 7€",
        "Ecoticket 60€",
        "Mensile Impersonale 40€",
        "Mensile Personale 30€",
        _reduced("inferiore ai 27", 20),
        "Annuale Impersonale 330€",
        "Annuale Personale 300€",
        _reduced("inferiore ai 27", 210),
        _reduced("superiore ai 70", 150),
    ]
    for city, price in (("Ferrara", 1.5), ("Imola", 1.0)):
        out += [
            city,
            f"Biglietto ordinario {_euro(price)}",
            f"Carnet da 10 viaggi (CityPass) {_euro(price - 0.2)} a viaggio",
            "Mensile Personale 25€",
            "Annuale Personale 250€",
        ]
    out.append("Area Extraurbana")
    for basin, base in (("Bacino di Bologna", 0.5), ("Bacino di Ferrara", 0.25)):
        out.append(basin)
        for title, extra, factor in (
            ("Acquistati a terra", 0.0, 1),
            ("Acquistati a bordo con monete", 1.0, 1),
            ("Carnet da 10 corse", -0.25, 10),
        ):
            out.append(title)
            for n in range(1, 11):
                out += [
                    f"{_zones(n)} validità {60 + 15 * n} minuti",
                    _euro((n + base + extra) * factor),
                ]
        out += ["Mensile Personale", "numero zone", "Ordinario", "Under 27"]
        for n in range(1, 11):
            out += [_zones(n), _euro(20 + 10 * n), _euro(15 + 8 * n)]
        out += ["Annuale Personale", "numero zone", "Ordinario", "Under 27", "Over 70"]
        for n in range(1, 11):
            ordinary = 200 + 50 * n
            # At 8 zones the reduced price is above the ordinary one, as a typo would be.
            over70 = ordinary + 5 if n == 8 else ordinary - 60
            out += [_zones(n), _euro(ordinary), _euro(ordinary - 40), _euro(over70)]
    out += ["Servizio Ferroviario", "Abbonamenti mensili Ferrobus"]
    for n in range(1, 11):
        out += [_zones(n), _euro(30 + 10 * n)]
    return [*out, "Fine"]


def page() -> str:
    return "<html><main>" + "".join(f"<p>{line}</p>" for line in lines()) + "</main></html>"
