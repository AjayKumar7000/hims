"""A FAKE admission (made-up patient, made-up notes) for trying the AI summary agent.

Used by summary_agent_check.py.
Never put real patient data here."""
from datetime import datetime
from types import SimpleNamespace as NS

from app.models import MedicationList

patient = NS(name="Sita Devi Ramesh", uhid="DEMO0002", contact="+91 98765 43210", age=67, gender="Female")
notes = {
    "discharge_diagnosis": "Communty acquired pnuemonia right lower lobe\nType 2 diabetes mellitus - uncontrolled",
    "comorbidities": "T2DM x 10 yrs\nHypertension x 6 yrs\nHypertension x 6 yrs",
    "current_issue": "Sita Devi (DEMO0002) presented with fever 5 days, productive cough, breathlessness on exertion "
                     "2 days. Contact +91 98765 43210.",
    "clinical_examination": "Temp 101.2 F, PR 108/min, BP 148/92 mmHg, RR 24/min, SpO2 91% on room air.\n"
                            "Crepitations right infra-scapular area.",
    "lab_reports": "Hb 11.8 g/dL TLC 16,400/cumm\nCRP 86 mg/L\nHbA1c 9.2 %\nCXR: right lower zone consolidation",
    "course_in_hospital": "Started on Inj ceftriaxone 1 g IV BD and Tab azithromycin 500 mg OD x 5 days. "
                          "O2 by nasal prongs 2 L/min, weaned off day 3. Insulin sliding scale for sugars. "
                          "Fever settled day 3.",
    "new_issues": "",
    "drug_history": "Tab metformin 500mg BD\nTab amlodipine 5mg OD",
    "post_discharge_instructions": "Tab cefuroxime 500 mg BD x 5 days\nTab metformin 1000 mg BD\n"
                                   "Tab telmisartan 40 mg OD\nReview in medicine OPD after 1 week with CBC",
}
adm = NS(
    patient=patient, admission_type="Ward", severity="Moderate",
    admitted_at=datetime(2026, 11, 24, 10, 30), discharged_at=datetime(2026, 11, 30, 11, 0),
    condition_at_discharge="Improved", follow_up_date=None, follow_up_with="Medicine OPD",
    sections=[NS(key=k, text=v, version=1) for k, v in notes.items()],
)
meds = [
    NS(list_type=MedicationList.HISTORY, drug="Tab. Metformin", dose="500 mg", route="PO", frequency="BD",
       duration="", notes=""),
    NS(list_type=MedicationList.HISTORY, drug="Tab. Amlodipine", dose="5 mg", route="PO", frequency="OD",
       duration="", notes=""),
]
IDENTIFIERS = ("Sita", "Devi", "Ramesh", "DEMO0002", "98765")
