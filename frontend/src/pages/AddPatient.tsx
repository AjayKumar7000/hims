import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { AdmissionDetail, Patient } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Button, Card, Field, inputClass, PageTitle } from "../components/ui";
import { fromLocalInput, toLocalInput } from "../lib/format";

type UhidCheck = { exists: boolean; patient_id?: string; patient?: Patient } | null;

export function AddPatientPage() {
  const { options } = useAuth();
  const navigate = useNavigate();
  const [f, setF] = useState({
    name: "",
    age: "",
    gender: "",
    uhid: "",
    contact: "",
    admission_type: "",
    bed_no: "",
    severity: "",
    admitted_at: toLocalInput(new Date().toISOString()),
  });
  const [uhidCheck, setUhidCheck] = useState<UhidCheck>(null);
  const [linkExisting, setLinkExisting] = useState(false);
  const [confirmDifferent, setConfirmDifferent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  const checkUhid = async () => {
    setLinkExisting(false);
    setConfirmDifferent(false);
    if (!f.uhid.trim()) return setUhidCheck(null);
    try {
      setUhidCheck(await api.post<UhidCheck>("/api/patients/check-uhid", { uhid: f.uhid.trim() }));
    } catch {
      setUhidCheck(null);
    }
  };

  const useExisting = () => {
    const p = uhidCheck?.patient;
    if (p) setF({ ...f, name: p.name, age: String(p.age), gender: p.gender, contact: p.contact ?? "" });
    setLinkExisting(true);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    const patient = { name: f.name, age: Number(f.age), gender: f.gender, uhid: f.uhid || null, contact: f.contact || null };
    const body = {
      patient_id: linkExisting ? uhidCheck?.patient_id : undefined,
      patient,
      admission: { admission_type: f.admission_type, bed_no: f.bed_no, severity: f.severity, admitted_at: fromLocalInput(f.admitted_at) },
    };
    try {
      const url = `/api/admissions${confirmDifferent ? "?allow_duplicate_uhid=true" : ""}`;
      const adm = await api.post<AdmissionDetail>(url, body);
      navigate(`/admissions/${adm.id}?tab=sections`, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save.");
    } finally {
      setBusy(false);
    }
  };

  if (!options) return null;
  const duplicate = uhidCheck?.exists && !linkExisting && !confirmDifferent;

  return (
    <div>
      <PageTitle title="Add Patient" subtitle="Step 1 of 2: patient and admission details. Next you add the clinical notes." />
      <form onSubmit={submit}>
        <Card className="space-y-5">
          {error && <Alert>{error}</Alert>}
          <section>
            <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">Patient</h2>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Field label="UHID / MRN" hint="Hospital patient number (optional)">
                {(id) => <input id={id} className={inputClass} value={f.uhid} onChange={set("uhid")} onBlur={checkUhid} maxLength={64} />}
              </Field>
              <Field label="Name" required>
                {(id) => <input id={id} className={inputClass} value={f.name} onChange={set("name")} required maxLength={128} disabled={linkExisting && !!uhidCheck?.patient} />}
              </Field>
              <Field label="Age" required>
                {(id) => <input id={id} type="number" min={0} max={130} className={inputClass} value={f.age} onChange={set("age")} required />}
              </Field>
              <Field label="Gender" required>
                {(id) => (
                  <select id={id} className={inputClass} value={f.gender} onChange={set("gender")} required>
                    <option value="">Select…</option>
                    {options.genders.map((g) => (
                      <option key={g}>{g}</option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label="Contact number">
                {(id) => <input id={id} type="tel" className={inputClass} value={f.contact} onChange={set("contact")} maxLength={32} />}
              </Field>
            </div>
            {duplicate && (
              <div className="mt-3">
                <Alert kind="warning">
                  <p className="font-medium">A patient with this UHID already exists{uhidCheck?.patient ? `: ${uhidCheck.patient.name}, ${uhidCheck.patient.age} y, ${uhidCheck.patient.gender}` : ""}.</p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Button type="button" variant="secondary" onClick={useExisting}>
                      Use existing patient (new admission)
                    </Button>
                    <Button type="button" variant="ghost" onClick={() => setConfirmDifferent(true)}>
                      It's a different person
                    </Button>
                  </div>
                </Alert>
              </div>
            )}
            {linkExisting && <p className="mt-2 text-sm text-emerald-700">This admission will be added to the existing patient record.</p>}
          </section>

          <section>
            <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">Admission</h2>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Field label="Type of admission" required>
                {(id) => (
                  <select id={id} className={inputClass} value={f.admission_type} onChange={set("admission_type")} required>
                    <option value="">Select…</option>
                    {options.admission_types.map((t) => (
                      <option key={t}>{t}</option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label="Bed No">
                {(id) => <input id={id} className={inputClass} value={f.bed_no} onChange={set("bed_no")} maxLength={32} />}
              </Field>
              <Field label="Severity" required>
                {(id) => (
                  <select id={id} className={inputClass} value={f.severity} onChange={set("severity")} required>
                    <option value="">Select…</option>
                    {options.severities.map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label="Admitted on" required>
                {(id) => <input id={id} type="datetime-local" className={inputClass} value={f.admitted_at} onChange={set("admitted_at")} required />}
              </Field>
            </div>
          </section>

          <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
            <Button type="button" variant="secondary" onClick={() => navigate(-1)}>
              Cancel
            </Button>
            <Button type="submit" loading={busy} disabled={!!duplicate}>
              Save and add clinical notes →
            </Button>
          </div>
        </Card>
      </form>
    </div>
  );
}
