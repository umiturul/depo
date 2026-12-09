"""API'si olmayan satış kanalları için "yarı otomatik" bağlayıcı (Dolap).

Araştırma sonucu: Dolap'ın satıcılara açık, belgelenmiş resmi bir API'si bulunamadı
(bkz. docs/FIZIBILITE_RAPORU.md). Gizli/iç API kullanmak, tarayıcı otomasyonu (bot)
veya şifreyle üçüncü taraf sisteme giriş yapmak Dolap kurallarına aykırı olabilir ve
hesabın kapatılma riskini doğurur. Bu nedenle bu bağlayıcı Dolap'a HİÇBİR istek atmaz.

Bunun yerine her ilan için "Dolap'ta yapılması gereken" tek bir güncel görev üretir:
hazır başlık, açıklama, fotoğraflar, beden/renk, fiyat ve stok. Kullanıcı işlemi
Dolap uygulamasında yapıp panelde "Yapıldı" dediğinde ilanın kanal durumu güncellenir.
Resmi bir API erişimi alınırsa yalnızca bu sınıfın yerine API bağlayıcısı yazılır.
"""
from __future__ import annotations

from ..models import Listing, ManualTask, TaskStatus
from .base import ApplyResult, ListingTarget, SalesConnector

ACTION_LABELS = {
    "publish": "İlanı yayınla",
    "pause": "Satışa kapat (stok yok)",
    "resume": "Satışa yeniden aç",
    "price": "Fiyatı güncelle",
    "stock": "Stok adedini güncelle",
    "content": "Başlık/açıklamayı güncelle",
}


def task_priority(changes: set[str], listing: Listing, target: ListingTarget) -> int:
    if "pause" in changes:
        return 1  # fazla satışı önlemek için en acil
    if "price" in changes and listing.published_price and target.price and target.price > listing.published_price:
        return 2  # maliyet artmış olabilir: eski fiyat zarar ettirebilir
    if "stock" in changes and listing.published_stock and target.stock < listing.published_stock:
        return 2
    if "price" in changes or "stock" in changes or "resume" in changes:
        return 3
    if "publish" in changes:
        return 5
    return 6


class ManualSalesConnector(SalesConnector):
    capabilities = frozenset()
    description = (
        "Resmi API yok. Sistem işlemleri hazırlar ve önceliklendirir; uygulama kullanıcı "
        "tarafından Dolap'ta yapılır ve panelden onaylanır. Dolap'a otomatik istek gönderilmez."
    )

    def apply(self, listing: Listing, target: ListingTarget, changes: set[str]) -> ApplyResult:
        key = f"listing:{listing.id}"
        payload = {
            "changes": sorted(changes),
            "active": target.active,
            "price": str(target.price) if target.price is not None else None,
            "stock": target.stock,
            "title": target.title,
            "description": target.description,
            "images": target.images,
            "content_hash": target.content_hash,
            "attributes": target.attributes,
            "external_id": listing.external_id,
        }
        main = next(
            (c for c in ("pause", "publish", "resume", "price", "stock", "content") if c in changes), "content"
        )
        detail = ", ".join(ACTION_LABELS[c] for c in sorted(changes, key=list(ACTION_LABELS).index))
        title = f"{listing.channel.name}: {detail} — {target.title}"
        task = (
            self.db.query(ManualTask)
            .filter(ManualTask.dedupe_key == key, ManualTask.status == TaskStatus.open)
            .one_or_none()
        )
        if task is None:
            task = ManualTask(channel_id=listing.channel_id, listing_id=listing.id, dedupe_key=key)
            self.db.add(task)
        task.action = main
        task.title = title[:500]
        task.payload = payload
        task.priority = task_priority(changes, listing, target)
        return ApplyResult(ok=True, deferred=True)
