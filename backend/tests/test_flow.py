"""Uçtan uca akış testleri (gerçek PostgreSQL üzerinde, sentetik veriyle)."""
import threading
from decimal import Decimal as D

from app import db as dbmod
from app.connectors.base import ExternalOrder, ExternalOrderItem, SourceProduct, SourceVariant
from app.connectors.sandbox import enqueue_sandbox_order
from app.models import (
    Alert, Listing, ListingStatus, ManualTask, Order, OrderStatus, Product, ReservationStatus,
    StockReservation, TaskStatus, Variant,
)
from app.services.catalog_sync import run_catalog_sync
from app.services.listing_sync import complete_manual_task, run_listing_sync
from app.services.orders import change_status, ingest_order, poll_orders
from app.services.settings_store import set_setting


def _listing(db, ch, sku):
    return db.query(Listing).join(Variant).filter(Listing.channel_id == ch.id, Variant.sku == sku).one_or_none()


def test_catalog_sync_is_idempotent(db, source):
    r1 = run_catalog_sync(db, source)
    assert r1.status == "success" and r1.stats["created"] == 2 and r1.stats["variants_created"] == 4
    r2 = run_catalog_sync(db, source)
    assert r2.stats["created"] == 0 and r2.stats["variants_created"] == 0 and r2.stats["updated"] == 0
    assert db.query(Product).count() == 2 and db.query(Variant).count() == 4


def test_sandbox_auto_publish_respects_stock_and_buffer(db, source, sandbox):
    run_catalog_sync(db, source)
    run = run_listing_sync(db, sandbox)
    # safety_buffer=1: S(5)->4, M(2)->1, L(0)->ilan yok, kazak(10)->9
    assert run.stats["published"] == 3
    s = _listing(db, sandbox, "TEST-1001-SYH-S")
    assert s.status == ListingStatus.active and s.published_stock == 4 and s.external_id.startswith("SBX-")
    assert _listing(db, sandbox, "TEST-1001-SYH-L") is None
    # Tekrar çalıştırınca hiçbir şey değişmez, aynı ilan iki kez yayınlanmaz
    run2 = run_listing_sync(db, sandbox)
    assert run2.stats["published"] == 0 and run2.stats["created"] == 0
    assert db.query(Listing).filter_by(channel_id=sandbox.id).count() == 3


def test_title_and_description_sanitized(db, source, sandbox):
    run_catalog_sync(db, source)
    run_listing_sync(db, sandbox)
    s = _listing(db, sandbox, "TEST-1001-SYH-S")
    assert s.title.startswith("Test Marka Kruvaze Yaka Midi Elbise Siyah S")
    assert "www." not in s.description and "0532" not in s.description
    assert "Beden: S" in s.description


def test_dolap_manual_tasks_and_completion(db, source, dolap):
    run_catalog_sync(db, source)
    run_listing_sync(db, dolap)  # auto_publish kapalı: taslak oluşur, görev yok
    s = _listing(db, dolap, "TEST-1001-SYH-S")
    assert s.status == ListingStatus.draft
    assert db.query(ManualTask).filter_by(status=TaskStatus.open).count() == 0
    # kullanıcı yayın onayı verir
    s.status = ListingStatus.pending_publish
    db.commit()
    run_listing_sync(db, dolap)
    t = db.query(ManualTask).filter_by(listing_id=s.id, status=TaskStatus.open).one()
    assert t.action == "publish" and t.payload["stock"] == 4 and t.payload["images"]
    # Dolap'ta yayınlanmadan durum değişmez (dürüst durum)
    assert s.status == ListingStatus.pending_publish
    # İlan numarası olmadan onay reddedilir
    try:
        complete_manual_task(db, t, None)
        raise AssertionError("ilan no olmadan onaylanmamalı")
    except ValueError:
        pass
    complete_manual_task(db, t, None, external_id="DOLAP-123")
    db.commit()
    assert s.status == ListingStatus.active and s.published_stock == 4
    # tekrar sync: fark yok -> yeni görev yok
    run_listing_sync(db, dolap)
    assert db.query(ManualTask).filter_by(status=TaskStatus.open, listing_id=s.id).count() == 0


