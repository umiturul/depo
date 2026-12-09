"""İlk kurulum: tablolar, varsayılan kanallar, fiyat kuralları ve yönetici kullanıcı."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from .db import init_db, session_scope
from .models import Channel, ChannelKind, IntegrationMode, PricingRule, Role, User
from .security import hash_password

DEFAULT_CHANNELS = [
    dict(code="e_depo", name="Moda Yakamoz E-Depo", kind=ChannelKind.source, connector="feed",
         mode=IntegrationMode.feed, config={"preset": "nested_tr"}),
    dict(code="dolap", name="Dolap", kind=ChannelKind.sales, connector="manual",
         mode=IntegrationMode.manual, auto_publish=False,
         config={"title_max_length": 60, "max_listed_stock": None, "stock_buffer": 0}),
    dict(code="sandbox", name="Sandbox (simülasyon)", kind=ChannelKind.sales, connector="sandbox",
         mode=IntegrationMode.sandbox, is_active=False, auto_publish=True, config={}),
]


def seed(db: Session) -> None:
    for c in DEFAULT_CHANNELS:
        if db.query(Channel).filter_by(code=c["code"]).one_or_none() is None:
            db.add(Channel(**c))
    db.flush()
    if db.query(PricingRule).filter(PricingRule.channel_id.is_(None)).one_or_none() is None:
        db.add(PricingRule(channel_id=None, margin_percent=Decimal("30")))
    dolap = db.query(Channel).filter_by(code="dolap").one()
    if db.query(PricingRule).filter_by(channel_id=dolap.id).one_or_none() is None:
        # Dolap komisyon ve kargo bedelleri DEĞİŞKENDİR; panelden güncel değerlerle doğrulayın.
        db.add(PricingRule(channel_id=dolap.id, margin_percent=Decimal("30"), commission_percent=Decimal("0"),
                           shipping_cost=Decimal("0"), rounding="x9.90"))


def create_admin(db: Session, email: str, password: str) -> User:
    u = db.query(User).filter_by(email=email).one_or_none()
    if u is None:
        u = User(email=email, full_name="Yönetici", password_hash=hash_password(password), role=Role.admin)
        db.add(u)
    return u


def main():
    import argparse
    import getpass

    ap = argparse.ArgumentParser(description="Veritabanını hazırla ve yönetici oluştur")
    ap.add_argument("--admin-email")
    args = ap.parse_args()
    init_db()
    with session_scope() as db:
        seed(db)
        if args.admin_email:
            pw = getpass.getpass("Yönetici parolası: ")
            if len(pw) < 10:
                raise SystemExit("Parola en az 10 karakter olmalı")
            create_admin(db, args.admin_email, pw)
    print("Kurulum tamam.")


if __name__ == "__main__":
    main()
