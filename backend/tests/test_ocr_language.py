from app.ocr.language import english_only, is_english_word
from app.ocr.providers import MockProvider
from app.workers.ocr_worker import process_one
from tests.conftest import new_admission
from tests.test_clinical import _png


def test_english_text_unchanged():
    text = "Tab. Metformin 500 mg PO BD x 30 days\n  BP 130/80 mmHg, Temp 98.6°F, SpO2 ≥ 95%"
    out, removed = english_only(text)
    assert out == text and removed == 0


def test_other_scripts_removed():
    text = "Diagnosis: Dengue fever\nखाना खाने के बाद लें\nభోజనం తర్వాత\n诊断：登革热\nTab. Paracetamol 650 mg TDS"
    out, removed = english_only(text)
    assert out == "Diagnosis: Dengue fever\nTab. Paracetamol 650 mg TDS"
    assert removed > 0


def test_mixed_line_keeps_english_part():
    out, _ = english_only("Tab. Dolo 650 mg (बुखार के लिए) TDS")
    assert out == "Tab. Dolo 650 mg TDS"


def test_fullwidth_punctuation_and_accents_normalised():
    out, removed = english_only("Diagnosis：Ménière’s disease（confirmed）。")
    assert out == "Diagnosis:Meniere’s disease(confirmed)."
    assert removed == 0


def test_medical_symbols_kept():
    for s in ["β-blocker", "γ-GT 45 U/L", "5 µg", "↑ creatinine", "±2", "₹500"]:
        out, removed = english_only(s)
        assert removed == 0 and out, s


def test_low_confidence_word_filter():
    assert is_english_word("Paracetamol")
    assert not is_english_word("बुखार")


def test_worker_keeps_only_english(doctor, monkeypatch):
    monkeypatch.setattr(MockProvider, "text", "Dengue fever\nखाना खाने के बाद लें\nTab. Paracetamol 650 mg PO TDS x 3 days")
    adm = new_admission(doctor)
    att = doctor.post(f"/api/admissions/{adm['id']}/attachments", data={"section_key": "drug_history"},
                      files={"file": ("mixed.png", _png(), "image/png")}).json()
    while process_one():
        pass
    detail = doctor.get(f"/api/admissions/{adm['id']}").json()
    sec = next(s for s in detail["sections"] if s["key"] == "drug_history")
    assert "non-English text removed" in sec["text"]
    assert "Dengue fever" in sec["text"] and "Paracetamol" in sec["text"]
    assert "खाना" not in sec["text"]
    ocr = doctor.get(f"/api/attachments/{att['id']}/ocr").json()
    assert "खाना" not in ocr["raw_text"]