def test_stock_zero_creates_urgent_pause_and_single_task(db, source, dolap):
    run_catalog_sync(db, source)
    s = _listing(db, dolap, "TEST-1001-SYH-M") or None
    run_listing_sync(db, dolap)
    s = _listing(db, dolap, "TEST-1001-SYH-M")
    s.status = ListingStatus.pending_publish
    db.commit()
    run_listing_sync(db, dolap)
    t = db.query(ManualTask).filter_by(listing_id=s.id, status=TaskStatus.open).one()
    complete_manual_task(db, t, None, external_id="D-1")
    db.commit()
    # Kaynak stok 2 -> 1: satılabilir 0 (güvenlik payı) -> acil kapatma görevi
    v = s.variant
    v.source_stock = 1
    db.commit()
    run_listing_sync(db, dolap)
    run_listing_sync(db, dolap)  # ikinci tur aynı görevi günceller, yenisini açmaz
    tasks = db.query(ManualTask).filter_by(listing_id=s.id, status=TaskStatus.open).all()
    assert len(tasks) == 1 and tasks[0].action == "pause" and tasks[0].priority == 1
    # Stok geri gelirse kapatma görevi gereksizleşir ve otomatik kapanır
    v.source_stock = 2
    db.commit()
    run_listing_sync(db, dolap)
    assert db.query(ManualTask).filter_by(listing_id=s.id, status=TaskStatus.open).count() == 0


def test_cost_increase_updates_price_never_below_breakeven(db, source, sandbox):
    run_catalog_sync(db, source)
    run_listing_sync(db, sandbox)
    s = _listing(db, sandbox, "TEST-1001-SYH-S")
    old = s.published_price
    s.variant.cost_price = D("400")
    db.commit()
    r = run_listing_sync(db, sandbox)
    assert r.stats["price_updates"] >= 1 and s.published_price > old


def test_manual_low_price_blocks_and_pauses(db, source, sandbox):
    run_catalog_sync(db, source)
    run_listing_sync(db, sandbox)
    s = _listing(db, sandbox, "TEST-1001-SYH-S")
    s.variant.manual_price = D("100")  # alış 250: zarar
    db.commit()
    run_listing_sync(db, sandbox)
    assert s.status == ListingStatus.paused and s.pause_reason == "price_blocked"
    assert db.query(Alert).filter_by(category="price_blocked").count() >= 1


def test_order_reserves_and_propagates_to_all_channels(db, source, sandbox):
    run_catalog_sync(db, source)
    run_listing_sync(db, sandbox)
    eo = ExternalOrder(external_id="O-1", status="new",
                       items=[ExternalOrderItem(sku="TEST-1001-SYH-S", quantity=2, unit_price=D("499.90"))])
    order, created = ingest_order(db, sandbox, eo)
    assert created and order.status == OrderStatus.reserved
    s = _listing(db, sandbox, "TEST-1001-SYH-S")
    db.refresh(s)
    assert s.published_stock == 2  # 5 - 2 rezerv - 1 pay
    # aynı sipariş tekrar gelirse çift rezervasyon olmaz
    _, created2 = ingest_order(db, sandbox, eo)
    assert not created2 and db.query(StockReservation).count() == 1
    # E-Depo'ya iletme görevi
    assert db.query(ManualTask).filter_by(action="forward_order", order_id=order.id).count() == 1
    # iptal -> rezervasyon serbest, stok geri
    change_status(db, order, OrderStatus.cancelled)
    db.refresh(s)
    assert s.published_stock == 4
    assert db.query(StockReservation).one().status == ReservationStatus.released


def test_shipped_reservation_consumed_after_feed_refresh(db, source, sandbox):
    run_catalog_sync(db, source)
    eo = ExternalOrder(external_id="O-2", status="new",
                       items=[ExternalOrderItem(sku="TEST-1002-BEJ-STD", quantity=1, unit_price=D("2000"))])
    order, _ = ingest_order(db, sandbox, eo, propagate=False)
    db.commit()
    change_status(db, order, OrderStatus.shipped, propagate=False)
    r = run_catalog_sync(db, source)
    assert r.stats["reservations_consumed"] == 1


