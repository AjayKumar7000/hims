"""Test setup: a fresh SQLite database (built with the real migrations), the
mock OCR engine, and helpers to create users and sign in."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="hims-test-"))
os.environ.update({
    "HIMS_ENV": "test",
    "HIMS_DATABASE_URL": f"sqlite:///{(_TMP / 'test.db').as_posix()}",
    "HIMS_STORAGE_DIR": str(_TMP / "storage"),
    "HIMS_OCR_PROVIDER": "mock",
    "HIMS_OCR_FALLBACK_PROVIDER": "",
    "HIMS_OCR_WORKER_MODE": "off",
    "HIMS_COOKIE_SECURE": "false",
    "HIMS_LOGIN_RATE_PER_MINUTE": "1000",
    "HIMS_PUBLIC_BASE_URL": "https://hims.test",
})

import pyotp  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def _db():
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(cfg, "head")
    from app.cli import seed

    seed()
    yield
    from app.core.db import engine

    engine.dispose()
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(autouse=True)
def _reset_limits():
    from app.core.ratelimit import limiter

    limiter.reset()


@pytest.fixture
def app():
    from app.main import app as fastapi_app

    return fastapi_app


class Api:
    """TestClient wrapper that sends the CSRF header automatically."""

    def __init__(self, app):
        self.c = TestClient(app, base_url="http://testserver")
        self.c.get("/api/public/health")

    def _h(self, kw):
        headers = kw.pop("headers", {}) or {}
        token = self.c.cookies.get("hims_csrf")
        if token:
            headers["X-CSRF-Token"] = token
        return headers

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, **kw):
        return self.c.post(url, headers=self._h(kw), **kw)

    def put(self, url, **kw):
        return self.c.put(url, headers=self._h(kw), **kw)

    def patch(self, url, **kw):
        return self.c.patch(url, headers=self._h(kw), **kw)

    def delete(self, url, **kw):
        return self.c.delete(url, headers=self._h(kw), **kw)


_counter = {"n": 0}
PASSWORD = "Str0ng!Passw0rd#2026"


def make_user(role: str = "DOCTOR", department: str = "Medicine", approved: bool = True, totp: bool = True):
    """Create a user directly in the database. Returns (doctor_id, totp_secret)."""
    from app.core import security
    from app.core.db import SessionLocal
    from app.models import User, UserStatus
    from app.repositories import users as users_repo

    _counter["n"] += 1
    doctor_id = f"{role[:3]}-{_counter['n']:04d}"
    secret = pyotp.random_base32() if totp else None
    with SessionLocal() as db:
        db.add(User(
            doctor_id=doctor_id, full_name=f"Test {role.title()} {_counter['n']}", email=f"{doctor_id.lower()}@example.org",
            department=department, password_hash=security.hash_password(PASSWORD),
            status=UserStatus.APPROVED if approved else UserStatus.PENDING,
            role_id=users_repo.get_role(db, role).id, totp_secret=secret, totp_enabled=bool(secret),
        ))
        db.commit()
    return doctor_id, secret


def login(api: Api, doctor_id: str, secret: str | None):
    r = api.post("/api/auth/login", json={"doctor_id": doctor_id, "password": PASSWORD})
    assert r.status_code == 200, r.text
    body = r.json()
    if body["status"] == "mfa_required":
        r = api.post("/api/auth/mfa/verify", json={"mfa_token": body["mfa_token"], "code": pyotp.TOTP(secret).now()})
        assert r.status_code == 200, r.text
        body = r.json()
    assert body["status"] == "ok", body
    return body["user"]


@pytest.fixture
def doctor(app):
    api = Api(app)
    did, secret = make_user("DOCTOR")
    login(api, did, secret)
    return api


@pytest.fixture
def admin(app):
    api = Api(app)
    did, secret = make_user("ADMIN", department="")
    login(api, did, secret)
    return api


def new_admission(api: Api, name="Test Patient", uhid=None) -> dict:
    r = api.post("/api/admissions", json={
        "patient": {"name": name, "age": 45, "gender": "Male", "uhid": uhid},
        "admission": {"admission_type": "Ward", "bed_no": "W-1", "severity": "Stable"},
    })
    assert r.status_code == 201, r.text
    return r.json()
