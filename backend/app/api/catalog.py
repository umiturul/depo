"""Ürün, stok, fiyat ve ilan uçları."""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import (
    Channel,
    ChannelKind,
    Listing,
    ListingStatus,
    PricingRule,
    Product,
    Role,
    User,
    Variant,
)
from ..security import audit, current_user, require
from ..services.inventory import channel_stock, reserved_map, sellable
from ..services.listing_sync import price_for, pricing_rule_for
from ..services.pricing import PriceInputs, compute_price
from ..services.settings_store import all_settings

router = APIRouter(prefix="/api", tags=["catalog"])


def _listing_out(l: Listing) -> dict:
    return {
        "id": l.id, "channel_id": l.channel_id, "status": l.status.value, "external_id": l.external_id,
        "desired_price": l.desired_price, "desired_stock": l.desired_stock,
        "published_price": l.published_price, "published_stock": l.published_stock,
        "manual_hold": l.manual_hold, "pause_reason": l.pause_reason, "last_error": l.last_error,
        "out_of_sync_since": l.out_of_sync_since, "title": l.title,
    }


# ------------------------------------------------------------------ ürünler
@router.get("/products")
def list_products(
    q: str = "", status: str = "", page: int = 1, page_size: int = 50,
    db: Session = Depends(get_db), _: User = Depends(current_user),
):
    query = db.query(Product)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Product.name.ilike(like), Product.source_ref.ilike(like),
                                 Product.variants.any(or_(Variant.sku.ilike(like), Variant.barcode.ilike(like)))))
    if status == "active":
        query = query.filter(Product.is_active.is_(True), Product.excluded.is_(False))
    elif status == "inactive":
        query = query.filter(Product.is_active.is_(False))
    elif status == "excluded":
        query = query.filter(Product.excluded.is_(True))
    total = query.count()
    page_size = max(1, min(page_size, 200))
    items = (
        query.options(selectinload(Product.variants).selectinload(Variant.listings), selectinload(Product.images))
        .order_by(Product.updated_at.desc())
        .offset((max(page, 1) - 1) * page_size).limit(page_size).all()
    )
    out = []
    for p in items:
        out.append({
            "id": p.id, "source_ref": p.source_ref, "name": p.name, "brand": p.brand, "category": p.category,
            "is_active": p.is_active, "excluded": p.excluded, "image": p.images[0].url if p.images else None,
            "variant_count": len(p.variants), "total_stock": sum(v.source_stock for v in p.variants),
            "listings": {
                str(ch): sum(1 for v in p.variants for l in v.listings if l.channel_id == ch and l.status == ListingStatus.active)
                for ch in {l.channel_id for v in p.variants for l in v.listings}
            },
            "updated_at": p.updated_at,
        })
    return {"total": total, "page": page, "items": out}


