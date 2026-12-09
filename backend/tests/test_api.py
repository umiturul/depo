"""API testleri: kimlik doğrulama, roller, panel akışları."""
import pytest
from fastapi.testclient import TestClient

from app.bootstrap import create_admin
from app.main import app
from app.models import Channel, Role, User
from app.security import hash_password


@pytest.fixture()
def client(db, source):
    return TestClient(app)


def login(c, email="admin@test.local", pw="parola-1234567"):
    r = c.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return c


def test_requires_auth(client):
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/health").json() == {"status": "ok"}


def test_wrong_password_and_lockout(client):
    for _ in range(10):
        assert client.post("/api/auth/login", json={"email": "admin@test.local", "password": "x"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "admin@test.local", "password": "x"}).status_code == 429


def test_viewer_cannot_write(client, db):
    db.add(User(email="izleyici@test.local", password_hash=hash_password("parola-1234567"), role=Role.viewer))
    db.commit()
    login(client, "izleyici@test.local")
    assert client.get("/api/dashboard").status_code == 200
    assert client.put("/api/settings", json={"safety_buffer": 2}).status_code == 403
    assert client.post("/api/sync/run", json={"job": "catalog"}).status_code == 403


def test_full_panel_flow(client, db):
    login(client)
    # E-Depo bağlantı testi (yerel örnek feed)
    src = db.query(Channel).filter_by(code="e_depo").one()
    r = client.post(f"/api/channels/{src.id}/test").json()
    assert r["ok"] and "2 ürün" in r["message"]
    # Katalog senkronizasyonu (arka plan görevi TestClient'ta senkron çalışır)
    assert client.post("/api/sync/run", json={"job": "catalog"}).status_code == 200
    d = client.get("/api/dashboard").json()
    assert d["total_products"] == 2 and d["total_variants"] == 4
    assert d["sellable_stock"] == 4 + 1 + 0 + 9
    # Dolap: taslaklar oluştu, yayın onayı -> görev
    dolap = db.query(Channel).filter_by(code="dolap").one()
    ls = client.get(f"/api/listings?channel_id={dolap.id}").json()
    assert ls["counts"].get("draft") == 3
    assert client.post(f"/api/channels/{dolap.id}/publish", json={"all_drafts": True}).json()["queued"] == 3
    client.post("/api/sync/run", json={"job": "listings"})
    tasks = client.get("/api/tasks").json()["items"]
    assert len(tasks) == 3 and all(t["action"] == "publish" for t in tasks)
    t = tasks[0]
    assert client.post(f"/api/tasks/{t['id']}/complete", json={}).status_code == 400  # ilan no zorunlu
    assert client.post(f"/api/tasks/{t['id']}/complete", json={"external_id": "123456"}).status_code == 200
    # Dolap siparişi panelden girilir -> rezervasyon + E-Depo iletim görevi
    r = client.post("/api/orders/manual", json={"channel_id": dolap.id, "external_id": "DLP-1",
                                                "items": [{"sku": "TEST-1002-BEJ-STD", "quantity": 1, "unit_price": "2199.90"}]})
    assert r.status_code == 200 and not r.json()["oversold"]
    assert client.post("/api/orders/manual", json={"channel_id": dolap.id, "external_id": "DLP-1",
                                                   "items": [{"sku": "TEST-1002-BEJ-STD", "unit_price": "1"}]}).status_code == 409
    stock = client.get("/api/stock?q=TEST-1002").json()["items"][0]
    assert stock["reserved"] == 1 and stock["sellable"] == 8
    oid = r.json()["id"]
    assert client.post(f"/api/orders/{oid}/status", json={"status": "delivered"}).status_code == 400
    assert client.post(f"/api/orders/{oid}/status", json={"status": "forwarded"}).status_code == 200
    assert client.post(f"/api/orders/{oid}/status", json={"status": "shipped", "cargo_tracking": "YK123"}).status_code == 200
    o = client.get(f"/api/orders/{oid}").json()
    assert o["status"] == "shipped" and o["cargo_tracking"] == "YK123"
    a = client.get("/api/analytics?days=7").json()
    assert a["orders"] == 1
    # Fiyat kuralı + önizleme
    assert client.put(f"/api/pricing/rules/{dolap.id}", json={"margin_percent": 40, "commission_percent": 15,
                                                               "shipping_cost": 45, "rounding": "x9.90"}).status_code == 200
    p = client.post("/api/pricing/preview", json={"cost": 250, "channel_id": dolap.id}).json()
    assert not p["blocked"] and float(p["net_profit"]) >= 100
    pv = client.get(f"/api/pricing/variants?channel_id={dolap.id}").json()
    assert pv["total"] == 4
    # Ayarlar ve denetim kaydı
    assert client.put("/api/settings", json={"safety_buffer": 2}).status_code == 200
    assert client.put("/api/settings", json={"bilinmeyen": 1}).status_code == 422
    assert any(x["action"] == "order_manual_create" for x in client.get("/api/audit").json())


def test_credentials_are_encrypted_and_never_returned(client, db):
    login(client)
    src = db.query(Channel).filter_by(code="e_depo").one()
    secret = "https://example.com/feed.xml?token=COK-GIZLI-123"
    assert client.put(f"/api/channels/{src.id}/credentials", json={"key": "feed_url", "value": secret}).status_code == 200
    from app.models import Credential
    stored = db.query(Credential).one().encrypted_value
    assert "COK-GIZLI" not in stored
    body = client.get("/api/channels").text
    assert "COK-GIZLI" not in body and "feed_url" in body
    assert client.patch(f"/api/channels/{src.id}", json={"config": {"feed_path": "/etc/passwd"}}).status_code == 422


def test_feed_upload(client, db):
    login(client)
    src = db.query(Channel).filter_by(code="e_depo").one()
    csv = open("samples/ornek_feed_flat.csv", "rb").read()
    r = client.post(f"/api/channels/{src.id}/feed-upload", files={"file": ("export.csv", csv, "text/csv")})
    assert r.status_code == 200
    assert client.post(f"/api/channels/{src.id}/feed-upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 422
