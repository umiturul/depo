"""Zamanlanmış işler. Celery görevleri ve panelin "şimdi çalıştır" düğmesi bunları çağırır.

Aynı işin üst üste binmesini PostgreSQL advisory lock engeller (birden çok worker olsa bile).
"""
from __future__ import annotations

import logging
import zlib
from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db import session_scope
from ..models import AlertLevel, Channel, ChannelKind, Listing, ListingStatus, ManualTask, TaskStatus, utcnow
from .alerts import raise_alert, resolve_alerts, send_pending_notifications
from .catalog_sync import run_catalog_sync
from .listing_sync import run_listing_sync
from .orders import poll_orders
from .settings_store import get_setting

log = logging.getLogger(__name__)


@contextmanager
def job_lock(db: Session, name: str):
    if db.bind.dialect.name != "postgresql":
        yield True
        return
    key = zlib.crc32(name.encode())
    got = db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": key}).scalar()
    try:
        yield bool(got)
    finally:
        if got:
            db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
            db.commit()


def catalog_job() -> dict:
    out = {}
    with session_scope() as db, job_lock(db, "catalog") as ok:
        if not ok:
            return {"skipped": "zaten çalışıyor"}
        for ch in db.query(Channel).filter(Channel.kind == ChannelKind.source, Channel.is_active.is_(True)).all():
            out[ch.code] = run_catalog_sync(db, ch).status
    # katalogdan sonra kanallara yay
    out["listings"] = listings_job()
    return out


def listings_job() -> dict:
    out = {}
    with session_scope() as db, job_lock(db, "listings") as ok:
        if not ok:
            return {"skipped": "zaten çalışıyor"}
        for ch in db.query(Channel).filter(Channel.kind == ChannelKind.sales, Channel.is_active.is_(True)).all():
            try:
                out[ch.code] = run_listing_sync(db, ch).stats
            except Exception as e:  # bir kanal hatası diğerlerini durdurmasın
                db.rollback()
                log.exception("listing sync hatası")
                raise_alert(db, AlertLevel.error, "sync_error", f"{ch.name} senkronizasyonu başarısız: {e}",
                            dedupe_key=f"listing_job:{ch.id}")
                out[ch.code] = {"error": str(e)}
    return out


def orders_job() -> dict:
    out = {}
    with session_scope() as db, job_lock(db, "orders") as ok:
        if not ok:
            return {"skipped": "zaten çalışıyor"}
        for ch in db.query(Channel).filter(Channel.kind == ChannelKind.sales, Channel.is_active.is_(True)).all():
            out[ch.code] = poll_orders(db, ch).status
    return out


def health_job() -> dict:
    """Uyuşmazlık ve bekleyen manuel işlem kontrolü + bildirim gönderimi."""
    with session_scope() as db:
        sla = int(get_setting(db, "manual_task_sla_minutes"))
        limit = utcnow() - timedelta(minutes=sla)
        overdue = (
            db.query(ManualTask)
            .filter(ManualTask.status == TaskStatus.open, ManualTask.created_at < limit, ManualTask.priority <= 2)
            .count()
        )
        if overdue:
            raise_alert(db, AlertLevel.warning, "manual_action",
                        f"{overdue} acil manuel işlem {sla} dakikadan uzun süredir bekliyor (fazla satış riski).",
                        dedupe_key="manual_overdue", count=overdue)
        else:
            resolve_alerts(db, "manual_overdue")
        oversell_risk = (
            db.query(Listing)
            .filter(Listing.status == ListingStatus.active, Listing.desired_stock == 0)
            .count()
        )
        if oversell_risk:
            raise_alert(db, AlertLevel.error, "stock_mismatch",
                        f"{oversell_risk} ilan stoğu bittiği halde kanalda satışta görünüyor.",
                        dedupe_key="oversell_risk", count=oversell_risk)
        else:
            resolve_alerts(db, "oversell_risk")
        db.flush()
        sent = send_pending_notifications(db)
    return {"overdue": overdue, "oversell_risk": oversell_risk, "notifications": sent}