@router.get("/products/{pid}")
def get_product(pid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    p = db.get(Product, pid)
    if p is None:
        raise HTTPException(404, "Ürün bulunamadı")
    res = reserved_map(db, [v.id for v in p.variants])
    return {
        "id": p.id, "source_ref": p.source_ref, "name": p.name, "description": p.description, "brand": p.brand,
        "category": p.category, "is_active": p.is_active, "excluded": p.excluded,
        "images": [i.url for i in p.images],
        "variants": [{
            "id": v.id, "sku": v.sku, "barcode": v.barcode, "size": v.size, "color": v.color,
            "source_stock": v.source_stock, "reserved": res.get(v.id, 0), "cost_price": v.cost_price,
            "list_price": v.list_price, "manual_price": v.manual_price, "min_price": v.min_price,
            "is_active": v.is_active, "listings": [_listing_out(l) for l in v.listings],
        } for v in sorted(p.variants, key=lambda v: (v.color, v.size))],
    }


class ProductPatch(BaseModel):
    excluded: bool | None = None


@router.patch("/products/{pid}")
def patch_product(pid: int, body: ProductPatch, db: Session = Depends(get_db),
                  user: User = Depends(require(Role.operator))):
    p = db.get(Product, pid)
    if p is None:
        raise HTTPException(404, "Ürün bulunamadı")
    if body.excluded is not None:
        p.excluded = body.excluded
    audit(db, user, "product_update", "product", p.id, **body.model_dump(exclude_none=True))
    db.commit()
    return {"ok": True}


class VariantPatch(BaseModel):
    manual_price: Decimal | None = Field(default=None, ge=0)
    min_price: Decimal | None = Field(default=None, ge=0)
    clear_manual_price: bool = False
    clear_min_price: bool = False


@router.patch("/variants/{vid}")
def patch_variant(vid: int, body: VariantPatch, db: Session = Depends(get_db),
                  user: User = Depends(require(Role.operator))):
    v = db.get(Variant, vid)
    if v is None:
        raise HTTPException(404, "Varyant bulunamadı")
    if body.clear_manual_price:
        v.manual_price = None
    elif body.manual_price is not None:
        v.manual_price = body.manual_price
    if body.clear_min_price:
        v.min_price = None
    elif body.min_price is not None:
        v.min_price = body.min_price
    audit(db, user, "variant_price", "variant", v.id, **body.model_dump(mode="json", exclude_none=True))
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ stok
@router.get("/stock")
def stock_overview(
    q: str = "", only_issues: bool = False, page: int = 1, page_size: int = 100,
    db: Session = Depends(get_db), _: User = Depends(current_user),
):
    st = all_settings(db)
    channels = db.query(Channel).filter(Channel.kind == ChannelKind.sales).all()
    query = db.query(Variant).join(Product).options(selectinload(Variant.listings), selectinload(Variant.product))
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Variant.sku.ilike(like), Variant.barcode.ilike(like), Product.name.ilike(like)))
    variants = query.order_by(Product.name, Variant.color, Variant.size).all()
    res = reserved_map(db, [v.id for v in variants])
    rows = []
    for v in variants:
        eligible = v.is_active and v.product.is_active and not v.product.excluded
        sell = sellable(v.source_stock if eligible else 0, res.get(v.id, 0), int(st["safety_buffer"]))
        per = {}
        issue = False
        for ch in channels:
            l = next((x for x in v.listings if x.channel_id == ch.id), None)
            expected = channel_stock(sell, ch.config or {}, int(st["low_stock_pause_threshold"]))
            mismatch = bool(l and l.status == ListingStatus.active and l.published_stock != expected)
            issue = issue or mismatch
            per[ch.code] = {"status": l.status.value if l else None, "published": l.published_stock if l else None,
                            "expected": expected, "mismatch": mismatch}
        if only_issues and not issue:
            continue
        rows.append({"variant_id": v.id, "product_id": v.product_id, "name": v.product.name, "sku": v.sku,
                     "barcode": v.barcode, "size": v.size, "color": v.color, "source_stock": v.source_stock,
                     "reserved": res.get(v.id, 0), "sellable": sell, "channels": per, "issue": issue,
                     "stock_updated_at": v.stock_updated_at})
    page_size = max(1, min(page_size, 500))
    start = (max(page, 1) - 1) * page_size
    return {"total": len(rows), "safety_buffer": st["safety_buffer"], "channels": [c.code for c in channels],
            "items": rows[start:start + page_size]}


# ------------------------------------------------------------------ fiyat
RULE_FIELDS = ["margin_percent", "min_profit_amount", "commission_percent", "tax_percent", "fixed_fee",
               "shipping_cost", "packaging_cost", "extra_cost", "min_price", "rounding"]


def _rule_out(r: PricingRule | None, channel: Channel | None) -> dict:
    d = {"channel_id": channel.id if channel else None, "channel": channel.name if channel else "Varsayılan",
         "exists": r is not None}
    for f in RULE_FIELDS:
        d[f] = getattr(r, f) if r else None
    return d


@router.get("/pricing/rules")
def pricing_rules(db: Session = Depends(get_db), _: User = Depends(current_user)):
    out = [_rule_out(db.query(PricingRule).filter(PricingRule.channel_id.is_(None)).one_or_none(), None)]
    for ch in db.query(Channel).filter(Channel.kind == ChannelKind.sales).order_by(Channel.id):
        out.append(_rule_out(db.query(PricingRule).filter_by(channel_id=ch.id).one_or_none(), ch))
    return out


class RuleIn(BaseModel):
    margin_percent: Decimal = Field(ge=0, le=1000)
    min_profit_amount: Decimal = Field(default=Decimal("0"), ge=0)
    commission_percent: Decimal = Field(default=Decimal("0"), ge=0, lt=100)
    tax_percent: Decimal = Field(default=Decimal("0"), ge=0, lt=100)
    fixed_fee: Decimal = Field(default=Decimal("0"), ge=0)
    shipping_cost: Decimal = Field(default=Decimal("0"), ge=0)
    packaging_cost: Decimal = Field(default=Decimal("0"), ge=0)
    extra_cost: Decimal = Field(default=Decimal("0"), ge=0)
    min_price: Decimal | None = Field(default=None, ge=0)
    rounding: str = Field(default="x9.90", pattern="^(none|integer|x9.90|x9.99)$")


@router.put("/pricing/rules/{channel_id}")
def put_rule(channel_id: str, body: RuleIn, db: Session = Depends(get_db),
             user: User = Depends(require(Role.operator))):
    cid = None if channel_id in ("default", "0") else int(channel_id)
    if body.commission_percent + body.tax_percent >= 100:
        raise HTTPException(422, "Komisyon + vergi %100'den küçük olmalı")
    r = db.query(PricingRule).filter(PricingRule.channel_id == cid if cid else PricingRule.channel_id.is_(None)).one_or_none()
    if r is None:
        r = PricingRule(channel_id=cid)
        db.add(r)
    for f in RULE_FIELDS:
        setattr(r, f, getattr(body, f))
    audit(db, user, "pricing_rule", "pricing_rule", cid or "default", **body.model_dump(mode="json"))
    db.commit()
    return {"ok": True}