def test_oversell_flagged(db, source, sandbox):
    run_catalog_sync(db, source)
    eo = ExternalOrder(external_id="O-3", status="new",
                       items=[ExternalOrderItem(sku="TEST-1001-SYH-L", quantity=1, unit_price=D("499.90"))])
    order, _ = ingest_order(db, sandbox, eo, propagate=False)
    assert order.oversold
    assert db.query(Alert).filter_by(category="oversold").count() == 1


def test_concurrent_orders_cannot_both_take_last_unit(db, source, sandbox):
    run_catalog_sync(db, source)
    v = db.query(Variant).filter_by(sku="TEST-1001-SYH-M").one()  # stok 2
    v.source_stock = 1
    db.commit()
    barrier = threading.Barrier(2)
    results = []

    def worker(n):
        s = dbmod.SessionLocal()
        try:
            from app.models import Channel
            ch = s.query(Channel).filter_by(code="sandbox").one()
            barrier.wait()
            o, _ = ingest_order(s, ch, ExternalOrder(external_id=f"C-{n}", status="new",
                                items=[ExternalOrderItem(sku="TEST-1001-SYH-M", quantity=1, unit_price=D("500"))]),
                                propagate=False)
            s.commit()
            results.append(o.oversold)
        finally:
            s.close()

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == [False, True]  # biri başarılı, diğeri fazla satış olarak işaretlendi


def test_sandbox_order_poll(db, source, sandbox):
    run_catalog_sync(db, source)
    run_listing_sync(db, sandbox)
    enqueue_sandbox_order(db, "sandbox", {"external_id": "SB-1", "items": [
        {"sku": "TEST-1002-BEJ-STD", "quantity": 1, "unit_price": "2500"}]})
    db.commit()
    r = poll_orders(db, sandbox)
    assert r.stats == {"fetched": 1, "new": 1, "updated": 0}
    assert db.query(Order).filter_by(external_id="SB-1").one().status == OrderStatus.reserved
    r2 = poll_orders(db, sandbox)
    assert r2.stats["fetched"] == 0


def test_dolap_order_poll_is_honestly_unsupported(db, dolap):
    r = poll_orders(db, dolap)
    assert r.status == "skipped" and "API" in r.error


def test_feed_anomaly_protection(db, source, sandbox):
    run_catalog_sync(db, source)
    run_listing_sync(db, sandbox)
    # Bozuk feed: yalnızca 1 ürünün yarısı geliyor -> %50 düşüş eşiği aşılmaz? 2 üründen 1 eksik = %50
    set_setting(db, "max_deactivation_ratio", 0.4)
    db.commit()
    partial = [SourceProduct(ref="TEST-1002", name="Oversize Triko Kazak",
                             variants=[SourceVariant(sku="TEST-1002-BEJ-STD", stock=10, cost_price=D("1180.50"))])]
    r = run_catalog_sync(db, source, products=partial)
    assert r.status == "partial"
    assert db.query(Product).filter_by(source_ref="TEST-1001").one().is_active  # pasife ALINMADI
    assert db.query(Alert).filter_by(category="feed_anomaly").count() == 1
    # Boş feed asla her şeyi kapatmaz
    r = run_catalog_sync(db, source, products=[])
    assert db.query(Product).filter_by(is_active=True).count() == 2


def test_removed_product_pauses_listing(db, source, sandbox):
    run_catalog_sync(db, source)
    run_listing_sync(db, sandbox)
    set_setting(db, "max_deactivation_ratio", 0.9)
    db.commit()
    keep = [SourceProduct(ref="TEST-1002", name="Oversize Triko Kazak",
                          variants=[SourceVariant(sku="TEST-1002-BEJ-STD", stock=10, cost_price=D("1180.50"))])]
    run_catalog_sync(db, source, products=keep)
    run_listing_sync(db, sandbox)
    assert _listing(db, sandbox, "TEST-1001-SYH-S").status == ListingStatus.paused


def test_api_failure_retries_then_recovers(db, source, sandbox):
    run_catalog_sync(db, source)
    sandbox.config = {"fail_next": True}
    db.commit()
    r = run_listing_sync(db, sandbox)
    assert r.stats["errors"] == 1
    r2 = run_listing_sync(db, sandbox)
    assert r2.stats["errors"] == 0
    assert db.query(Listing).filter_by(channel_id=sandbox.id, status=ListingStatus.active).count() == 3
