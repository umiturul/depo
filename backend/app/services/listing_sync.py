"""Satış kanalı ilan senkronizasyonu (ürün aktarımı + stok + fiyat).

Her varyant için kanaldaki "hedef durum" hesaplanır ve yayınlanmış durumla
karşılaştırılır; fark varsa kanal bağlayıcısına iletilir:
  * API'li kanal: değişiklik hemen uygulanır, başarısızsa sonraki turda tekrar denenir.
  * Manuel kanal (Dolap): ilan başına tek, güncel bir görev oluşturulur/güncellenir.

`Listing.status` kanaldaki GERÇEK durumu yansıtır; manuel kanalda yalnızca kullanıcı
görevi onayladığında değişir. Böylece panel, Dolap'ta gerçekte ne olduğunu gösterir.
"""
from __future__ import annotations

import logging
from decimal import Decimal

from sqlalchemy.orm import Session, joinedload, selectinload

from ..connectors.base import ListingTarget
from ..connectors.registry import sales_connector
from ..models import (
    AlertLevel,
    Channel,
    Listing,
    ListingStatus,
    ManualTask,
    PricingRule,
    Product,
    SyncRun,
    TaskStatus,
    User,
    Variant,
    utcnow,
)
from .alerts import raise_alert, resolve_alerts
from .content import build_description, build_title, content_hash
from .inventory import channel_stock, reserved_map, sellable
from .pricing import PriceInputs, PriceResult, compute_price
from .settings_store import all_settings

LIVE = {ListingStatus.active}
PUBLISHED = {ListingStatus.active, ListingStatus.paused, ListingStatus.error}


def pricing_rule_for(db: Session, channel_id: int | None) -> PricingRule | None:
    rule = db.query(PricingRule).filter(PricingRule.channel_id == channel_id).one_or_none()
    if rule is None and channel_id is not None:
        rule = db.query(PricingRule).filter(PricingRule.channel_id.is_(None)).one_or_none()
    return rule


def price_for(db: Session, channel: Channel, v: Variant, pi: PriceInputs | None = None) -> PriceResult:
    pi = pi or PriceInputs.from_rule(pricing_rule_for(db, channel.id))
    return compute_price(
        Decimal(v.cost_price) if v.cost_price is not None else None,
        pi,
        manual_price=Decimal(v.manual_price) if v.manual_price is not None else None,
        variant_min_price=Decimal(v.min_price) if v.min_price is not None else None,
    )


def _supersede_tasks(db: Session, listing: Listing) -> None:
    for t in db.query(ManualTask).filter(
        ManualTask.listing_id == listing.id, ManualTask.status == TaskStatus.open
    ):
        t.status = TaskStatus.superseded
        t.completed_at = utcnow()


def mark_published(listing: Listing, active: bool, price, stock: int, chash: str, external_id: str | None):
    listing.published_price = Decimal(price) if price is not None else None
    listing.published_stock = stock
    listing.published_content_hash = chash
    listing.status = ListingStatus.active if active else ListingStatus.paused
    if external_id:
        listing.external_id = external_id
    listing.error_count = 0
    listing.last_error = ""
    listing.out_of_sync_since = None
    listing.last_pushed_at = utcnow()


