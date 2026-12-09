"""TEST ORTAMI kanalı. Gerçek bir pazaryerine bağlanmaz.

Uçtan uca akışı (otomatik yayın, stok/fiyat itme, sipariş çekme) bir API'li kanal
varmış gibi sınamak içindir. Panelde ve raporlarda açıkça "Sandbox (simülasyon)"
olarak etiketlenir. Siparişler `settings` tablosundaki kuyruktan okunur.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from ..models import Listing, Setting
from .base import ApplyResult, ExternalOrder, ExternalOrderItem, ListingTarget, SalesConnector


def _queue_key(code: str) -> str:
    return f"sandbox_orders:{code}"


class SandboxSalesConnector(SalesConnector):
    capabilities = frozenset({"publish", "price", "stock", "content", "pause", "resume", "orders"})
    description = "Simülasyon kanalı: hiçbir gerçek pazaryerine bağlanmaz, yalnızca test içindir."

    def apply(self, listing: Listing, target: ListingTarget, changes: set[str]) -> ApplyResult:
        if (self.channel.config or {}).get("fail_next"):
            cfg = dict(self.channel.config)
            cfg.pop("fail_next")
            self.channel.config = cfg
            return ApplyResult(ok=False, error="Sandbox: yapay hata", retryable=True)
        ext = listing.external_id or f"SBX-{listing.id}"
        return ApplyResult(ok=True, external_id=ext)

    def fetch_orders(self, since: datetime | None) -> list[ExternalOrder]:
        row = self.db.get(Setting, _queue_key(self.channel.code))
        if row is None or not row.value:
            return []
        out = []
        for o in row.value:
            out.append(
                ExternalOrder(
                    external_id=o["external_id"],
                    status=o.get("status", "new"),
                    customer_name=o.get("customer_name", "Test Müşteri"),
                    items=[
                        ExternalOrderItem(
                            sku=i.get("sku", ""),
                            barcode=i.get("barcode", ""),
                            quantity=int(i.get("quantity", 1)),
                            unit_price=Decimal(str(i.get("unit_price", "0"))),
                        )
                        for i in o["items"]
                    ],
                    raw=o,
                )
            )
        row.value = []
        return out

    def test_connection(self) -> str:
        return "Sandbox kanalı hazır (simülasyon)"


def enqueue_sandbox_order(db, channel_code: str, order: dict) -> None:
    row = db.get(Setting, _queue_key(channel_code))
    if row is None:
        row = Setting(key=_queue_key(channel_code), value=[])
        db.add(row)
    row.value = [*(row.value or []), order]
