"""Merkezi stok defteri ve rezervasyon.

Satılabilir stok = kaynak stok − aktif rezervasyonlar − güvenlik payı

* Bir kanaldan sipariş geldiğinde varyant satırı `SELECT ... FOR NO KEY UPDATE` ile kilitlenir
  (FK eklemelerinin aldığı KEY SHARE kilidiyle çakışıp deadlock oluşturmaz),
  rezervasyon yazılır ve tüm kanallara giden stok yeniden hesaplanır. Böylece eş zamanlı
  iki sipariş aynı son adedi ikisi birden "satılabilir" göremez.
* Rezervasyon, sipariş kargoya verildikten SONRA gelen ilk feed senkronizasyonunda
  "tüketildi" sayılır (tedarikçi stoğu artık düşmüş kabul edilir). Böylece aynı satış hem
  rezervasyondan hem kaynak stoktan iki kez düşülmez.
* İptal/iade: aktif rezervasyon serbest bırakılır.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    AlertLevel,
    Order,
    OrderItem,
    OrderStatus,
    ReservationStatus,
    StockReservation,
    Variant,
    utcnow,
)
from .alerts import raise_alert
from .settings_store import get_setting


def reserved_qty(db: Session, variant_id: int) -> int:
    q = select(func.coalesce(func.sum(StockReservation.quantity), 0)).where(
        StockReservation.variant_id == variant_id, StockReservation.status == ReservationStatus.active
    )
    return int(db.execute(q).scalar_one())


def reserved_map(db: Session, variant_ids: list[int] | None = None) -> dict[int, int]:
    q = select(StockReservation.variant_id, func.sum(StockReservation.quantity)).where(
        StockReservation.status == ReservationStatus.active
    )
    if variant_ids is not None:
        q = q.where(StockReservation.variant_id.in_(variant_ids))
    return {vid: int(n) for vid, n in db.execute(q.group_by(StockReservation.variant_id))}


def sellable(source_stock: int, reserved: int, safety_buffer: int) -> int:
    return max(0, source_stock - reserved - safety_buffer)


def channel_stock(sellable_qty: int, channel_cfg: dict, pause_threshold: int) -> int:
    """Kanala gösterilecek adet: kanal tamponu ve üst sınır uygulanır."""
    qty = sellable_qty - int(channel_cfg.get("stock_buffer", 0))
    cap = channel_cfg.get("max_listed_stock")
    if cap is not None:
        qty = min(qty, int(cap))
    if qty <= pause_threshold:
        return 0
    return max(0, qty)


def available_for_variant(db: Session, v: Variant) -> int:
    return sellable(v.source_stock if v.is_active else 0, reserved_qty(db, v.id), int(get_setting(db, "safety_buffer")))


def reserve_order(db: Session, order: Order) -> list[int]:
    """Siparişin kalemleri için rezervasyon yapar. Etkilenen varyant id'lerini döndürür.

    İdempotenttir: kalem başına tek rezervasyon (order_item_id benzersiz).
    """
    buffer = int(get_setting(db, "safety_buffer"))
    touched: list[int] = []
    # Kilit sırası sabit (variant_id artan) -> kilitlenme (deadlock) olmaz
    items = sorted((i for i in order.items if i.variant_id), key=lambda i: i.variant_id)
    for item in items:
        exists = db.query(StockReservation).filter_by(order_item_id=item.id).one_or_none()
        if exists:
            continue
        v = db.execute(select(Variant).where(Variant.id == item.variant_id).with_for_update(key_share=True)).scalar_one()
        # Güvenlik payı burada düşülmez: sipariş zaten alınmış, fiziksel stok yeterli mi bakılır
        avail = sellable(v.source_stock if v.is_active else 0, reserved_qty(db, v.id), 0)
        if avail < item.quantity:
            order.oversold = True
            raise_alert(
                db,
                AlertLevel.critical,
                "oversold",
                f"Sipariş {order.external_id}: {v.sku} için stok yetersiz "
                f"(istenen {item.quantity}, mevcut {avail}). Tedarikçiyle kontrol edin veya iptal edin.",
                dedupe_key=f"oversold:{order.id}:{v.id}",
                order_id=order.id,
                variant_id=v.id,
            )
        elif avail - item.quantity < buffer:
            raise_alert(
                db,
                AlertLevel.warning,
                "low_stock",
                f"{v.sku} stoğu kritik seviyede (kalan {avail - item.quantity}).",
                dedupe_key=f"low_stock:{v.id}",
                variant_id=v.id,
            )
        db.add(StockReservation(variant_id=v.id, order_item_id=item.id, quantity=item.quantity))
        touched.append(v.id)
    db.flush()
    return touched


def release_order(db: Session, order: Order) -> list[int]:
    touched = []
    item_ids = [i.id for i in order.items]
    if not item_ids:
        return touched
    for r in db.query(StockReservation).filter(
        StockReservation.order_item_id.in_(item_ids), StockReservation.status == ReservationStatus.active
    ):
        r.status = ReservationStatus.released
        r.closed_at = utcnow()
        touched.append(r.variant_id)
    db.flush()
    return touched


def consume_shipped_reservations(db: Session, feed_fetched_at: datetime) -> int:
    """Kargolanmış ve sonrasında feed'i yenilenmiş siparişlerin rezervasyonlarını kapatır."""
    q = (
        db.query(StockReservation)
        .join(OrderItem, OrderItem.id == StockReservation.order_item_id)
        .join(Order, Order.id == OrderItem.order_id)
        .filter(
            StockReservation.status == ReservationStatus.active,
            Order.status.in_([OrderStatus.shipped, OrderStatus.delivered]),
            Order.shipped_at.is_not(None),
            Order.shipped_at < feed_fetched_at,
        )
    )
    n = 0
    for r in q:
        r.status = ReservationStatus.consumed
        r.closed_at = utcnow()
        n += 1
    return n
