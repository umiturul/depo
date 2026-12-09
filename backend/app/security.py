"""Güvenlik: erişim bilgisi şifreleme, parola hash, JWT ve rol kontrolü."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request, status
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import AuditLog, Credential, Role, User

ROLE_ORDER = {Role.viewer: 0, Role.operator: 1, Role.admin: 2}
COOKIE_NAME = "entegre_session"


# ---------------------------------------------------------------- şifreleme
class CredentialVault:
    """Erişim bilgilerini Fernet (AES-128-CBC + HMAC) ile şifreler.

    Ana anahtar yalnızca ortam değişkeninde (APP_MASTER_KEY) durur, veritabanında asla.
    """

    def __init__(self, key: str | None = None):
        key = key if key is not None else get_settings().master_key
        if not key:
            raise RuntimeError(
                "APP_MASTER_KEY tanımlı değil. Erişim bilgileri şifrelenemez. "
                ".env dosyasına bir Fernet anahtarı ekleyin."
            )
        self._f = Fernet(key.encode())

    def encrypt(self, value: str) -> str:
        return self._f.encrypt(value.encode()).decode()

    def decrypt(self, token: str) -> str:
        try:
            return self._f.decrypt(token.encode()).decode()
        except InvalidToken as e:  # anahtar değişmiş veya veri bozuk
            raise RuntimeError("Erişim bilgisi çözülemedi (anahtar uyuşmuyor).") from e


def set_credential(db: Session, channel_id: int, key: str, value: str) -> None:
    vault = CredentialVault()
    cred = db.query(Credential).filter_by(channel_id=channel_id, key=key).one_or_none()
    if cred is None:
        cred = Credential(channel_id=channel_id, key=key, encrypted_value=vault.encrypt(value))
        db.add(cred)
    else:
        cred.encrypted_value = vault.encrypt(value)


def get_credential(db: Session, channel_id: int, key: str) -> str | None:
    cred = db.query(Credential).filter_by(channel_id=channel_id, key=key).one_or_none()
    if cred is None:
        return None
    return CredentialVault().decrypt(cred.encrypted_value)


def mask(value: str) -> str:
    if len(value) <= 8:
        return "•" * len(value)
    return value[:4] + "•" * 6 + value[-2:]


# ---------------------------------------------------------------- parola
def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode()[:72], hashed.encode())
    except ValueError:
        return False


# ---------------------------------------------------------------- JWT
def create_token(user: User) -> str:
    s = get_settings()
    exp = datetime.now(timezone.utc) + timedelta(minutes=s.jwt_expire_minutes)
    return jwt.encode({"sub": str(user.id), "role": user.role.value, "exp": exp}, s.jwt_secret, algorithm="HS256")


def _token_from_request(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:]
    return request.cookies.get(COOKIE_NAME)


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _token_from_request(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Oturum açılmamış")
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    except JWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Oturum geçersiz veya süresi dolmuş")
    user = db.get(User, int(payload["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Kullanıcı bulunamadı")
    return user


def require(role: Role):
    def dep(user: User = Depends(current_user)) -> User:
        if ROLE_ORDER[user.role] < ROLE_ORDER[role]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu işlem için yetkiniz yok")
        return user

    return dep


def audit(db: Session, user: User | None, action: str, entity: str = "", entity_id="", **details) -> None:
    db.add(
        AuditLog(
            user_id=user.id if user else None,
            action=action,
            entity=entity,
            entity_id=str(entity_id),
            details=details,
        )
    )
