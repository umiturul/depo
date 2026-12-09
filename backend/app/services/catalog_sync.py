"""Kaynak (E-Depo) katalog senkronizasyonu.

* Ürünler (kaynak kanal, model kodu) ile, varyantlar SKU ile eşleşir -> tekrar aktarım olmaz.
* İçerik değişikliği SHA-256 hash ile algılanır.
* Feed'de artık bulunmayan ürünler pasife alınır (stok 0) — ANCAK feed bozuk/eksik
  görünüyorsa (ürün sayısı ani düşüş) pasife alma iptal edilir ve uyarı üretilir.
"""
from __future__ import annotations

import hashlib
import json
import logging

from sqlalchemy.orm import Session, selectinload

from ..connectors.base import ConnectorError, SourceProduct
from ..connectors.registry import source_connector
from ..models import AlertLevel, Channel, Product, ProductImage, SyncRun, Variant, utcnow
from .alerts import raise_alert, resolve_alerts
from .inventory import consume_shipped_reservations
from .settings_store import get_setting

log = logging.getLogger(__name__)


def _product_hash(sp: SourceProduct) -> str:
    raw = json.dumps(
        [sp.name, sp.description, sp.brand, sp.category, sp.images, sp.attributes], ensure_ascii=False, sort_keys=True
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def run_catalog_sync(db: Session, channel: Channel, products: list[SourceProduct] | None = None) -> SyncRun:
    run = SyncRun(job="catalog", channel_id=channel.id)
    db.add(run)
    db.flush()
    started = utcnow()
    stats = dict(products_seen=0, created=0, updated=0, variants_created=0, stock_changed=0,
                 cost_changed=0, deactivated=0, skipped=0, reservations_consumed=0)
    try:
        if products is None:
            products = list(source_connector(channel, db).fetch_catalog())
    except ConnectorError as e:
        run.status, run.error, run.finished_at = "failed", str(e), utcnow()
        raise_alert(db, AlertLevel.error, "sync_error", f"E-Depo katalog okunamadı: {e}",
                    dedupe_key=f"catalog_fetch:{channel.id}", channel_id=channel.id)
        db.commit()
        return run
    resolve_alerts(db, f"catalog_fetch:{channel.id}")

    existing = {
        p.source_ref: p
        for p in db.query(Product)
        .options(selectinload(Product.variants), selectinload(Product.images))
        .filter(Product.source_channel_id == channel.id)
    }
    sku_owner = {sku: pid for sku, pid in db.query(Variant.sku, Variant.product_id)}
    seen_refs: set[str] = set()
    now = utcnow()
    active_before = sum(1 for p in existing.values() if p.is_active) or 1

    for sp in products:
        if not sp.ref or not sp.name:
            stats["skipped"] += 1
            continue
        stats["products_seen"] += 1
        seen_refs.add(sp.ref)
        h = _product_hash(sp)
        p = existing.get(sp.ref)
        if p is None:
            p = Product(source_channel_id=channel.id, source_ref=sp.ref, name=sp.name)
            db.add(p)
            existing[sp.ref] = p
            stats["created"] += 1
            p.content_hash = ""
        if p.content_hash != h:
            if p.id:
                stats["updated"] += 1
            p.name, p.description, p.brand = sp.name, sp.description, sp.brand
            p.category, p.attributes, p.content_hash = sp.category, sp.attributes, h
            p.images = [ProductImage(url=u, position=i) for i, u in enumerate(sp.images)]
        p.is_active = True
        db.flush()

        by_sku = {v.sku: v for v in p.variants}
        seen_skus = set()
        for sv in sp.variants:
            if not sv.sku or sv.sku in seen_skus:
                stats["skipped"] += 1
                continue
            seen_skus.add(sv.sku)
            v = by_sku.get(sv.sku)
            if v is None:
                owner = sku_owner.get(sv.sku)
                if owner is not None and owner != p.id:
                    raise_alert(db, AlertLevel.warning, "data_quality",
                                f"SKU {sv.sku} birden fazla üründe geçiyor; ikinci kayıt atlandı.",
                                dedupe_key=f"dup_sku:{sv.sku}")
                    stats["skipped"] += 1
                    continue
                v = Variant(product_id=p.id, sku=sv.sku, source_stock=0)
                db.add(v)
                p.variants.append(v)
                sku_owner[sv.sku] = p.id
                stats["variants_created"] += 1
            v.barcode, v.size, v.color = sv.barcode, sv.size, sv.color
            if v.source_stock != sv.stock:
                stats["stock_changed"] += 1
                v.source_stock = sv.stock
                v.stock_updated_at = now
            if sv.cost_price is not None and v.cost_price != sv.cost_price:
                if v.id:
                    stats["cost_changed"] += 1
                v.cost_price = sv.cost_price
            v.list_price = sv.list_price
            v.is_active = True
        # Üründe artık bulunmayan varyantlar
        for sku, v in by_sku.items():
            if sku not in seen_skus and v.is_active:
                v.is_active = False
                v.source_stock = 0
                stats["stock_changed"] += 1

    # Feed'de olmayan ürünler: güvenlik kontrolüyle pasife al
    missing = [p for ref, p in existing.items() if ref not in seen_refs and p.is_active]
    ratio = len(missing) / active_before
    max_ratio = float(get_setting(db, "max_deactivation_ratio"))
    if missing and (stats["products_seen"] == 0 or ratio > max_ratio):
        raise_alert(db, AlertLevel.critical, "feed_anomaly",
                    f"Feed'de {len(missing)} ürün eksik (%{ratio*100:.0f}). Feed bozuk olabilir; "
                    "ürünler pasife ALINMADI. Feed'i kontrol edin.",
                    dedupe_key=f"feed_anomaly:{channel.id}", missing=len(missing))
        run.status = "partial"
    else:
        for p in missing:
            p.is_active = False
            for v in p.variants:
                v.source_stock = 0
                v.is_active = False
            stats["deactivated"] += 1
        resolve_alerts(db, f"feed_anomaly:{channel.id}")
        run.status = "success"

    stats["reservations_consumed"] = consume_shipped_reservations(db, started)
    channel.last_sync_at = utcnow()
    run.stats, run.finished_at = stats, utcnow()
    db.commit()
    log.info("Katalog senkronizasyonu: %s", stats)
    return run
