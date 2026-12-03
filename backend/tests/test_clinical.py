import io

from PIL import Image

from app.services import medication_parser
from app.workers.ocr_worker import process_one
from tests.conftest import Api, login, make_user, new_admission


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(buf, format="PNG")
    return buf.getvalue()


def test_doctor_cannot_see_other_doctors_patient(app, doctor):
    adm = new_admission(doctor, name="Private Patient")
    other = Api(app)
    did, secret = make_user(department="Surgery")
    login(other, did, secret)
    assert other.get(f"/api/admissions/{adm['id']}").status_code == 404
    assert other.put(f"/api/admissions/{adm['id']}/sections/comorbidities",
                     json={"text": "x", "version": 1}).status_code == 404
    found = other.post("/api/admissions/search", json={"q": "Private Patient"}).json()
    assert found["total"] == 0


def test_admin_cannot_read_clinical_data(admin, doctor):
    adm = new_admission(doctor)
    assert admin.get(f"/api/admissions/{adm['id']}").status_code == 404


def test_search_by_name_uhid_bed(doctor):
    new_admission(doctor, name="Ravi Kumar Testcase", uhid="UH-555")
    assert doctor.post("/api/admissions/search", json={"q": "kumar test"}).json()["total"] == 1
    assert doctor.post("/api/admissions/search", json={"q": "uh-555"}).json()["total"] == 1


def test_duplicate_uhid_warning(doctor):
    new_admission(doctor, uhid="DUP-1")
    assert doctor.post("/api/patients/check-uhid", json={"uhid": "DUP-1"}).json()["exists"] is True
    r = doctor.post("/api/admissions", json={
        "patient": {"name": "Someone Else", "age": 30, "gender": "Female", "uhid": "DUP-1"},
        "admission": {"admission_type": "ER", "severity": "Moderate"},
    })
    assert r.status_code == 409 and r.json()["detail"]["code"] == "duplicate_uhid"


def test_invalid_dropdown_value_rejected(doctor):
    r = doctor.post("/api/admissions", json={
        "patient": {"name": "A B", "age": 30, "gender": "Male"},
        "admission": {"admission_type": "Spaceship", "severity": "Stable"},
    })
    assert r.status_code == 422


def test_section_optimistic_locking(doctor):
    adm = new_admission(doctor)
    url = f"/api/admissions/{adm['id']}/sections/discharge_diagnosis"
    r1 = doctor.put(url, json={"text": "Community acquired pneumonia", "version": 1})
    assert r1.status_code == 200 and r1.json()["version"] == 2
    stale = doctor.put(url, json={"text": "Other device text", "version": 1})
    assert stale.status_code == 409
    assert stale.json()["detail"]["current"]["text"] == "Community acquired pneumonia"


def test_upload_rejects_non_image(doctor):
    adm = new_admission(doctor)
    r = doctor.post(f"/api/admissions/{adm['id']}/attachments", data={"section_key": "lab_reports"},
                    files={"file": ("evil.png", b"not really an image", "image/png")})
    assert r.status_code == 415


def test_upload_ocr_appends_text_and_parses_medications(doctor):
    adm = new_admission(doctor)
    url = f"/api/admissions/{adm['id']}/sections/drug_history"
    doctor.put(url, json={"text": "Typed by doctor", "version": 1})
    r = doctor.post(f"/api/admissions/{adm['id']}/attachments", data={"section_key": "drug_history"},
                    files={"file": ("rx.png", _png(), "image/png")})
    assert r.status_code == 201, r.text
    att = r.json()
    assert att["status"] == "QUEUED"

    while process_one():
        pass

    detail = doctor.get(f"/api/admissions/{adm['id']}").json()
    sec = next(s for s in detail["sections"] if s["key"] == "drug_history")
    assert sec["text"].startswith("Typed by doctor")  # doctor text kept
    assert "[OCR from rx.png" in sec["text"] and "MOCK OCR TEXT" in sec["text"]
    assert sec["reviewed"] is False
    a = next(a for a in detail["attachments"] if a["id"] == att["id"])
    assert a["status"] == "DONE" and a["applied_to_section"]
    meds = detail["medications"]["HISTORY"]
    assert meds and meds[0]["drug"].startswith("Tab. Paracetamol") and meds[0]["confirmed"] is False

    ocr = doctor.get(f"/api/attachments/{att['id']}/ocr").json()
    assert ocr["provider"] == "mock" and "Paracetamol" in ocr["low_confidence_words"]
    img = doctor.get(f"/api/attachments/{att['id']}/file")
    assert img.status_code == 200 and img.headers["cache-control"] == "no-store"


