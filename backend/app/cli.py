"""Admin command line.

  python -m app.cli gen-keys        Print new secret keys for .env
  python -m app.cli seed            Create default roles/permissions (safe to re-run)
  python -m app.cli create-admin    Create the first administrator (interactive)
  python -m app.cli demo-data       Add FAKE demo doctor + patients (development only)
"""
from __future__ import annotations

import argparse
import getpass
import secrets
import sys

from app.core import security
from app.core.config import get_settings
from app.core.crypto import blind_index, generate_key_b64
from app.core.db import SessionLocal
from app.core.permissions import DEFAULT_ROLES
from app.models import Admission, AdmissionStatus, Patient, User, UserStatus
from app.repositories import audit as audit_repo
from app.repositories import clinical as clinical_repo
from app.repositories import users as users_repo


def gen_keys() -> None:
    print("# Paste these into your .env file. Keep them secret and backed up:")
    print("# losing HIMS_DATA_KEYS means encrypted data can never be read again.")
    print(f"HIMS_JWT_SECRET={secrets.token_urlsafe(48)}")
    print(f"HIMS_DATA_KEYS=k1:{generate_key_b64()}")
    print(f"HIMS_INDEX_KEY={generate_key_b64()}")


def seed() -> None:
    with SessionLocal() as db:
        for name, (desc, perms) in DEFAULT_ROLES.items():
            users_repo.ensure_role(db, name, desc, perms)
        db.commit()
    print("Roles and permissions are up to date.")


def create_admin(doctor_id: str | None, name: str | None, email: str | None) -> None:
    seed()
    doctor_id = doctor_id or input("Admin login ID: ").strip()
    name = name or input("Full name: ").strip()
    email = email or input("Email: ").strip()
    while True:
        pw = getpass.getpass("Password (min 12 chars): ")
        problems = security.password_problems(pw, personal=[doctor_id, email.split("@")[0], *name.split()])
        if problems:
            print("  " + " ".join(problems))
            continue
        if pw != getpass.getpass("Confirm password: "):
            print("  Passwords do not match.")
            continue
        break
    with SessionLocal() as db:
        if users_repo.get_by_doctor_id(db, doctor_id) or users_repo.get_by_email(db, email):
            sys.exit("A user with this login ID or email already exists.")
        role = users_repo.get_role(db, "ADMIN")
        user = users_repo.add(db, User(doctor_id=doctor_id, full_name=name, email=email.lower(),
                                       password_hash=security.hash_password(pw), status=UserStatus.APPROVED,
                                       role_id=role.id))
        audit_repo.append(db, action="cli.create_admin", user_id=user.id, actor=doctor_id,
                          target_type="user", target_id=str(user.id))
        db.commit()
    print(f"Administrator '{doctor_id}' created. Two-factor setup will be asked at first sign-in.")


def demo_data() -> None:
    if get_settings().is_production:
        sys.exit("Refusing to create demo data in production.")
    seed()
    with SessionLocal() as db:
        if users_repo.get_by_doctor_id(db, "DEMO-DOC-1"):
            print("Demo data already exists.")
            return
        admin_pw = "Demo-Admin-2026!"
        users_repo.add(db, User(doctor_id="DEMO-ADMIN", full_name="Demo Administrator", email="demo.admin@example.org",
                                password_hash=security.hash_password(admin_pw), status=UserStatus.APPROVED,
                                role_id=users_repo.get_role(db, "ADMIN").id))
        role = users_repo.get_role(db, "DOCTOR")
        pw = "Demo-Doctor-2026!"
        doc = users_repo.add(db, User(doctor_id="DEMO-DOC-1", full_name="Dr. Demo Doctor", email="demo.doctor@example.org",
                                      department="General Medicine", password_hash=security.hash_password(pw),
                                      status=UserStatus.APPROVED, role_id=role.id))
        fake = [("Test Patient One", 54, "Male", "Ward", "Stable", "W-12"),
                ("Test Patient Two", 67, "Female", "ICU", "Severe", "ICU-3"),
                ("Test Patient Three", 31, "Other", "ER", "Moderate", "ER-7")]
        for i, (n, age, g, t, sev, bed) in enumerate(fake, 1):
            p = clinical_repo.add_patient(db, Patient(name=n, name_index=blind_index(n), uhid=f"DEMO{i:04d}",
                                                      uhid_index=blind_index(f"DEMO{i:04d}"), age=age, gender=g,
                                                      created_by=doc.id))
            clinical_repo.add_admission(db, Admission(patient_id=p.id, doctor_user_id=doc.id,
                                                      department=doc.department, admission_type=t, bed_no=bed,
                                                      severity=sev, status=AdmissionStatus.DRAFT))
        db.commit()
    print(f"Demo admin:  DEMO-ADMIN / {admin_pw}")
    print(f"Demo doctor: DEMO-DOC-1 / {pw}  (FAKE data only — development use)")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gen-keys")
    sub.add_parser("seed")
    ca = sub.add_parser("create-admin")
    ca.add_argument("--doctor-id")
    ca.add_argument("--name")
    ca.add_argument("--email")
    sub.add_parser("demo-data")
    args = parser.parse_args()
    if args.cmd == "gen-keys":
        gen_keys()
    elif args.cmd == "seed":
        seed()
    elif args.cmd == "create-admin":
        create_admin(args.doctor_id, args.name, args.email)
    elif args.cmd == "demo-data":
        demo_data()


if __name__ == "__main__":
    main()
