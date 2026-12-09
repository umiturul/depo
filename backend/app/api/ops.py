"""Genel bakış, sipariş, manuel görev, kanal, senkronizasyon, uyarı, analiz ve ayar uçları."""
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from ..connectors.base import ConnectorError, ExternalOrder, ExternalOrderItem
from ..connectors.feed_source import PRESETS
from ..connectors.registry import PLANNED_CHANNELS, SALES_CONNECTORS, sales_connector, source_connector
from ..connectors.sandbox import enqueue_sandbox_order
from ..db import get_db
from ..models import (
    Alert,
    AlertLevel,
    Channel,
    ChannelKind,
    Credential,
    Listing,
    ListingStatus,
    ManualTask,
    Order,
    OrderStatus,
    Product,
    Role,
    SyncRun,
    TaskStatus,
    User,
    Variant,
    utcnow,
)
from ..security import audit, current_user, require, set_credential
from ..services import jobs
from ..services.inventory import reserved_map, sellable
from ..services.listing_sync import complete_manual_task, pricing_rule_for
from ..services.orders import TRANSITIONS, change_status, ingest_order
from ..services.pricing import PriceInputs
from ..services.settings_store import DEFAULTS, all_settings, set_setting

router = APIRouter(prefix="/api", tags=["ops"])
TZ = ZoneInfo("Europe/Istanbul")
UPLOAD_DIR = Path(__file__).resolve().parents[2] / "data" / "uploads"
CLOSED = (OrderStatus.cancelled, OrderStatus.returned)


def _today_start() -> datetime:
    return datetime.combine(datetime.now(TZ).date(), time.min, tzinfo=TZ)


def _order_profit(db: Session, o: Order, cache: dict) -> Decimal:
    if o.channel_id not in cache:
        cache[o.channel_id] = PriceInputs.from_rule(pricing_rule_for(db, o.channel_id))
    pi = cache[o.channel_id]
    units = sum(i.quantity for i in o.items) or 1
    other = (pi.packaging_cost + pi.extra_cost + pi.fixed_fee) * units
    tax = o.total_amount * pi.tax_percent / 100
    return (o.total_amount - o.commission_amount - o.shipping_cost - o.cost_amount - other - tax).quantize(Decimal("0.01"))


# ------------------------------------------------------------------ genel bakış
@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), _: User = Depends(current_user)):
    st = all_settings(db)
    variants = db.query(Variant).join(Product).filter(
        Variant.is_active.is_(True), Product.is_active.is_(True), Product.excluded.is_(False)).all()
    res = reserved_map(db)
    sellable_total = sum(sellable(v.source_stock, res.get(v.id, 0), int(st["safety_buffer"])) for v in variants)
    today = _today_start()
    todays = db.query(Order).options(selectinload(Order.items)).filter(
        Order.ordered_at >= today, Order.status.notin_(CLOSED)).all()
    cache: dict = {}
    mismatches = db.query(Listing).filter(
        Listing.status == ListingStatus.active, Listing.published_stock != Listing.desired_stock).count()
    per_channel = []
    for ch in db.query(Channel).filter(Channel.kind == ChannelKind.sales).order_by(Channel.id):
        counts = dict(db.query(Listing.status, func.count()).filter(Listing.channel_id == ch.id).group_by(Listing.status))
        per_channel.append({"id": ch.id, "code": ch.code, "name": ch.name, "mode": ch.mode.value, "is_active": ch.is_active,
                            "last_sync_at": ch.last_sync_at, "counts": {k.value: v for k, v in counts.items()}})
    src = db.query(Channel).filter(Channel.kind == ChannelKind.source).first()
    return {
        "total_products": db.query(Product).filter(Product.is_active.is_(True)).count(),
        "total_variants": len(variants),
        "active_listings": db.query(Listing).filter(Listing.status == ListingStatus.active).count(),
        "sellable_stock": sellable_total,
        "daily_orders": len(todays),
        "daily_revenue": sum((o.total_amount for o in todays), Decimal("0")),
        "daily_net_profit": sum((_order_profit(db, o, cache) for o in todays), Decimal("0")),
        "sync_errors": db.query(Alert).filter(Alert.resolved_at.is_(None), Alert.category == "sync_error").count(),
        "stock_mismatches": mismatches,
        "open_alerts": db.query(Alert).filter(Alert.resolved_at.is_(None), Alert.level.in_(
            [AlertLevel.error, AlertLevel.critical, AlertLevel.warning])).count(),
        "open_tasks": db.query(ManualTask).filter(ManualTask.status == TaskStatus.open).count(),
        "urgent_tasks": db.query(ManualTask).filter(ManualTask.status == TaskStatus.open, ManualTask.priority <= 2).count(),
        "last_catalog_sync": src.last_sync_at if src else None,
        "channels": per_channel,
        "recent_orders": [_order_row(o) for o in db.query(Order).order_by(Order.ordered_at.desc()).limit(8)],
    }