def run_listing_sync(db: Session, channel: Channel, variant_ids: list[int] | None = None) -> SyncRun:
    run = SyncRun(job="listings", channel_id=channel.id)
    db.add(run)
    db.flush()
    stats = dict(evaluated=0, created=0, published=0, price_updates=0, stock_updates=0, paused=0,
                 resumed=0, content_updates=0, deferred=0, blocked=0, errors=0)
    connector = sales_connector(channel, db)
    st = all_settings(db)
    pi = PriceInputs.from_rule(pricing_rule_for(db, channel.id))
    cfg = channel.config or {}
    buffer = int(st["safety_buffer"])
    threshold = int(st["low_stock_pause_threshold"])
    min_delta = Decimal(str(st["price_change_min_amount"]))
    max_errors = int(st["max_listing_errors"])

    q = db.query(Variant).join(Product).options(
        joinedload(Variant.product).selectinload(Product.images)
    )
    if variant_ids is not None:
        q = q.filter(Variant.id.in_(variant_ids))
    variants = q.all()
    vids = [v.id for v in variants]
    reserved = reserved_map(db, vids)
    listings = {
        l.variant_id: l
        for l in db.query(Listing)
        .options(selectinload(Listing.channel))
        .filter(Listing.channel_id == channel.id, Listing.variant_id.in_(vids))
    }

    for v in variants:
        p = v.product
        stats["evaluated"] += 1
        eligible = v.is_active and p.is_active and not p.excluded
        qty = channel_stock(sellable(v.source_stock if eligible else 0, reserved.get(v.id, 0), buffer), cfg, threshold)
        pr = price_for(db, channel, v, pi)
        listing = listings.get(v.id)
        if listing is None:
            if not eligible or qty == 0 or pr.blocked:
                continue
            listing = Listing(channel_id=channel.id, variant_id=v.id, status=ListingStatus.draft)
            listing.channel = channel
            db.add(listing)
            db.flush()
            stats["created"] += 1

        images = [im.url for im in p.images]
        attrs = {"size": v.size, "color": v.color, "barcode": v.barcode, "sku": v.sku,
                 "brand": p.brand, "category": p.category}
        title, desc = build_title(p, v, cfg), build_description(p, v, cfg)
        chash = content_hash(title, desc, images, attrs)
        listing.title, listing.description, listing.content_hash = title, desc, chash
        listing.desired_price, listing.desired_stock = pr.price, qty

        target_active = eligible and qty > 0 and not pr.blocked and not listing.manual_hold
        if pr.blocked:
            stats["blocked"] += 1
            raise_alert(db, AlertLevel.warning, "price_blocked", f"{v.sku}: {pr.reason}",
                        dedupe_key=f"price_blocked:{channel.id}:{v.id}", variant_id=v.id, channel_id=channel.id)
        else:
            resolve_alerts(db, f"price_blocked:{channel.id}:{v.id}")

        changes: set[str] = set()
        if listing.status in (ListingStatus.draft, ListingStatus.blocked, ListingStatus.pending_publish):
            if pr.blocked and listing.status == ListingStatus.draft:
                listing.status = ListingStatus.blocked
            elif not pr.blocked and listing.status == ListingStatus.blocked:
                listing.status = ListingStatus.draft
            wants = listing.status == ListingStatus.pending_publish or (
                channel.auto_publish and listing.status == ListingStatus.draft
            )
            if wants and target_active:
                changes.add("publish")
        elif listing.status in PUBLISHED:
            live = listing.status in LIVE
            if target_active:
                if not live:
                    changes.add("resume")
                if listing.published_price is None or abs(Decimal(pr.price) - listing.published_price) >= min_delta:
                    changes.add("price")
                if listing.published_stock != qty:
                    changes.add("stock")
                if listing.published_content_hash != chash:
                    changes.add("content")
                if listing.status == ListingStatus.error and not changes:
                    changes.add("stock")  # hata durumundan çıkmak için yeniden dene
            elif live:
                changes.add("pause")
                listing.pause_reason = (
                    "manual" if listing.manual_hold else "price_blocked" if pr.blocked else "out_of_stock"
                )

        if not changes:
            _supersede_tasks(db, listing)
            listing.out_of_sync_since = None
            continue

        target = ListingTarget(
            active=target_active, price=pr.price, stock=qty if target_active else 0, title=title,
            description=desc, images=images, content_hash=chash, attributes=attrs,
        )
        res = connector.apply(listing, target, changes)
        if res.deferred:
            stats["deferred"] += 1
            listing.out_of_sync_since = listing.out_of_sync_since or utcnow()
        elif res.ok:
            mark_published(listing, target.active, target.price, target.stock, chash, res.external_id)
            resolve_alerts(db, f"listing_error:{listing.id}")
        else:
            stats["errors"] += 1
            listing.error_count += 1
            listing.last_error = res.error
            listing.out_of_sync_since = listing.out_of_sync_since or utcnow()
            if listing.error_count >= max_errors or not res.retryable:
                if listing.status in PUBLISHED:
                    listing.status = ListingStatus.error
                raise_alert(db, AlertLevel.error, "sync_error",
                            f"{channel.name} ilan {v.sku}: {res.error} ({listing.error_count}. deneme)",
                            dedupe_key=f"listing_error:{listing.id}", listing_id=listing.id)
            continue
        for c, k in (("publish", "published"), ("price", "price_updates"), ("stock", "stock_updates"),
                     ("pause", "paused"), ("resume", "resumed"), ("content", "content_updates")):
            if c in changes:
                stats[k] += 1

    run.stats = stats
    run.status = "partial" if stats["errors"] else "success"
    run.finished_at = utcnow()
    channel.last_sync_at = utcnow()
    db.commit()
    return run


def sync_all_sales_channels(db: Session, variant_ids: list[int] | None = None) -> list[SyncRun]:
    """Stok değişikliğini (ör. yeni sipariş) tüm satış kanallarına yayar."""
    from ..models import ChannelKind

    runs = []
    for ch in db.query(Channel).filter(Channel.kind == ChannelKind.sales, Channel.is_active.is_(True)):
        runs.append(run_listing_sync(db, ch, variant_ids))
    return runs


def complete_manual_task(db: Session, task: ManualTask, user: User | None, external_id: str | None = None) -> None:
    """Kullanıcı Dolap'ta işlemi yaptığını onayladı: ilanın kanal durumunu güncelle."""
    if task.status != TaskStatus.open:
        raise ValueError("Görev zaten kapatılmış")
    pl = task.payload or {}
    if task.listing_id:
        listing = db.get(Listing, task.listing_id)
        if "publish" in pl.get("changes", []) and not (external_id or listing.external_id):
            raise ValueError("Yayınlanan ilanın Dolap ilan numarası/bağlantısı girilmelidir")
        mark_published(
            listing, bool(pl.get("active")), pl.get("price"), int(pl.get("stock") or 0),
            pl.get("content_hash", ""), external_id,
        )
    task.status = TaskStatus.done
    task.completed_at = utcnow()
    task.completed_by = user.id if user else None