class PreviewIn(BaseModel):
    cost: Decimal
    channel_id: int | None = None
    manual_price: Decimal | None = None
    rule: RuleIn | None = None


@router.post("/pricing/preview")
def pricing_preview(body: PreviewIn, db: Session = Depends(get_db), _: User = Depends(current_user)):
    pi = PriceInputs(**body.rule.model_dump()) if body.rule else PriceInputs.from_rule(pricing_rule_for(db, body.channel_id))
    r = compute_price(body.cost, pi, manual_price=body.manual_price)
    return r.__dict__


@router.get("/pricing/variants")
def priced_variants(channel_id: int, q: str = "", only_blocked: bool = False, page: int = 1, page_size: int = 100,
                    db: Session = Depends(get_db), _: User = Depends(current_user)):
    ch = db.get(Channel, channel_id)
    if ch is None:
        raise HTTPException(404, "Kanal yok")
    pi = PriceInputs.from_rule(pricing_rule_for(db, ch.id))
    query = db.query(Variant).join(Product).options(selectinload(Variant.product), selectinload(Variant.listings))
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Variant.sku.ilike(like), Product.name.ilike(like)))
    rows = []
    for v in query.order_by(Product.name, Variant.sku):
        r = price_for(db, ch, v, pi)
        if only_blocked and not r.blocked:
            continue
        l = next((x for x in v.listings if x.channel_id == ch.id), None)
        rows.append({"variant_id": v.id, "sku": v.sku, "name": v.product.name, "size": v.size, "color": v.color,
                     "cost_price": v.cost_price, "list_price": v.list_price, "manual_price": v.manual_price,
                     "min_price": v.min_price, "price": r.price, "breakeven": r.breakeven, "net_profit": r.net_profit,
                     "margin": r.margin_on_cost_percent, "blocked": r.blocked, "reason": r.reason, "source": r.source,
                     "published_price": l.published_price if l else None})
    page_size = max(1, min(page_size, 500))
    start = (max(page, 1) - 1) * page_size
    return {"total": len(rows), "items": rows[start:start + page_size]}


# ------------------------------------------------------------------ ilanlar
@router.get("/listings")
def list_listings(channel_id: int, status: str = "", q: str = "", page: int = 1, page_size: int = 100,
                  db: Session = Depends(get_db), _: User = Depends(current_user)):
    query = db.query(Listing).join(Variant).join(Product).filter(Listing.channel_id == channel_id)
    if status:
        query = query.filter(Listing.status == ListingStatus(status))
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Variant.sku.ilike(like), Product.name.ilike(like), Listing.external_id.ilike(like)))
    total = query.count()
    counts = dict(db.query(Listing.status, func.count()).filter(Listing.channel_id == channel_id).group_by(Listing.status))
    page_size = max(1, min(page_size, 500))
    items = query.options(selectinload(Listing.variant).selectinload(Variant.product)).order_by(Listing.updated_at.desc()) \
        .offset((max(page, 1) - 1) * page_size).limit(page_size).all()
    return {
        "total": total, "counts": {k.value: v for k, v in counts.items()},
        "items": [{**_listing_out(l), "sku": l.variant.sku, "size": l.variant.size, "color": l.variant.color,
                   "product_id": l.variant.product_id, "product_name": l.variant.product.name} for l in items],
    }


class PublishIn(BaseModel):
    listing_ids: list[int] = []
    all_drafts: bool = False


@router.post("/channels/{channel_id}/publish")
def approve_publish(channel_id: int, body: PublishIn, db: Session = Depends(get_db),
                    user: User = Depends(require(Role.operator))):
    """Taslak ilanları yayın kuyruğuna alır. Bir sonraki senkronizasyonda (API'li kanalda)
    yayınlanır veya (Dolap'ta) yayın görevi oluşturulur."""
    q = db.query(Listing).filter(Listing.channel_id == channel_id, Listing.status == ListingStatus.draft)
    if not body.all_drafts:
        q = q.filter(Listing.id.in_(body.listing_ids or [-1]))
    n = 0
    for l in q:
        l.status = ListingStatus.pending_publish
        n += 1
    audit(db, user, "listing_publish_approve", "channel", channel_id, count=n)
    db.commit()
    return {"queued": n}


class HoldIn(BaseModel):
    hold: bool


@router.post("/listings/{lid}/hold")
def hold_listing(lid: int, body: HoldIn, db: Session = Depends(get_db), user: User = Depends(require(Role.operator))):
    l = db.get(Listing, lid)
    if l is None:
        raise HTTPException(404, "İlan yok")
    l.manual_hold = body.hold
    audit(db, user, "listing_hold", "listing", lid, hold=body.hold)
    db.commit()
    return {"ok": True}