# ------------------------------------------------------------------ siparişler
def _order_row(o: Order) -> dict:
    return {"id": o.id, "channel_id": o.channel_id, "channel": o.channel.name if o.channel else "",
            "external_id": o.external_id, "status": o.status.value, "customer_name": o.customer_name,
            "total_amount": o.total_amount, "ordered_at": o.ordered_at, "oversold": o.oversold,
            "item_count": sum(i.quantity for i in o.items)}


@router.get("/orders")
def list_orders(status: str = "", channel_id: int | None = None, q: str = "", page: int = 1, page_size: int = 50,
                db: Session = Depends(get_db), _: User = Depends(current_user)):
    query = db.query(Order)
    if status:
        query = query.filter(Order.status == OrderStatus(status))
    if channel_id:
        query = query.filter(Order.channel_id == channel_id)
    if q:
        query = query.filter(Order.external_id.ilike(f"%{q}%") | Order.customer_name.ilike(f"%{q}%"))
    total = query.count()
    page_size = max(1, min(page_size, 200))
    items = query.options(selectinload(Order.items), selectinload(Order.channel)).order_by(Order.ordered_at.desc()) \
        .offset((max(page, 1) - 1) * page_size).limit(page_size).all()
    return {"total": total, "items": [_order_row(o) for o in items]}


