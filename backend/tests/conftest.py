import os

import pytest
from cryptography.fernet import Fernet

os.environ.setdefault("APP_DATABASE_URL", "postgresql+psycopg://entegre:entegre@localhost:5432/entegre_test")
os.environ.setdefault("APP_MASTER_KEY", Fernet.generate_key().decode())
os.environ.setdefault("APP_JWT_SECRET", "test-secret")
os.environ["APP_ENV"] = "test"

from app import db as dbmod  # noqa: E402
from app.bootstrap import create_admin, seed  # noqa: E402
from app.db import Base  # noqa: E402

SAMPLES = os.path.join(os.path.dirname(__file__), "..", "samples")


@pytest.fixture()
def engine():
    eng = dbmod.reset_engine(os.environ["APP_DATABASE_URL"])
    from app import models  # noqa: F401

    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng


@pytest.fixture()
def db(engine):
    s = dbmod.SessionLocal()
    seed(s)
    create_admin(s, "admin@test.local", "parola-1234567")
    s.commit()
    yield s
    s.close()


@pytest.fixture()
def source(db):
    from app.models import Channel

    ch = db.query(Channel).filter_by(code="e_depo").one()
    ch.config = {"preset": "nested_tr", "feed_path": os.path.join(SAMPLES, "ornek_feed_nested.xml")}
    db.commit()
    return ch


@pytest.fixture()
def sandbox(db):
    from app.models import Channel

    ch = db.query(Channel).filter_by(code="sandbox").one()
    ch.is_active = True
    db.commit()
    return ch


@pytest.fixture()
def dolap(db):
    from app.models import Channel

    return db.query(Channel).filter_by(code="dolap").one()
