"""Veri modeli.

Temel fikir: Merkezi bir ürün/stok defteri tutulur. Kaynak kanal (Moda Yakamoz E-Depo)
ürünleri ve ham stoğu besler; satış kanallarına (Dolap, ileride Trendyol vb.) her
varyant için bir `Listing` açılır. Satış kanalına giden stok ve fiyat bu defterden
hesaplanır; böylece tüm kanallar aynı rezervasyon kayıtlarını görür.
"""
from __future__ import annotations

import enum
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


Money = Numeric(12, 2)


class Role(str, enum.Enum):
    admin = "admin"  # her şey + kullanıcı/ayar yönetimi
    operator = "operator"  # ürün, fiyat, sipariş, manuel işlemler
    viewer = "viewer"  # yalnızca okuma


class ChannelKind(str, enum.Enum):
    source = "source"  # ürün/stok kaynağı (E-Depo)
    sales = "sales"  # satış kanalı (Dolap, Trendyol...)


class IntegrationMode(str, enum.Enum):
    api = "api"  # resmi API ile tam otomatik
    feed = "feed"  # XML/CSV feed okuma
    manual = "manual"  # API yok: sistem işlemi hazırlar, kullanıcı panelden onaylar
    sandbox = "sandbox"  # test ortamı simülasyonu (gerçek kanal DEĞİL)


class ListingStatus(str, enum.Enum):
    draft = "draft"
    pending_publish = "pending_publish"
    active = "active"
    paused = "paused"  # stok 0 veya manuel durdurma
    blocked = "blocked"  # zararına fiyat vb. nedeniyle yayına engel
    error = "error"
    removed = "removed"


class OrderStatus(str, enum.Enum):
    new = "new"
    reserved = "reserved"
    forwarded = "forwarded"  # tedarikçiye (E-Depo) iletildi
    shipped = "shipped"
    delivered = "delivered"
    cancelled = "cancelled"
    returned = "returned"


class ReservationStatus(str, enum.Enum):
    active = "active"
    consumed = "consumed"  # kaynak stoğa yansıdı, artık düşülmez
    released = "released"  # iptal/iade ile serbest bırakıldı


class TaskStatus(str, enum.Enum):
    open = "open"
    done = "done"
    dismissed = "dismissed"
    superseded = "superseded"


class AlertLevel(str, enum.Enum):
    info = "info"
    warning = "warning"
    error = "error"
    critical = "critical"


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    full_name: Mapped[str] = mapped_column(String(255), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False), default=Role.viewer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Channel(Base):
    __tablename__ = "channels"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[ChannelKind] = mapped_column(Enum(ChannelKind, native_enum=False))
    connector: Mapped[str] = mapped_column(String(50))  # registry anahtarı
    mode: Mapped[IntegrationMode] = mapped_column(Enum(IntegrationMode, native_enum=False))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    auto_publish: Mapped[bool] = mapped_column(Boolean, default=False)
    # Kanal ayarları (gizli olmayan): başlık uzunluğu, stok tamponu, eşleme ön ayarı...
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    credentials: Mapped[list[Credential]] = relationship(back_populates="channel", cascade="all, delete-orphan")


class Credential(Base):
    """Şifreli erişim bilgisi. Değer yalnızca Fernet ile şifrelenmiş halde saklanır."""

    __tablename__ = "credentials"
    __table_args__ = (UniqueConstraint("channel_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(100))
    encrypted_value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    channel: Mapped[Channel] = relationship(back_populates="credentials")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("source_channel_id", "source_ref"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source_channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"))
    source_ref: Mapped[str] = mapped_column(String(100))  # model/ürün kartı kodu
    name: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    brand: Mapped[str] = mapped_column(String(200), default="")
    category: Mapped[str] = mapped_column(String(500), default="")
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # kaynakta hâlâ var mı
    excluded: Mapped[bool] = mapped_column(Boolean, default=False)  # kullanıcı satışa kapattı
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    variants: Mapped[list[Variant]] = relationship(back_populates="product", cascade="all, delete-orphan")
    images: Mapped[list[ProductImage]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="ProductImage.position"
    )


class Variant(Base):
    __tablename__ = "variants"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    sku: Mapped[str] = mapped_column(String(100), unique=True)
    barcode: Mapped[str] = mapped_column(String(100), default="", index=True)
    size: Mapped[str] = mapped_column(String(50), default="")
    color: Mapped[str] = mapped_column(String(100), default="")
    source_stock: Mapped[int] = mapped_column(Integer, default=0)  # kaynaktan gelen ham stok
    cost_price: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))  # E-Depo alış fiyatı
    list_price: Mapped[Decimal | None] = mapped_column(Money)  # kaynaktaki perakende fiyat
    manual_price: Mapped[Decimal | None] = mapped_column(Money)  # kullanıcının elle sabitlediği fiyat
    min_price: Mapped[Decimal | None] = mapped_column(Money)  # varyant bazlı taban fiyat
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    stock_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    product: Mapped[Product] = relationship(back_populates="variants")
    listings: Mapped[list[Listing]] = relationship(back_populates="variant")


class ProductImage(Base):
    __tablename__ = "product_images"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(1000))
    position: Mapped[int] = mapped_column(Integer, default=0)

    product: Mapped[Product] = relationship(back_populates="images")