@router.get("/orders/{oid}")
def get_order(oid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    o = db.get(Order, oid)
    if o is None:
        raise HTTPException(404, "Sipariş yok")
    return {**_order_row(o), "shipping_address": o.shipping_address, "commission_amount": o.commission_amount,
            "shipping_cost": o.shipping_cost, "cost_amount": o.cost_amount, "cargo_tracking": o.cargo_tracking,
            "notes": o.notes, "net_profit": _order_profit(db, o, {}),
            "items": [{"sku": i.sku, "barcode": i.barcode, "product_name": i.product_name, "size": i.size,
                       "color": i.color, "quantity": i.quantity, "unit_price": i.unit_price, "unit_cost": i.unit_cost,
                       "variant_id": i.variant_id} for i in o.items],
            "allowed_status": [s.value for s in TRANSITIONS[o.status]]}


class ManualOrderItem(BaseModel):
    sku: str = ""
    barcode: str = ""
    listing_external_id: str = ""
    quantity: int = Field(default=1, ge=1, le=100)
    unit_price: Decimal = Field(ge=0)


class ManualOrderIn(BaseModel):
    channel_id: int
    external_id: str = Field(min_length=1, max_length=100)
    customer_name: str = ""
    shipping_address: str = ""
    total_amount: Decimal | None = None
    commission_amount: Decimal | None = None
    shipping_cost: Decimal | None = None
    items: list[ManualOrderItem] = Field(min_length=1)


@router.post("/orders/manual")
def create_manual_order(body: ManualOrderIn, db: Session = Depends(get_db), user: User = Depends(require(Role.operator))):
    """API'si olmayan kanallardan (Dolap) gelen siparişi panelden kaydeder → anında rezervasyon."""
    ch = db.get(Channel, body.channel_id)
    if ch is None or ch.kind != ChannelKind.sales:
        raise HTTPException(400, "Geçersiz satış kanalı")
    eo = ExternalOrder(
        external_id=body.external_id.strip(), status="new", customer_name=body.customer_name,
        shipping_address=body.shipping_address, total_amount=body.total_amount,
        commission_amount=body.commission_amount, shipping_cost=body.shipping_cost,
        items=[ExternalOrderItem(sku=i.sku.strip(), barcode=i.barcode.strip(), listing_external_id=i.listing_external_id.strip(),
                                 quantity=i.quantity, unit_price=i.unit_price) for i in body.items],
        raw={"entered_by": user.id, "source": "manual"},
    )
    order, created = ingest_order(db, ch, eo, propagate=False)
    if not created:
        raise HTTPException(409, "Bu sipariş numarası bu kanalda zaten kayıtlı")
    audit(db, user, "order_manual_create", "order", order.id, external_id=order.external_id)
    db.commit()
    from ..services.listing_sync import sync_all_sales_channels
    sync_all_sales_channels(db, [i.variant_id for i in order.items if i.variant_id])
    return {"id": order.id, "oversold": order.oversold}


class StatusIn(BaseModel):
    status: OrderStatus
    cargo_tracking: str = ""
    notes: str = ""


@router.post("/orders/{oid}/status")
def set_order_status(oid: int, body: StatusIn, db: Session = Depends(get_db), user: User = Depends(require(Role.operator))):
    o = db.get(Order, oid)
    if o is None:
        raise HTTPException(404, "Sipariş yok")
    old = o.status
    if body.cargo_tracking:
        o.cargo_tracking = body.cargo_tracking
    if body.notes:
        o.notes = body.notes
    if body.status == OrderStatus.forwarded:
        for t in db.query(ManualTask).filter_by(order_id=o.id, action="forward_order", status=TaskStatus.open):
            t.status, t.completed_at, t.completed_by = TaskStatus.done, utcnow(), user.id
    audit(db, user, "order_status", "order", o.id, old=old.value, new=body.status.value)
    try:
        change_status(db, o, body.status)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    return {"ok": True}


# ------------------------------------------------------------------ manuel görevler (Dolap işlem kuyruğu)
@router.get("/tasks")
def list_tasks(status: str = "open", channel_id: int | None = None, action: str = "", limit: int = 200,
               db: Session = Depends(get_db), _: User = Depends(current_user)):
    q = db.query(ManualTask).options(selectinload(ManualTask.channel))
    if status:
        q = q.filter(ManualTask.status == TaskStatus(status))
    if channel_id:
        q = q.filter(ManualTask.channel_id == channel_id)
    if action:
        q = q.filter(ManualTask.action == action)
    rows = q.order_by(ManualTask.priority, ManualTask.created_at).limit(min(limit, 1000)).all()
    counts = dict(db.query(ManualTask.action, func.count()).filter(ManualTask.status == TaskStatus.open).group_by(ManualTask.action))
    return {"counts": counts, "items": [
        {"id": t.id, "channel": t.channel.name, "channel_id": t.channel_id, "listing_id": t.listing_id,
         "order_id": t.order_id, "action": t.action, "priority": t.priority, "title": t.title, "payload": t.payload,
         "status": t.status.value, "created_at": t.created_at, "completed_at": t.completed_at} for t in rows]}


class CompleteIn(BaseModel):
    external_id: str | None = Field(default=None, max_length=100)


@router.post("/tasks/{tid}/complete")
def complete_task(tid: int, body: CompleteIn, db: Session = Depends(get_db), user: User = Depends(require(Role.operator))):
    t = db.get(ManualTask, tid)
    if t is None:
        raise HTTPException(404, "Görev yok")
    try:
        if t.action == "forward_order" and t.order_id:
            o = db.get(Order, t.order_id)
            t.status, t.completed_at, t.completed_by = TaskStatus.done, utcnow(), user.id
            if o.status == OrderStatus.reserved:
                change_status(db, o, OrderStatus.forwarded, propagate=False)
        else:
            complete_manual_task(db, t, user, (body.external_id or "").strip() or None)
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit(db, user, "task_complete", "task", t.id, task_action=t.action, external_id=body.external_id)
    db.commit()
    return {"ok": True}


@router.post("/tasks/{tid}/dismiss")
def dismiss_task(tid: int, db: Session = Depends(get_db), user: User = Depends(require(Role.operator))):
    t = db.get(ManualTask, tid)
    if t is None or t.status != TaskStatus.open:
        raise HTTPException(404, "Açık görev yok")
    t.status, t.completed_at, t.completed_by = TaskStatus.dismissed, utcnow(), user.id
    audit(db, user, "task_dismiss", "task", t.id)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ kanallar
def _channel_out(db: Session, ch: Channel) -> dict:
    creds = [c.key for c in db.query(Credential).filter_by(channel_id=ch.id)]
    desc = SALES_CONNECTORS[ch.connector].description if ch.connector in SALES_CONNECTORS else (
        "XML/CSV feed okuma (alan eşlemesi yapılandırılabilir)")
    caps = sorted(SALES_CONNECTORS[ch.connector].capabilities) if ch.connector in SALES_CONNECTORS else ["catalog", "stock", "price"]
    return {"id": ch.id, "code": ch.code, "name": ch.name, "kind": ch.kind.value, "connector": ch.connector,
            "mode": ch.mode.value, "is_active": ch.is_active, "auto_publish": ch.auto_publish, "config": ch.config,
            "credentials_set": creds, "description": desc, "capabilities": caps, "last_sync_at": ch.last_sync_at}


@router.get("/channels")
def list_channels(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return {"channels": [_channel_out(db, c) for c in db.query(Channel).order_by(Channel.id)],
            "planned": PLANNED_CHANNELS, "feed_presets": PRESETS}


class ChannelPatch(BaseModel):
    is_active: bool | None = None
    auto_publish: bool | None = None
    config: dict | None = None


@router.patch("/channels/{cid}")
def patch_channel(cid: int, body: ChannelPatch, db: Session = Depends(get_db), user: User = Depends(require(Role.admin))):
    ch = db.get(Channel, cid)
    if ch is None:
        raise HTTPException(404, "Kanal yok")
    if body.is_active is not None:
        ch.is_active = body.is_active
    if body.auto_publish is not None:
        ch.auto_publish = body.auto_publish
    if body.config is not None:
        # feed_path yalnızca dosya yükleme ucuyla ayarlanır (keyfi dosya okumayı önler)
        if "feed_path" in body.config:
            raise HTTPException(422, "feed_path doğrudan ayarlanamaz; dosya yükleme kullanın")
        cfg = dict(ch.config or {})
        cfg.update(body.config)
        ch.config = cfg
    audit(db, user, "channel_update", "channel", ch.id, **body.model_dump(exclude_none=True))
    db.commit()
    return _channel_out(db, ch)


class CredentialIn(BaseModel):
    key: str = Field(pattern="^(feed_url|api_key|api_secret|seller_id)$")
    value: str = Field(min_length=1, max_length=2000)


@router.put("/channels/{cid}/credentials")
def put_credential(cid: int, body: CredentialIn, db: Session = Depends(get_db), user: User = Depends(require(Role.admin))):
    ch = db.get(Channel, cid)
    if ch is None:
        raise HTTPException(404, "Kanal yok")
    if body.key == "feed_url" and not body.value.lower().startswith(("https://", "http://")):
        raise HTTPException(422, "Feed adresi http(s) ile başlamalı")
    try:
        set_credential(db, ch.id, body.key, body.value.strip())
    except RuntimeError as e:
        raise HTTPException(500, str(e))
    audit(db, user, "credential_set", "channel", ch.id, key=body.key)  # değer asla loglanmaz
    db.commit()
    return {"ok": True}


@router.delete("/channels/{cid}/credentials/{key}")
def delete_credential(cid: int, key: str, db: Session = Depends(get_db), user: User = Depends(require(Role.admin))):
    db.query(Credential).filter_by(channel_id=cid, key=key).delete()
    audit(db, user, "credential_delete", "channel", cid, key=key)
    db.commit()
    return {"ok": True}


@router.post("/channels/{cid}/test")
def test_channel(cid: int, db: Session = Depends(get_db), _: User = Depends(require(Role.operator))):
    ch = db.get(Channel, cid)
    if ch is None:
        raise HTTPException(404, "Kanal yok")
    try:
        if ch.kind == ChannelKind.source:
            products = list(source_connector(ch, db).fetch_catalog())
            sample = [{"ref": p.ref, "name": p.name, "variants": len(p.variants), "images": len(p.images),
                       "first_variant": p.variants[0].__dict__ if p.variants else None} for p in products[:5]]
            return {"ok": True, "message": f"{len(products)} ürün, {sum(len(p.variants) for p in products)} varyant okundu",
                    "sample": sample}
        return {"ok": True, "message": sales_connector(ch, db).test_connection()}
    except (ConnectorError, RuntimeError) as e:
        return {"ok": False, "message": str(e)}


@router.post("/channels/{cid}/feed-upload")
async def upload_feed(cid: int, file: UploadFile, db: Session = Depends(get_db), user: User = Depends(require(Role.admin))):
    """E-Depo'dan indirilen XML/CSV dışa aktarımını yükler (feed URL'si yoksa)."""
    ch = db.get(Channel, cid)
    if ch is None or ch.kind != ChannelKind.source:
        raise HTTPException(400, "Yalnızca kaynak kanala feed yüklenebilir")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".xml", ".csv"):
        raise HTTPException(422, "Yalnızca .xml veya .csv dosyası")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dest = UPLOAD_DIR / f"{ch.code}_feed{suffix}"
    data = await file.read(50 * 1024 * 1024 + 1)
    if len(data) > 50 * 1024 * 1024:
        raise HTTPException(413, "Dosya 50 MB'tan büyük")
    dest.write_bytes(data)
    cfg = dict(ch.config or {})
    cfg["feed_path"] = str(dest)
    if suffix == ".csv" and cfg.get("preset", "").endswith("xml"):
        cfg["preset"] = "flat_csv"
    ch.config = cfg
    audit(db, user, "feed_upload", "channel", ch.id, filename=file.filename, size=len(data))
    db.commit()
    return {"ok": True, "path": dest.name, "size": len(data)}


# ------------------------------------------------------------------ senkronizasyon
class RunIn(BaseModel):
    job: str = Field(pattern="^(catalog|listings|orders|health)$")


@router.post("/sync/run")
def run_job(body: RunIn, bg: BackgroundTasks, user: User = Depends(require(Role.operator)), db: Session = Depends(get_db)):
    fn = {"catalog": jobs.catalog_job, "listings": jobs.listings_job, "orders": jobs.orders_job,
          "health": jobs.health_job}[body.job]
    audit(db, user, "sync_run", "job", body.job)
    db.commit()
    bg.add_task(fn)
    return {"started": body.job}


@router.get("/sync/runs")
def sync_runs(job: str = "", limit: int = 100, db: Session = Depends(get_db), _: User = Depends(current_user)):
    q = db.query(SyncRun).options(selectinload(SyncRun.channel))
    if job:
        q = q.filter(SyncRun.job == job)
    return [{"id": r.id, "job": r.job, "channel": r.channel.name if r.channel else "", "status": r.status,
             "stats": r.stats, "error": r.error, "started_at": r.started_at, "finished_at": r.finished_at}
            for r in q.order_by(SyncRun.id.desc()).limit(min(limit, 500))]


# ------------------------------------------------------------------ uyarılar
@router.get("/alerts")
def list_alerts(resolved: bool = False, level: str = "", category: str = "", limit: int = 200,
                db: Session = Depends(get_db), _: User = Depends(current_user)):
    q = db.query(Alert)
    q = q.filter(Alert.resolved_at.is_not(None)) if resolved else q.filter(Alert.resolved_at.is_(None))
    if level:
        q = q.filter(Alert.level == AlertLevel(level))
    if category:
        q = q.filter(Alert.category == category)
    return [{"id": a.id, "level": a.level.value, "category": a.category, "message": a.message, "context": a.context,
             "occurrences": a.occurrences, "created_at": a.created_at, "last_seen_at": a.last_seen_at,
             "resolved_at": a.resolved_at} for a in q.order_by(Alert.last_seen_at.desc()).limit(min(limit, 1000))]


@router.post("/alerts/{aid}/resolve")
def resolve_alert(aid: int, db: Session = Depends(get_db), user: User = Depends(require(Role.operator))):
    a = db.get(Alert, aid)
    if a is None:
        raise HTTPException(404, "Uyarı yok")
    a.resolved_at = utcnow()
    audit(db, user, "alert_resolve", "alert", aid)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ kâr analizi
@router.get("/analytics")
def analytics(days: int = 30, db: Session = Depends(get_db), _: User = Depends(current_user)):
    days = max(1, min(days, 365))
    start = _today_start() - timedelta(days=days - 1)
    orders = db.query(Order).options(selectinload(Order.items), selectinload(Order.channel)).filter(
        Order.ordered_at >= start).all()
    cache: dict = {}
    daily: dict[str, dict] = {}
    for i in range(days):
        d = (start + timedelta(days=i)).date().isoformat()
        daily[d] = {"date": d, "orders": 0, "revenue": Decimal("0"), "profit": Decimal("0")}
    by_channel: dict[str, dict] = {}
    products: dict[str, dict] = {}
    cancelled = 0
    for o in orders:
        if o.status in CLOSED:
            cancelled += 1
            continue
        profit = _order_profit(db, o, cache)
        d = o.ordered_at.astimezone(TZ).date().isoformat()
        if d in daily:
            daily[d]["orders"] += 1
            daily[d]["revenue"] += o.total_amount
            daily[d]["profit"] += profit
        c = by_channel.setdefault(o.channel.name, {"channel": o.channel.name, "orders": 0, "revenue": Decimal("0"),
                                                    "commission": Decimal("0"), "profit": Decimal("0")})
        c["orders"] += 1
        c["revenue"] += o.total_amount
        c["commission"] += o.commission_amount
        c["profit"] += profit
        total_units = sum(i.quantity for i in o.items) or 1
        for it in o.items:
            pr = products.setdefault(it.product_name or it.sku, {"name": it.product_name or it.sku, "units": 0,
                                                                  "revenue": Decimal("0"), "profit": Decimal("0")})
            pr["units"] += it.quantity
            pr["revenue"] += it.unit_price * it.quantity
            pr["profit"] += profit * it.quantity / total_units
    revenue = sum((c["revenue"] for c in by_channel.values()), Decimal("0"))
    profit = sum((c["profit"] for c in by_channel.values()), Decimal("0"))
    return {
        "days": days, "revenue": revenue, "profit": profit,
        "margin_percent": (profit / revenue * 100).quantize(Decimal("0.1")) if revenue else Decimal("0"),
        "orders": sum(c["orders"] for c in by_channel.values()), "cancelled_or_returned": cancelled,
        "daily": list(daily.values()), "by_channel": list(by_channel.values()),
        "top_products": sorted(products.values(), key=lambda p: p["profit"], reverse=True)[:10],
        "note": "Kâr tahminidir: komisyon, kargo, alış ve fiyat kuralındaki ek maliyetler düşülmüştür.",
    }


# ------------------------------------------------------------------ ayarlar
@router.get("/settings")
def get_settings_api(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return {"values": all_settings(db), "defaults": DEFAULTS}


@router.put("/settings")
def put_settings(body: dict, db: Session = Depends(get_db), user: User = Depends(require(Role.admin))):
    for k, v in body.items():
        if k not in DEFAULTS:
            raise HTTPException(422, f"Bilinmeyen ayar: {k}")
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
            raise HTTPException(422, f"{k} sıfır veya pozitif bir sayı olmalı")
        set_setting(db, k, v)
    audit(db, user, "settings_update", "settings", "", **body)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ test ortamı
class SandboxOrderIn(BaseModel):
    external_id: str
    sku: str
    quantity: int = Field(default=1, ge=1)
    unit_price: Decimal


@router.post("/sandbox/orders")
def sandbox_order(body: SandboxOrderIn, db: Session = Depends(get_db), user: User = Depends(require(Role.operator))):
    """Yalnızca test: Sandbox kanalına sahte sipariş kuyruklar (gerçek kanal etkilenmez)."""
    ch = db.query(Channel).filter_by(code="sandbox", is_active=True).one_or_none()
    if ch is None:
        raise HTTPException(400, "Sandbox kanalı aktif değil")
    enqueue_sandbox_order(db, "sandbox", {"external_id": body.external_id, "items": [
        {"sku": body.sku, "quantity": body.quantity, "unit_price": str(body.unit_price)}]})
    audit(db, user, "sandbox_order", "order", body.external_id)
    db.commit()
    return {"queued": True}
