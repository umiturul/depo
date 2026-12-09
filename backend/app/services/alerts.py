"""Uyarı üretimi ve bildirim gönderimi."""
from __future__ import annotations

import logging

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Alert, AlertLevel, utcnow

log = logging.getLogger(__name__)


def raise_alert(
    db: Session, level: AlertLevel, category: str, message: str, dedupe_key: str = "", **context
) -> Alert:
    """Aynı dedupe_key ile çözülmemiş uyarı varsa yeniden oluşturmaz, sayacı artırır."""
    if dedupe_key:
        existing = (
            db.query(Alert)
            .filter(Alert.dedupe_key == dedupe_key, Alert.resolved_at.is_(None))
            .one_or_none()
        )
        if existing:
            existing.occurrences += 1
            existing.last_seen_at = utcnow()
            existing.message = message
            existing.context = context
            return existing
    a = Alert(level=level, category=category, message=message, dedupe_key=dedupe_key, context=context)
    db.add(a)
    return a


def resolve_alerts(db: Session, dedupe_key: str) -> None:
    for a in db.query(Alert).filter(Alert.dedupe_key == dedupe_key, Alert.resolved_at.is_(None)):
        a.resolved_at = utcnow()


def send_pending_notifications(db: Session) -> int:
    """error/critical seviyesindeki bildirilmemiş uyarıları Telegram/Webhook'a gönderir."""
    s = get_settings()
    if not (s.telegram_bot_token and s.telegram_chat_id) and not s.notify_webhook_url:
        return 0
    pending = (
        db.query(Alert)
        .filter(
            Alert.notified.is_(False),
            Alert.resolved_at.is_(None),
            Alert.level.in_([AlertLevel.error, AlertLevel.critical, AlertLevel.warning]),
        )
        .order_by(Alert.created_at)
        .limit(20)
        .all()
    )
    sent = 0
    for a in pending:
        text = f"[{a.level.value.upper()}] {a.category}: {a.message}"
        try:
            if s.telegram_bot_token and s.telegram_chat_id:
                httpx.post(
                    f"https://api.telegram.org/bot{s.telegram_bot_token}/sendMessage",
                    json={"chat_id": s.telegram_chat_id, "text": text},
                    timeout=10,
                ).raise_for_status()
            if s.notify_webhook_url:
                httpx.post(
                    s.notify_webhook_url,
                    json={"level": a.level.value, "category": a.category, "message": a.message},
                    timeout=10,
                ).raise_for_status()
            a.notified = True
            sent += 1
        except httpx.HTTPError as e:
            log.warning("Bildirim gönderilemedi: %s", e)
            break
    return sent
