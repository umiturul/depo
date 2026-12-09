"""Bağlayıcı arayüzleri.

Her kaynak ve satış kanalı bu arayüzleri uygular. Yeni bir pazaryeri (Trendyol,
Hepsiburada, N11, kendi site) eklemek = yeni bir SalesConnector yazmak + registry'e eklemek.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from ..models import Channel, Listing


class ConnectorError(Exception):
    """Kanal tarafında oluşan, tekrar denenebilir hata."""

    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


class NotSupported(ConnectorError):
    def __init__(self, message: str):
        super().__init__(message, retryable=False)


# ------------------------------------------------------------------ kaynak
@dataclass
class SourceVariant:
    sku: str
    barcode: str = ""
    size: str = ""
    color: str = ""
    stock: int = 0
    cost_price: Decimal | None = None
    list_price: Decimal | None = None


@dataclass
class SourceProduct:
    ref: str
    name: str
    description: str = ""
    brand: str = ""
    category: str = ""
    images: list[str] = field(default_factory=list)
    attributes: dict = field(default_factory=dict)
    variants: list[SourceVariant] = field(default_factory=list)


class SourceConnector(ABC):
    def __init__(self, channel: Channel, db: Session):
        self.channel = channel
        self.db = db

    @abstractmethod
    def fetch_catalog(self) -> Iterable[SourceProduct]:
        """Kaynaktaki tüm aktif ürünleri döndürür."""

    def test_connection(self) -> str:
        n = sum(1 for _ in self.fetch_catalog())
        return f"{n} ürün okundu"


# ------------------------------------------------------------------ satış kanalı
@dataclass
class ListingTarget:
    """Bir ilanın kanalda olması gereken hali."""

    active: bool
    price: Decimal | None
    stock: int
    title: str
    description: str
    images: list[str]
    content_hash: str
    attributes: dict = field(default_factory=dict)  # beden, renk, barkod, kategori...


@dataclass
class ApplyResult:
    ok: bool
    deferred: bool = False  # manuel kanal: görev oluşturuldu, kullanıcı onayı bekleniyor
    external_id: str | None = None
    error: str = ""
    retryable: bool = True


@dataclass
class ExternalOrderItem:
    quantity: int
    unit_price: Decimal
    sku: str = ""
    barcode: str = ""
    listing_external_id: str = ""
    product_name: str = ""
    size: str = ""
    color: str = ""


@dataclass
class ExternalOrder:
    external_id: str
    status: str  # new | shipped | delivered | cancelled | returned
    items: list[ExternalOrderItem]
    ordered_at: datetime | None = None
    customer_name: str = ""
    shipping_address: str = ""
    total_amount: Decimal | None = None
    commission_amount: Decimal | None = None
    shipping_cost: Decimal | None = None
    cargo_tracking: str = ""
    raw: dict = field(default_factory=dict)


class SalesConnector(ABC):
    #: Bu bağlayıcının API üzerinden gerçekten yapabildiği işlemler.
    capabilities: frozenset[str] = frozenset()
    #: Kullanıcıya gösterilecek dürüst açıklama.
    description: str = ""

    def __init__(self, channel: Channel, db: Session):
        self.channel = channel
        self.db = db

    @abstractmethod
    def apply(self, listing: Listing, target: ListingTarget, changes: set[str]) -> ApplyResult:
        """`changes` ⊆ {publish, price, stock, content, pause, resume}"""

    def fetch_orders(self, since: datetime | None) -> list[ExternalOrder]:
        raise NotSupported(f"{self.channel.name}: sipariş okuma API'si yok")

    def test_connection(self) -> str:
        return "Bağlantı testi bu kanal için tanımlı değil"