def test_finalise_lock_pdf_verify_and_amend(doctor):
    adm = new_admission(doctor, name="Summary Patient")
    aid = adm["id"]
    doctor.put(f"/api/admissions/{aid}/sections/discharge_diagnosis", json={"text": "Dengue fever", "version": 1})
    detail = doctor.get(f"/api/admissions/{aid}").json()

    r = doctor.post(f"/api/admissions/{aid}/summary/finalise", json={"version": detail["version"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "checklist"

    r = doctor.post(f"/api/admissions/{aid}/summary/finalise",
                    json={"version": detail["version"], "acknowledge_incomplete": True})
    assert r.status_code == 200, r.text
    fin = r.json()
    assert fin["status"] == "FINALISED" and fin["locked"]
    v1 = fin["summaries"][0]

    # Locked: edits refused
    sec = next(s for s in fin["sections"] if s["key"] == "comorbidities")
    r = doctor.put(f"/api/admissions/{aid}/sections/comorbidities", json={"text": "x", "version": sec["version"]})
    assert r.status_code == 423

    pdf = doctor.get(f"/api/summaries/{v1['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"

    pub = Api(doctor.c.app).get(f"/api/public/verify/{v1['verification_code']}").json()
    assert pub["valid"] and pub["patient_initials"] == "SP" and "Dengue" not in str(pub)

    # Amend -> edit -> finalise creates version 2; version 1 kept as superseded
    amended = doctor.post(f"/api/admissions/{aid}/summary/amend").json()
    assert amended["status"] == "IN_PROGRESS"
    doctor.put(f"/api/admissions/{aid}/sections/comorbidities", json={"text": "Type 2 diabetes", "version": sec["version"]})
    detail = doctor.get(f"/api/admissions/{aid}").json()
    fin2 = doctor.post(f"/api/admissions/{aid}/summary/finalise",
                       json={"version": detail["version"], "acknowledge_incomplete": True}).json()
    assert [s["version_no"] for s in fin2["summaries"]] == [2, 1]
    assert fin2["summaries"][1]["status"] == "SUPERSEDED"
    assert Api(doctor.c.app).get(f"/api/public/verify/{v1['verification_code']}").json()["superseded"]

    r = doctor.post(f"/api/admissions/{aid}/discharge")
    assert r.json()["status"] == "DISCHARGED"


def test_draft_pdf(doctor):
    adm = new_admission(doctor)
    r = doctor.get(f"/api/admissions/{adm['id']}/summary/draft.pdf")
    assert r.status_code == 200 and r.content[:5] == b"%PDF-"


def test_department_sharing_is_read_only(app, admin):
    a_api, b_api = Api(app), Api(app)
    a, sa = make_user(department="Neurology")
    b, sb = make_user(department="Neurology")
    login(a_api, a, sa)
    login(b_api, b, sb)
    adm = new_admission(a_api)
    assert b_api.get(f"/api/admissions/{adm['id']}").status_code == 404
    admin.put("/api/admin/settings", json={"share_within_department": True})
    try:
        assert b_api.get(f"/api/admissions/{adm['id']}").status_code == 200
        r = b_api.put(f"/api/admissions/{adm['id']}/sections/comorbidities", json={"text": "x", "version": 1})
        assert r.status_code == 404
    finally:
        admin.put("/api/admin/settings", json={"share_within_department": False})


def test_ocr_review_marker_not_printed():
    from app.services.summary import clean_section_text

    text = "Typed line\n\n[OCR from rx.png — 30 Nov 2026 09:13 UTC — please check]\nTab. X 5 mg OD"
    assert clean_section_text(text) == "Typed line\n\nTab. X 5 mg OD"


def test_pdf_escapes_html_in_text(doctor):
    adm = new_admission(doctor)
    doctor.put(f"/api/admissions/{adm['id']}/sections/discharge_diagnosis",
               json={"text": "<script>alert(1)</script>\nLine two", "version": 1})
    from app.services.summary import _nl2br

    assert str(_nl2br("<b>x</b>\ny")) == "&lt;b&gt;x&lt;/b&gt;<br/>y"
    r = doctor.get(f"/api/admissions/{adm['id']}/summary/draft.pdf")
    assert r.status_code == 200


def test_medication_parser():
    meds = medication_parser.parse(
        "1. Tab. Amlodipine 5 mg OD x 30 days\n"
        "2) Inj Ceftriaxone 1 g IV BD for 5 days\n"
        "Pantoprazole 40 mg BD\n"
        "Advice: plenty of fluids"
    )
    assert [m.drug for m in meds] == ["Tab. Amlodipine", "Inj. Ceftriaxone", "Pantoprazole"]
    assert meds[0].dose == "5 mg" and meds[0].frequency == "OD" and meds[0].route == "PO"
    assert meds[1].route == "IV" and "5 days" in meds[1].duration
