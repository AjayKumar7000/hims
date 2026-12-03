import pyotp

from tests.conftest import PASSWORD, Api, login, make_user


def test_register_pending_then_admin_approves_then_password_only(app, admin):
    api = Api(app)
    r = api.post("/api/auth/register", json={
        "doctor_id": "REG-12345", "full_name": "Dr New Person", "email": "new.person@example.org",
        "phone": "+91 99999 00000", "department": "Cardiology",
        "password": PASSWORD, "confirm_password": PASSWORD,
    })
    assert r.status_code == 201, r.text

    # Cannot sign in until approved
    r = api.post("/api/auth/login", json={"doctor_id": "REG-12345", "password": PASSWORD})
    assert r.status_code == 403
    assert "awaiting administrator approval" in r.json()["detail"]

    pending = admin.get("/api/admin/users", params={"status_filter": "PENDING"}).json()
    user = next(u for u in pending if u["doctor_id"] == "REG-12345")
    assert admin.post(f"/api/admin/users/{user['id']}/approve").status_code == 200

    # Doctors sign in with Doctor ID + password only (no two-step code)
    r = api.post("/api/auth/login", json={"doctor_id": "REG-12345", "password": PASSWORD})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ok"
    assert api.get("/api/auth/me").json()["doctor_id"] == "REG-12345"


def test_admin_can_turn_two_step_back_on_for_doctors(app, admin):
    did, _ = make_user(totp=False)
    assert admin.put("/api/admin/settings", json={"mfa_required_doctors": True}).status_code == 200
    try:
        api = Api(app)
        body = api.post("/api/auth/login", json={"doctor_id": did, "password": PASSWORD}).json()
        assert body["status"] == "mfa_setup_required"
        setup = api.post("/api/auth/mfa/setup", json={"mfa_token": body["mfa_token"]}).json()
        assert setup["qr_svg_data_uri"].startswith("data:image/svg+xml")
        r = api.post("/api/auth/mfa/enable", json={"mfa_token": body["mfa_token"],
                                                  "code": pyotp.TOTP(setup["secret"]).now()})
        assert r.status_code == 200, r.text
        assert len(r.json()["backup_codes"]) == 10
    finally:
        admin.put("/api/admin/settings", json={"mfa_required_doctors": False})


def test_doctor_with_old_two_step_setup_is_not_asked(app):
    did, _ = make_user(totp=True)
    body = Api(app).post("/api/auth/login", json={"doctor_id": did, "password": PASSWORD}).json()
    assert body["status"] == "ok"


def test_admin_still_needs_two_step(app):
    did, _ = make_user(role="ADMIN", totp=False)
    body = Api(app).post("/api/auth/login", json={"doctor_id": did, "password": PASSWORD}).json()
    assert body["status"] == "mfa_setup_required"
    assert "user" not in body or body["user"] is None


def test_weak_password_rejected(app):
    api = Api(app)
    r = api.post("/api/auth/register", json={
        "doctor_id": "WEAK-1", "full_name": "Dr Weak", "email": "weak@example.org",
        "password": "password123", "confirm_password": "password123",
    })
    assert r.status_code == 422


def test_rejected_and_suspended_cannot_login(app, admin):
    did, secret = make_user()
    users = admin.get("/api/admin/users").json()
    uid = next(u["id"] for u in users if u["doctor_id"] == did)
    assert admin.post(f"/api/admin/users/{uid}/suspend", json={"reason": "test"}).status_code == 200
    r = Api(app).post("/api/auth/login", json={"doctor_id": did, "password": PASSWORD})
    assert r.status_code == 403 and "suspended" in r.json()["detail"]


def test_lockout_after_five_failures(app):
    did, secret = make_user()
    api = Api(app)
    for _ in range(5):
        assert api.post("/api/auth/login", json={"doctor_id": did, "password": "wrong-Password-1!"}).status_code == 401
    r = api.post("/api/auth/login", json={"doctor_id": did, "password": PASSWORD})
    assert r.status_code == 423


def test_unknown_user_gets_generic_error(app):
    r = Api(app).post("/api/auth/login", json={"doctor_id": "nobody-here", "password": "x"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Incorrect Doctor ID or password."


def test_csrf_required(app):
    did, secret = make_user()
    api = Api(app)
    login(api, did, secret)
    r = api.c.post("/api/admissions/search", json={})  # raw client: no CSRF header
    assert r.status_code == 403


def test_totp_code_cannot_be_replayed(app):
    did, secret = make_user(role="ADMIN")
    api = Api(app)
    code = pyotp.TOTP(secret).now()
    t = api.post("/api/auth/login", json={"doctor_id": did, "password": PASSWORD}).json()["mfa_token"]
    assert api.post("/api/auth/mfa/verify", json={"mfa_token": t, "code": code}).status_code == 200
    api2 = Api(app)
    t2 = api2.post("/api/auth/login", json={"doctor_id": did, "password": PASSWORD}).json()["mfa_token"]
    assert api2.post("/api/auth/mfa/verify", json={"mfa_token": t2, "code": code}).status_code == 401


def test_refresh_rotation_and_reuse_detection(app):
    did, secret = make_user()
    api = Api(app)
    login(api, did, secret)
    old = api.c.cookies.get("hims_refresh")
    assert api.post("/api/auth/refresh").status_code == 200
    # Re-using the old refresh token ends the whole session
    thief = Api(app)
    thief.c.cookies.set("hims_refresh", old, path="/api/auth")
    assert thief.post("/api/auth/refresh").status_code == 401
    assert api.post("/api/auth/refresh").status_code == 401


def test_doctor_cannot_use_admin_endpoints(doctor):
    assert doctor.get("/api/admin/users").status_code == 403
    assert doctor.get("/api/admin/audit").status_code == 403


def test_admin_reset_password_forces_change(app, admin):
    did, secret = make_user()
    uid = next(u["id"] for u in admin.get("/api/admin/users").json() if u["doctor_id"] == did)
    temp = admin.post(f"/api/admin/users/{uid}/reset-password").json()["temporary_password"]
    api = Api(app)
    assert api.post("/api/auth/login", json={"doctor_id": did, "password": temp}).json()["status"] == "ok"
    assert api.post("/api/admissions/search", json={}).status_code == 403  # must change password first
    new = "An0ther!Strong#Pass"
    r = api.post("/api/auth/change-password", json={"current_password": temp, "new_password": new,
                                                    "confirm_password": new})
    assert r.status_code == 204, r.text
    assert api.post("/api/admissions/search", json={}).status_code == 200


def test_audit_chain_intact_and_append_only(admin):
    r = admin.get("/api/admin/audit/verify").json()
    assert r["ok"] and r["rows_checked"] > 0
    from sqlalchemy import text

    from app.core.db import engine

    with engine.connect() as conn:
        try:
            conn.execute(text("DELETE FROM audit_logs"))
            conn.commit()
            deleted = True
        except Exception:
            deleted = False
    assert not deleted, "audit_logs must reject DELETE"
