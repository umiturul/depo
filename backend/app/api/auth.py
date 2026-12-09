from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from datetime import timedelta

from ..models import AuditLog, Role, User, utcnow
from ..security import COOKIE_NAME, audit, create_token, current_user, hash_password, require, verify_password

router = APIRouter(prefix="/api", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role.value, "is_active": u.is_active}


@router.post("/auth/login")
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    # Kaba kuvvet koruması: 15 dakikada 10 hatalı denemeden sonra geçici kilit
    since = utcnow() - timedelta(minutes=15)
    fails = (
        db.query(AuditLog)
        .filter(AuditLog.action == "login_failed", AuditLog.created_at > since,
                AuditLog.details["email"].as_string() == body.email)
        .count()
    )
    if fails >= 10:
        raise HTTPException(429, "Çok fazla hatalı deneme. 15 dakika sonra tekrar deneyin.")
    u = db.query(User).filter_by(email=body.email.strip().lower()).one_or_none()
    if u is None or not u.is_active or not verify_password(body.password, u.password_hash):
        audit(db, None, "login_failed", "user", "", email=body.email)
        db.commit()
        raise HTTPException(401, "E-posta veya parola hatalı")
    token = create_token(u)
    s = get_settings()
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, samesite="strict", secure=s.cookie_secure,
        max_age=s.jwt_expire_minutes * 60, path="/",
    )
    audit(db, u, "login", "user", u.id)
    db.commit()
    return {"user": user_out(u)}


@router.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


class UserIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = ""
    password: str = Field(min_length=10)
    role: Role = Role.viewer


class UserPatch(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=10)


@router.get("/users")
def list_users(db: Session = Depends(get_db), _: User = Depends(require(Role.admin))):
    return [user_out(u) for u in db.query(User).order_by(User.id)]


@router.post("/users")
def create_user(body: UserIn, db: Session = Depends(get_db), admin: User = Depends(require(Role.admin))):
    email = body.email.lower()
    if db.query(User).filter_by(email=email).one_or_none():
        raise HTTPException(409, "Bu e-posta zaten kayıtlı")
    u = User(email=email, full_name=body.full_name, password_hash=hash_password(body.password), role=body.role)
    db.add(u)
    db.flush()
    audit(db, admin, "user_create", "user", u.id, role=body.role.value)
    db.commit()
    return user_out(u)


@router.patch("/users/{uid}")
def patch_user(uid: int, body: UserPatch, db: Session = Depends(get_db), admin: User = Depends(require(Role.admin))):
    u = db.get(User, uid)
    if u is None:
        raise HTTPException(404, "Kullanıcı yok")
    if u.id == admin.id and (body.role not in (None, Role.admin) or body.is_active is False):
        raise HTTPException(400, "Kendi yönetici yetkinizi kaldıramazsınız")
    if body.role is not None:
        u.role = body.role
    if body.is_active is not None:
        u.is_active = body.is_active
    if body.password:
        u.password_hash = hash_password(body.password)
    audit(db, admin, "user_update", "user", u.id, **body.model_dump(exclude={"password"}, exclude_none=True, mode="json"))
    db.commit()
    return user_out(u)


@router.get("/audit")
def audit_log(limit: int = 200, db: Session = Depends(get_db), _: User = Depends(require(Role.admin))):
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000))
    return [
        {"id": a.id, "user_id": a.user_id, "action": a.action, "entity": a.entity, "entity_id": a.entity_id,
         "details": a.details, "created_at": a.created_at}
        for a in rows
    ]
