"""Local AI summary agent. The model is replaced by a fake, so Ollama is not needed."""
import json

import httpx
import pytest

from app.models import SECTIONS
from app.services import summary_agent
from tests.conftest import new_admission


def _fake_reply(sections: dict, missing=(), conflicts=(), done_reason="stop"):
    body = {"sections": {k: sections.get(k, "") for k in SECTIONS}, "missing": list(missing),
            "conflicts": list(conflicts)}
    return {"model": "llama3.1:8b", "message": {"role": "assistant", "content": json.dumps(body)},
            "done_reason": done_reason, "prompt_eval_count": 1200, "eval_count": 300}


@pytest.fixture
def agent_on(admin):
    assert admin.put("/api/admin/settings", json={"ai_summary_agent_enabled": True}).status_code == 200
    yield
    admin.put("/api/admin/settings", json={"ai_summary_agent_enabled": False})


@pytest.fixture
def fake_llm(monkeypatch):
    calls = {}

    def install(reply):
        def fake(prompt):
            calls["prompt"] = prompt
            return reply
        monkeypatch.setattr(summary_agent, "_call_llm", fake)
        return calls
    return install


def _put(doctor, adm, key, text):
    sec = next(s for s in doctor.get(f"/api/admissions/{adm['id']}").json()["sections"] if s["key"] == key)
    r = doctor.put(f"/api/admissions/{adm['id']}/sections/{key}", json={"text": text, "version": sec["version"]})
    assert r.status_code == 200, r.text


def test_off_by_default(doctor):
    adm = new_admission(doctor)
    r = doctor.post(f"/api/admissions/{adm['id']}/summary/ai-draft")
    assert r.status_code == 403


def test_patient_identifiers_are_not_sent(doctor, agent_on, fake_llm):
    adm = new_admission(doctor, name="Ravi Shankar Kumar", uhid="UH778899")
    _put(doctor, adm, "current_issue", "Ravi Kumar (UH778899) came with fever for 3 days. Ravi has no allergies.")
    calls = fake_llm(_fake_reply({}))
    assert doctor.post(f"/api/admissions/{adm['id']}/summary/ai-draft").status_code == 200
    prompt = calls["prompt"]
    for secret in ("Ravi", "Shankar", "Kumar", "UH778899"):
        assert secret not in prompt
    assert "[PATIENT]" in prompt and "[UHID]" in prompt and "fever for 3 days" in prompt


def test_draft_suggests_only_and_flags_invented_numbers(doctor, agent_on, fake_llm):
    adm = new_admission(doctor)
    _put(doctor, adm, "drug_history", "tab metformin 500mg BD\ntab metformin 500mg BD")
    fake_llm(_fake_reply(
        {"drug_history": "- Tab. Metformin 500 mg BD\n- Tab. Amlodipine 5 mg OD"},  # 5 is not in the notes
        missing=["Course in hospital is empty."],
        conflicts=["Amlodipine appears in the plan but not in drug history."],
    ))
    r = doctor.post(f"/api/admissions/{adm['id']}/summary/ai-draft")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["model"] == "llama3.1:8b"
    assert body["missing"] == ["Course in hospital is empty."] and len(body["conflicts"]) == 1
    [s] = body["suggestions"]  # empty sections are not suggested
    assert s["key"] == "drug_history" and s["unsupported_numbers"] == ["5"] and s["omitted_numbers"] == []

    # Nothing was saved: the section still holds the doctor's text
    sec = next(x for x in doctor.get(f"/api/admissions/{adm['id']}").json()["sections"] if x["key"] == "drug_history")
    assert sec["text"] == "tab metformin 500mg BD\ntab metformin 500mg BD"

    # Accepting goes through the normal save with the version from the draft
    r = doctor.put(f"/api/admissions/{adm['id']}/sections/drug_history",
                   json={"text": s["suggestion"], "version": s["version"]})
    assert r.status_code == 200


def test_cut_off_answer_is_reported(doctor, agent_on, fake_llm):
    adm = new_admission(doctor)
    fake_llm(_fake_reply({}, done_reason="length"))
    r = doctor.post(f"/api/admissions/{adm['id']}/summary/ai-draft")
    assert r.status_code == 502 and "too long" in r.json()["detail"]


def test_bad_json_is_reported(doctor, agent_on, fake_llm):
    adm = new_admission(doctor)
    fake_llm({"model": "llama3.1:8b", "message": {"content": "not json"}, "done_reason": "stop"})
    r = doctor.post(f"/api/admissions/{adm['id']}/summary/ai-draft")
    assert r.status_code == 502 and "unexpected" in r.json()["detail"]


def test_locked_summary_cannot_be_drafted(doctor, agent_on, fake_llm):
    adm = new_admission(doctor)
    fake_llm(_fake_reply({}))
    detail = doctor.get(f"/api/admissions/{adm['id']}").json()
    assert doctor.post(f"/api/admissions/{adm['id']}/summary/finalise",
                       json={"version": detail["version"], "acknowledge_incomplete": True}).status_code == 200
    assert doctor.post(f"/api/admissions/{adm['id']}/summary/ai-draft").status_code == 423


