"""Sipariş yönetimi: alma (API/manuel), rezervasyon, durum geçişleri, iptal/iade."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from ..connectors.base import ConnectorError, ExternalOrder, NotSupported
from ..connectors.registry import sales_connector
from ..models import (
    AlertLevel,
    Channel,
    ChannelKind,
    Listing,
    ManualTask,
    Order,
    OrderItem,
    OrderStatus,
    SyncRun,
    Variant,
    utcnow,
)
from .alerts import raise_alert, resolve_alerts
from .inventory import release_order, reserve_order
from .listing_sync import pricing_rule_for, sync_all_sales_channels
from .pricing import PriceInputs

# İzin verilen durum geçişleri
TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.new: {OrderStatus.reserved, OrderStatus.cancelled},
    OrderStatus.reserved: {OrderStatus.forwarded, OrderStatus.shipped, OrderStatus.cancelled},
    OrderStatus.forwarded: {OrderStatus.shipped, OrderStatus.cancelled},
    OrderStatus.shipped: {OrderStatus.delivered, OrderStatus.returned},
    OrderStatus.delivered: {OrderStatus.returned},
    OrderStatus.cancelled: set(),
    OrderStatus.returned: set(),
}
EXTERNAL_STATUS = {
    "new": OrderStatus.new,
    "shipped": OrderStatus.shipped,
    "delivered": OrderStatus.delivered,
    "cancelled": OrderStatus.cancelled,
    "returned": OrderStatus.returned,
}


def _match_variant(db: Session, channel: Channel, sku: str, barcode: str, listing_ext: str) -> Variant | None:
    if sku:
        v = db.query(Variant).filter(Variant.sku == sku).one_or_none()
        if v:
            return v
    if barcode:
        v = db.query(Variant).filter(Variant.barcode == barcode).first()
        if v:
            return v
    if listing_ext:
        l = db.query(Listing).filter_by(channel_id=channel.id, external_id=listing_ext).one_or_none()
        if l:
            return l.variant
    return None


def ingest_order(db: Session, channel: Channel, eo: ExternalOrder, propagate: bool = True) -> tuple[Order, bool]:
    """Siparişi kaydeder (idempotent). (sipariş, yeni_mi) döndürür."""
    order = db.query(Order).filter_by(channel_id=channel.id, external_id=eo.external_id).one_or_none()
    if order is not None:
        new_status = EXTERNAL_STATUS.get(eo.status)
        if new_status and new_status != order.status:
            try:
                change_status(db, order, new_status, propagate=propagate)
            except ValueError:
                pass  # kanal geçersiz geçiş bildirdi; mevcut durumu koru
        return order, False

    pi = PriceInputs.from_rule(pricing_rule_for(db, channel.id))
    order = Order(
        channel_id=channel.id,
        external_id=eo.external_id,
        status=OrderStatus.new,
        customer_name=eo.customer_name,
        shipping_address=eo.shipping_address,
        cargo_tracking=eo.cargo_tracking,
        raw=eo.raw,
        ordered_at=eo.ordered_at or utcnow(),
    )
    db.add(order)
    total = Decimal("0")
    cost = Decimal("0")
    unmatched = []
    for it in eo.items:
        v = _match_variant(db, channel, it.sku, it.barcode, it.listing_external_id)
        oi = OrderItem(
            variant_id=v.id if v else None,
            sku=v.sku if v else it.sku,
            barcode=v.barcode if v else it.barcode,
            product_name=v.product.name if v else it.product_name,
            size=v.size if v else it.size,
            color=v.color if v else it.color,
            quantity=it.quantity,
            unit_price=it.unit_price,
            unit_cost=Decimal(v.cost_price) if v else Decimal("0"),
        )
        order.items.append(oi)
        total += it.unit_price * it.quantity
        cost += oi.unit_cost * it.quantity
        if v is None:
            unmatched.append(it.sku or it.barcode or it.listing_external_id or "?")
    order.total_amount = eo.total_amount if eo.total_amount is not None else total
    order.commission_amount = (
        eo.commission_amount
        if eo.commission_amount is not None
        else (order.total_amount * pi.commission_percent / 100).quantize(Decimal("0.01"))
    )
    order.shipping_cost = eo.shipping_cost if eo.shipping_cost is not None else pi.shipping_cost
    order.cost_amount = cost
    db.flush()

    touched = reserve_order(db, order)
    order.status = OrderStatus.reserved
    if unmatched:
        raise_alert(db, AlertLevel.error, "order", f"Sipariş {eo.external_id}: eşleşmeyen ürün(ler) {', '.join(unmatched)}",
                    dedupe_key=f"order_unmatched:{order.id}", order_id=order.id)
    raise_alert(db, AlertLevel.info, "order", f"Yeni {channel.name} siparişi: {eo.external_id} ({order.total_amount} TL)",
                order_id=order.id)
    _create_forward_task(db, order, channel)
    initial = EXTERNAL_STATUS.get(eo.status, OrderStatus.new)
    if initial in (OrderStatus.cancelled, OrderStatus.returned, OrderStatus.shipped, OrderStatus.delivered):
        _apply_status(db, order, initial)
    db.flush()
    if propagate and touched:
        db.commit()
        sync_all_sales_channels(db, touched)
    return order, True


def _create_forward_task(db: Session, order: Order, channel: Channel) -> None:
    """Moda Yakamoz'a sipariş iletimi: E-Depo sipariş API'si doğrulanmadığı için manuel görev."""
    source = db.query(Channel).filter(Channel.kind == ChannelKind.source).first()
    if source is None:
        return
    lines = [f"{i.quantity} x {i.product_name} ({i.sku}) {i.color} {i.size}" for i in order.items]
    db.add(
        ManualTask(
            channel_id=source.id,
            order_id=order.id,
            action="forward_order",
            priority=1,
            title=f"Siparişi E-Depo'ya ilet: {channel.name} #{order.external_id}",
            payload={"lines": lines, "customer": order.customer_name, "address": order.shipping_address},
            dedupe_key=f"forward_order:{order.id}",
        )
    )


def _apply_status(db: Session, order: Order, new: OrderStatus) -> list[int]:
    touched: list[int] = []
    order.status = new
    if new == OrderStatus.shipped and order.shipped_at is None:
        order.shipped_at = utcnow()
    if new in (OrderStatus.cancelled, OrderStatus.returned):
        touched = release_order(db, order)
        order.closed_at = utcnow()
        resolve_alerts(db, f"order_unmatched:{order.id}")
    if new == OrderStatus.delivered:
        order.closed_at = utcnow()
    return touched


def change_status(db: Session, order: Order, new: OrderStatus, propagate: bool = True) -> None:
    if new == order.status:
        return
    if new not in TRANSITIONS[order.status]:
        raise ValueError(f"Geçersiz durum geçişi: {order.status.value} → {new.value}")
    touched = _apply_status(db, order, new)
    db.commit()
    if propagate and touched:
        sync_all_sales_channels(db, touched)


def poll_orders(db: Session, channel: Channel) -> SyncRun:
    run = SyncRun(job="orders", channel_id=channel.id)
    db.add(run)
    db.flush()
    stats = dict(fetched=0, new=0, updated=0)
    try:
        orders = sales_connector(channel, db).fetch_orders(channel.last_sync_at)
    except NotSupported as e:
        run.status, run.error, run.finished_at = "skipped", str(e), utcnow()
        db.commit()
        return run
    except ConnectorError as e:
        run.status, run.error, run.finished_at = "failed", str(e), utcnow()
        raise_alert(db, AlertLevel.error, "sync_error", f"{channel.name} siparişleri okunamadı: {e}",
                    dedupe_key=f"orders_fetch:{channel.id}")
        db.commit()
        return run
    resolve_alerts(db, f"orders_fetch:{channel.id}")
    all_touched: set[int] = set()
    for eo in orders:
        stats["fetched"] += 1
        order, created = ingest_order(db, channel, eo, propagate=False)
        stats["new" if created else "updated"] += 1
        all_touched.update(i.variant_id for i in order.items if i.variant_id)
    run.stats, run.status, run.finished_at = stats, "success", utcnow()
    db.commit()
    if all_touched:
        sync_all_sales_channels(db, sorted(all_touched))
    return run