class PricingRule(Base):
    """Kanal bazlı fiyat kuralı. channel_id boşsa genel varsayılandır.

    Formül (services/pricing.py):
        fiyat = (alış * (1 + marj%) + sabit_ücret + kargo + paketleme + ek_maliyet)
                / (1 - komisyon% - vergi_payı%)
    """

    __tablename__ = "pricing_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id"), unique=True)
    margin_percent: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("30"))
    min_profit_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("0"))
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("0"))
    fixed_fee: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    shipping_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    packaging_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    extra_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    min_price: Mapped[Decimal | None] = mapped_column(Money)
    rounding: Mapped[str] = mapped_column(String(20), default="x9.90")  # none | integer | x9.90 | x9.99
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Listing(Base):
    """Bir varyantın bir satış kanalındaki ilanı. (kanal, varyant) benzersizdir:
    aynı ürün aynı kanalda iki kez yayınlanamaz."""

    __tablename__ = "listings"
    __table_args__ = (
        UniqueConstraint("channel_id", "variant_id", name="uq_listing_channel_variant"),
        Index("ix_listing_channel_status", "channel_id", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"))
    status: Mapped[ListingStatus] = mapped_column(
        Enum(ListingStatus, native_enum=False), default=ListingStatus.draft
    )
    external_id: Mapped[str | None] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(500), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    # Hedeflenen (sistemin hesapladığı) ve kanala yansıtıldığı doğrulanan değerler
    desired_price: Mapped[Decimal | None] = mapped_column(Money)
    desired_stock: Mapped[int] = mapped_column(Integer, default=0)
    published_price: Mapped[Decimal | None] = mapped_column(Money)
    published_stock: Mapped[int | None] = mapped_column(Integer)
    published_content_hash: Mapped[str] = mapped_column(String(64), default="")
    manual_hold: Mapped[bool] = mapped_column(Boolean, default=False)  # kullanıcı elle durdurdu
    pause_reason: Mapped[str] = mapped_column(String(50), default="")
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
    out_of_sync_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    channel: Mapped[Channel] = relationship()
    variant: Mapped[Variant] = relationship(back_populates="listings")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("channel_id", "external_id", name="uq_order_channel_ext"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"))
    external_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[OrderStatus] = mapped_column(Enum(OrderStatus, native_enum=False), default=OrderStatus.new)
    customer_name: Mapped[str] = mapped_column(String(255), default="")
    shipping_address: Mapped[str] = mapped_column(Text, default="")
    total_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    commission_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    shipping_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    cost_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    cargo_tracking: Mapped[str] = mapped_column(String(100), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    oversold: Mapped[bool] = mapped_column(Boolean, default=False)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    ordered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    channel: Mapped[Channel] = relationship()
    items: Mapped[list[OrderItem]] = relationship(back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    variant_id: Mapped[int | None] = mapped_column(ForeignKey("variants.id"))
    sku: Mapped[str] = mapped_column(String(100), default="")
    barcode: Mapped[str] = mapped_column(String(100), default="")
    product_name: Mapped[str] = mapped_column(String(500), default="")
    size: Mapped[str] = mapped_column(String(50), default="")
    color: Mapped[str] = mapped_column(String(100), default="")
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    unit_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))

    order: Mapped[Order] = relationship(back_populates="items")
    variant: Mapped[Variant | None] = relationship()


class StockReservation(Base):
    __tablename__ = "stock_reservations"
    __table_args__ = (Index("ix_resv_variant_status", "variant_id", "status"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"))
    order_item_id: Mapped[int] = mapped_column(ForeignKey("order_items.id", ondelete="CASCADE"), unique=True)
    quantity: Mapped[int] = mapped_column(Integer)
    status: Mapped[ReservationStatus] = mapped_column(
        Enum(ReservationStatus, native_enum=False), default=ReservationStatus.active
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ManualTask(Base):
    """API'si olmayan kanallar için kullanıcının yapması gereken işlem.

    Örnek: Dolap'ta X ilanını yayınla / fiyatını Y yap / satışa kapat.
    Aynı ilan + işlem türü için yalnızca bir açık görev bulunur (dedupe_key).
    """

    __tablename__ = "manual_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"))
    listing_id: Mapped[int | None] = mapped_column(ForeignKey("listings.id"))
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"))
    action: Mapped[str] = mapped_column(String(50))
    priority: Mapped[int] = mapped_column(Integer, default=5)  # 1 = en acil
    title: Mapped[str] = mapped_column(String(500))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[TaskStatus] = mapped_column(Enum(TaskStatus, native_enum=False), default=TaskStatus.open)
    dedupe_key: Mapped[str] = mapped_column(String(200), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    channel: Mapped[Channel] = relationship()
    listing: Mapped[Listing | None] = relationship()


class SyncRun(Base):
    __tablename__ = "sync_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    job: Mapped[str] = mapped_column(String(50))  # catalog | listings | orders
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id"))
    status: Mapped[str] = mapped_column(String(20), default="running")  # running|success|partial|failed
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    channel: Mapped[Channel | None] = relationship()


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[AlertLevel] = mapped_column(Enum(AlertLevel, native_enum=False))
    category: Mapped[str] = mapped_column(String(50))
    message: Mapped[str] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(200), default="", index=True)
    occurrences: Mapped[int] = mapped_column(Integer, default=1)
    notified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(50), default="")
    entity_id: Mapped[str] = mapped_column(String(50), default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
