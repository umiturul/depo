from decimal import Decimal as D

from app.services.pricing import PriceInputs, compute_price, net_profit_at, round_price


def test_rounding_only_goes_up():
    assert round_price(D("437.20"), "x9.90") == D("439.90")
    assert round_price(D("439.90"), "x9.90") == D("439.90")
    assert round_price(D("440.00"), "x9.90") == D("449.90")
    assert round_price(D("100.01"), "integer") == D("101.00")
    assert round_price(D("100.013"), "none") == D("100.02")


def test_price_covers_commission_and_costs():
    pi = PriceInputs(margin_percent=D("30"), commission_percent=D("20"), shipping_cost=D("40"),
                     packaging_cost=D("5"), rounding="none")
    r = compute_price(D("250"), pi)
    assert not r.blocked
    # (250 + 75 + 45) / 0.8 = 462.50
    assert r.price == D("462.50")
    assert net_profit_at(r.price, D("250"), pi) == D("75.00")
    assert r.breakeven == D("368.75")


def test_min_price_floor_applies():
    pi = PriceInputs(margin_percent=D("10"), min_price=D("500"), rounding="none")
    r = compute_price(D("100"), pi)
    assert r.price == D("500.00") and r.source == "floor" and not r.blocked


def test_manual_price_below_breakeven_is_blocked():
    pi = PriceInputs(commission_percent=D("20"), shipping_cost=D("40"))
    r = compute_price(D("250"), pi, manual_price=D("300"))
    assert r.blocked and "Zararına" in r.reason


def test_missing_cost_blocks():
    assert compute_price(None, PriceInputs()).blocked
    assert compute_price(D("0"), PriceInputs()).blocked


def test_min_profit_amount():
    pi = PriceInputs(margin_percent=D("5"), min_profit_amount=D("50"), rounding="none")
    r = compute_price(D("100"), pi)
    assert r.net_profit >= D("50")
