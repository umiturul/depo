"""Fiyat motoru (saf fonksiyonlar, kolay test edilir).

Satış fiyatı P olsun. Kanal P'nin c%'sini komisyon, t%'sini vergi/stopaj payı olarak keser,
ayrıca sabit ücret (f) alınır. Maliyetler: alış (C), kargo (S), paketleme (K), ek (E).

    Net kâr      = P·(1 − c − t) − f − C − S − K − E
    Başabaş      = (C + f + S + K + E) / (1 − c − t)
    Hedef fiyat  = (C + max(C·m, min_kâr) + f + S + K + E) / (1 − c − t)

Sonra yuvarlama (yalnızca yukarı) ve taban fiyat uygulanır. Nihai fiyat başabaşın
altındaysa (ör. kullanıcı elle düşük fiyat girdiyse) ilan ENGELLENİR: zararına satış yapılmaz.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal

D0 = Decimal("0")
CENT = Decimal("0.01")


@dataclass
class PriceInputs:
    margin_percent: Decimal = Decimal("30")
    min_profit_amount: Decimal = D0
    commission_percent: Decimal = D0
    tax_percent: Decimal = D0
    fixed_fee: Decimal = D0
    shipping_cost: Decimal = D0
    packaging_cost: Decimal = D0
    extra_cost: Decimal = D0
    min_price: Decimal | None = None
    rounding: str = "x9.90"

    @classmethod
    def from_rule(cls, rule) -> PriceInputs:
        if rule is None:
            return cls()
        return cls(
            margin_percent=Decimal(rule.margin_percent),
            min_profit_amount=Decimal(rule.min_profit_amount or 0),
            commission_percent=Decimal(rule.commission_percent or 0),
            tax_percent=Decimal(rule.tax_percent or 0),
            fixed_fee=Decimal(rule.fixed_fee or 0),
            shipping_cost=Decimal(rule.shipping_cost or 0),
            packaging_cost=Decimal(rule.packaging_cost or 0),
            extra_cost=Decimal(rule.extra_cost or 0),
            min_price=Decimal(rule.min_price) if rule.min_price is not None else None,
            rounding=rule.rounding or "none",
        )


@dataclass
class PriceResult:
    price: Decimal | None
    breakeven: Decimal | None
    net_profit: Decimal | None
    margin_on_cost_percent: Decimal | None
    commission_amount: Decimal | None
    blocked: bool
    reason: str = ""
    source: str = "rule"  # rule | manual | floor


def round_price(p: Decimal, mode: str) -> Decimal:
    p = p.quantize(CENT, rounding=ROUND_CEILING)
    if mode == "integer":
        return p.to_integral_value(rounding=ROUND_CEILING).quantize(CENT)
    if mode in ("x9.90", "x9.99"):
        tail = Decimal("9.90") if mode == "x9.90" else Decimal("9.99")
        steps = ((p - tail) / 10).to_integral_value(rounding=ROUND_CEILING)
        return (steps * 10 + tail).quantize(CENT)
    return p


def net_profit_at(price: Decimal, cost: Decimal, pi: PriceInputs) -> Decimal:
    rate = (pi.commission_percent + pi.tax_percent) / 100
    return (
        price * (1 - rate) - pi.fixed_fee - cost - pi.shipping_cost - pi.packaging_cost - pi.extra_cost
    ).quantize(CENT)


def compute_price(
    cost: Decimal | None,
    pi: PriceInputs,
    manual_price: Decimal | None = None,
    variant_min_price: Decimal | None = None,
) -> PriceResult:
    if cost is None or cost <= 0:
        return PriceResult(None, None, None, None, None, True, "Alış fiyatı bilinmiyor; fiyat hesaplanamaz")
    rate = (pi.commission_percent + pi.tax_percent) / 100
    if rate >= 1:
        return PriceResult(None, None, None, None, None, True, "Komisyon + vergi oranı %100'ü aşıyor")
    other = pi.fixed_fee + pi.shipping_cost + pi.packaging_cost + pi.extra_cost
    breakeven = ((cost + other) / (1 - rate)).quantize(CENT, rounding=ROUND_CEILING)
    target_profit = max(cost * pi.margin_percent / 100, pi.min_profit_amount)

    source = "rule"
    if manual_price is not None:
        price = Decimal(manual_price).quantize(CENT)
        source = "manual"
    else:
        price = round_price((cost + target_profit + other) / (1 - rate), pi.rounding)

    floors = [x for x in (pi.min_price, variant_min_price) if x is not None]
    if floors and price < max(floors):
        price = Decimal(max(floors)).quantize(CENT)
        source = "floor"

    profit = net_profit_at(price, cost, pi)
    commission = (price * pi.commission_percent / 100).quantize(CENT)
    margin = (profit / cost * 100).quantize(CENT)
    if price < breakeven:
        return PriceResult(
            price, breakeven, profit, margin, commission, True,
            f"Zararına satış engellendi: {price} < başabaş {breakeven}", source,
        )
    if manual_price is None and pi.min_profit_amount and profit < pi.min_profit_amount:
        return PriceResult(price, breakeven, profit, margin, commission, True, "Minimum kâr sağlanamıyor", source)
    return PriceResult(price, breakeven, profit, margin, commission, False, "", source)
