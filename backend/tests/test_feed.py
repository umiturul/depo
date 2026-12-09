import os
from decimal import Decimal as D

import pytest

from app.connectors.base import ConnectorError
from app.connectors.feed_source import PRESETS, parse_decimal, parse_feed
from tests.conftest import SAMPLES


def test_parse_decimal_formats():
    assert parse_decimal("1.180,50") == D("1180.50")
    assert parse_decimal("1,180.50") == D("1180.50")
    assert parse_decimal("250,00 TL") == D("250.00")
    assert parse_decimal("") is None


def test_nested_xml():
    data = open(os.path.join(SAMPLES, "ornek_feed_nested.xml"), "rb").read()
    ps = parse_feed(data, PRESETS["nested_tr"])
    assert [p.ref for p in ps] == ["TEST-1001", "TEST-1002"]
    p = ps[0]
    assert len(p.images) == 2 and len(p.variants) == 3
    v = p.variants[1]
    assert (v.sku, v.size, v.color, v.stock, v.cost_price) == ("TEST-1001-SYH-M", "M", "Siyah", 2, D("250.00"))
    assert ps[1].variants[0].cost_price == D("1180.50")


def test_flat_csv():
    data = open(os.path.join(SAMPLES, "ornek_feed_flat.csv"), "rb").read()
    ps = parse_feed(data, PRESETS["flat_csv"])
    assert len(ps) == 1 and len(ps[0].variants) == 2 and len(ps[0].images) == 2


def test_xxe_is_not_resolved():
    evil = b"""<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>
    <Urunler><Urun><UrunKartiID>A</UrunKartiID><UrunAdi>&x;</UrunAdi></Urun></Urunler>"""
    ps = parse_feed(evil, PRESETS["nested_tr"])
    assert "root:" not in ps[0].name


def test_broken_xml_raises():
    with pytest.raises(ConnectorError):
        parse_feed(b"<Urunler><Urun>", PRESETS["nested_tr"])