def test_other_doctor_cannot_draft(app, doctor, agent_on, fake_llm):
    from tests.conftest import Api, login, make_user

    adm = new_admission(doctor)
    other = Api(app)
    login(other, *make_user("DOCTOR"))
    fake_llm(_fake_reply({}))
    assert other.post(f"/api/admissions/{adm['id']}/summary/ai-draft").status_code == 404


def test_ollama_not_running_gives_clear_error(doctor, agent_on, monkeypatch):
    from app.core.config import get_settings

    def refused(url, **kwargs):
        raise httpx.ConnectError("connection refused", request=httpx.Request("POST", url))

    monkeypatch.setattr(get_settings(), "ai_base_url", "http://127.0.0.1:11434")
    monkeypatch.setattr(httpx, "post", refused)
    adm = new_admission(doctor)
    r = doctor.post(f"/api/admissions/{adm['id']}/summary/ai-draft")
    assert r.status_code == 503 and "Ollama" in r.json()["detail"]


def test_slow_model_gives_clear_error(doctor, agent_on, monkeypatch):
    from app.core.config import get_settings

    def slow(url, **kwargs):
        raise httpx.ReadTimeout("timed out", request=httpx.Request("POST", url))

    monkeypatch.setattr(get_settings(), "ai_base_url", "http://127.0.0.1:11434")
    monkeypatch.setattr(httpx, "post", slow)
    adm = new_admission(doctor)
    r = doctor.post(f"/api/admissions/{adm['id']}/summary/ai-draft")
    assert r.status_code == 504 and "too long" in r.json()["detail"]


def test_remote_model_is_refused(monkeypatch):
    from fastapi import HTTPException

    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ai_base_url", "https://llm.example.com")
    monkeypatch.setattr(get_settings(), "ai_allow_remote", False)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("must not call a remote model"))
    with pytest.raises(HTTPException) as e:
        summary_agent._call_llm("x")
    assert e.value.status_code == 403


def test_request_sent_to_ollama(monkeypatch):
    from app.core.config import get_settings

    seen = {}

    def fake_post(url, json, timeout):
        seen.update(url=url, body=json, timeout=timeout)
        return httpx.Response(200, json=_fake_reply({}), request=httpx.Request("POST", url))

    monkeypatch.setattr(get_settings(), "ai_base_url", "http://127.0.0.1:11434")
    monkeypatch.setattr(httpx, "post", fake_post)
    reply = summary_agent._call_llm("the notes")
    assert seen["url"] == "http://127.0.0.1:11434/api/chat"
    body = seen["body"]
    assert body["model"] == get_settings().summary_agent_model and body["format"] == summary_agent.OUTPUT_SCHEMA
    assert body["messages"][1]["content"] == "the notes" and body["options"]["temperature"] == 0
    assert reply["model"] == "llama3.1:8b"


def test_model_not_installed_gives_clear_error(monkeypatch):
    from fastapi import HTTPException

    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ai_base_url", "http://127.0.0.1:11434")
    monkeypatch.setattr(httpx, "post", lambda url, **k: httpx.Response(
        404, json={"error": "model not found"}, request=httpx.Request("POST", url)))
    with pytest.raises(HTTPException) as e:
        summary_agent._call_llm("x")
    assert e.value.status_code == 503 and "ollama pull" in e.value.detail


def test_omitted_values_are_flagged():
    notes = "1. Vital signs\nPulse 86 /min, BP 148/92 mmHg, RR 16 /min, SpO2 98%\nMonofilament 6/10 right, 5/10 left"
    short = "Vital signs: pulse was 86/min and blood pressure was 148/92 mmHg."
    assert summary_agent.omitted_numbers(notes, short) == ["16", "5/10", "6/10", "98"]  # "1." numbering ignored
    full = short + " Respiratory rate 16/min, SpO2 98%. Monofilament 6/10 right and 5/10 left."
    assert summary_agent.omitted_numbers(notes, full) == []


def test_numbers_check():
    assert summary_agent.unsupported_numbers("BP 148/92, HbA1c 9.2%", "BP 148/92 and HbA1c 9.2 %") == []
    assert summary_agent.unsupported_numbers("Metformin 500 mg", "Metformin 1000 mg") == ["1000"]


def test_summary_text_cleanup_keeps_every_value():
    from app.services.summary import clean_section_text

    raw = """[OCR from 1.pdf — 02 Dec 2026 09:08 UTC — please check]
--- Page 1 ---
## Vital Signs

| Field | Details |
| :--- | :--- |
| Age / Sex | 52 years / Male |
| Occupation | Bank clerk |

| Test | Right foot | Left foot |
| :--- | :--- | :--- |
| Monofilament | 6/10 | 5/10 |

Foot risk: **moderate risk**."""
    out = clean_section_text(raw)
    assert "OCR from" not in out and "Page 1" not in out and "|" not in out and "**" not in out
    assert "##" not in out and "Vital Signs" in out
    assert "Age / Sex: 52 years / Male" in out and "Occupation: Bank clerk" in out
    assert "Monofilament — Right foot: 6/10; Left foot: 5/10" in out
    assert "Foot risk: moderate risk." in out
    assert summary_agent.unsupported_numbers(raw, out) == []  # no number lost or invented
