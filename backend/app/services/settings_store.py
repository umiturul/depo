"""Panelden değiştirilebilen sistem ayarları (DB'de saklanır)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Setting

DEFAULTS: dict = {
    # Kaynak stoğundan düşülen güvenlik payı. Moda Yakamoz stoğu diğer bayilerle ortak
    # olduğu için feed yenilenene kadar başkası satabilir; 1 adet pay önerilir.
    "safety_buffer": 1,
    # Bu adet ve altında ilan satışa kapatılır (0 = yalnızca stok bitince).
    "low_stock_pause_threshold": 0,
    # Bir senkronizasyonda ürün sayısı bu oranın üzerinde düşerse pasife alma yapılmaz
    # (bozuk/eksik feed tüm ilanları kapatmasın).
    "max_deactivation_ratio": 0.5,
    # Fiyat değişikliği bu eşikten küçükse kanala gönderilmez (gereksiz güncelleme önler).
    "price_change_min_amount": 1.0,
    # Manuel görev bu süreden (dk) uzun açık kalırsa uyuşmazlık uyarısı.
    "manual_task_sla_minutes": 120,
    # Hata sayısı bu eşiğe ulaşınca ilan hata durumuna geçer ve bildirim gönderilir.
    "max_listing_errors": 3,
}


def get_setting(db: Session, key: str):
    row = db.get(Setting, key)
    if row is None:
        return DEFAULTS.get(key)
    return row.value


def all_settings(db: Session) -> dict:
    out = dict(DEFAULTS)
    for row in db.query(Setting).filter(Setting.key.in_(list(DEFAULTS))):
        out[row.key] = row.value
    return out


def set_setting(db: Session, key: str, value) -> None:
    if key not in DEFAULTS:
        raise KeyError(key)
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value
