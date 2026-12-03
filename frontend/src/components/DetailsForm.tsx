import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import type { AdmissionDetail, AdmissionStatus } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { fromLocalInput, STATUS_LABEL, toLocalInput } from "../lib/format";
import { Alert, Button, Card, Field, inputClass } from "./ui";

function fromAdmission(a: AdmissionDetail) {
  return {
    name: a.patient.name,
    age: String(a.patient.age),
    gender: a.patient.gender,
    uhid: a.patient.uhid ?? "",
    contact: a.patient.contact ?? "",
    admission_type: a.admission_type,
    bed_no: a.bed_no,
    severity: a.severity,
    admitted_at: toLocalInput(a.admitted_at),
    discharged_at: toLocalInput(a.discharged_at),
    condition_at_discharge: a.condition_at_discharge ?? "",
    follow_up_date: a.follow_up_date ?? "",
    follow_up_with: a.follow_up_with ?? "",
    status: a.status,
  };
}

export function DetailsForm({ admission, editable }: { admission: AdmissionDetail; editable: boolean }) {
  const { options } = useAuth();
  const qc = useQueryClient();
  const [f, setF] = useState(() => fromAdmission(admission));
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "error" | "success" | "warning"; text: string } | null>(null);

  useEffect(() => {
    if (!dirty) setF(fromAdmission(admission));
  }, [admission, dirty]);

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setF({ ...f, [k]: e.target.value });
    setDirty(true);
    setMsg(null);
  };
  const disabled = !editable || admission.locked;
  const statusDisabled = !editable || admission.locked;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await api.patch(`/api/admissions/${admission.id}`, {
        version: admission.version,
        patient_version: admission.patient.version,
        patient: { name: f.name, age: Number(f.age), gender: f.gender, uhid: f.uhid || null, contact: f.contact || null },
        admission_type: f.admission_type,
        bed_no: f.bed_no,
        severity: f.severity,
        admitted_at: fromLocalInput(f.admitted_at),
        discharged_at: fromLocalInput(f.discharged_at),
        condition_at_discharge: f.condition_at_discharge || null,
        follow_up_date: f.follow_up_date || null,
        follow_up_with: f.follow_up_with || null,
        status: f.status !== admission.status ? f.status : null,
      });
      setDirty(false);
      setMsg({ kind: "success", text: "Saved." });
      await qc.invalidateQueries({ queryKey: ["admission", admission.id] });
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setMsg({ kind: "warning", text: "These details were changed on another device. The latest version has been loaded — re-enter your change if still needed." });
        setDirty(false);
        await qc.invalidateQueries({ queryKey: ["admission", admission.id] });
      } else setMsg({ kind: "error", text: err instanceof ApiError ? err.message : "Could not save." });
    } finally {
      setBusy(false);
    }
  };

  if (!options) return null;
  const select = (k: keyof typeof f, values: string[], required = true) => (id: string) => (
    <select id={id} className={inputClass} value={f[k]} onChange={set(k)} disabled={disabled} required={required}>
      {!required && <option value="">—</option>}
      {/* keep a legacy value visible even if the admin removed it from the list */}
      {f[k] && !values.includes(f[k]) && <option>{f[k]}</option>}
      {values.map((v) => (
        <option key={v}>{v}</option>
      ))}
    </select>
  );

  return (
    <form onSubmit={submit} className="space-y-4">
      <Card className="space-y-4">
        <h3 className="font-semibold text-slate-900">Patient</h3>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Name" required>{(id) => <input id={id} className={inputClass} value={f.name} onChange={set("name")} disabled={disabled} required />}</Field>
          <Field label="Age" required>{(id) => <input id={id} type="number" min={0} max={130} className={inputClass} value={f.age} onChange={set("age")} disabled={disabled} required />}</Field>
          <Field label="Gender" required>{select("gender", options.genders)}</Field>
          <Field label="UHID / MRN">{(id) => <input id={id} className={inputClass} value={f.uhid} onChange={set("uhid")} disabled={disabled} />}</Field>
          <Field label="Contact number">{(id) => <input id={id} type="tel" className={inputClass} value={f.contact} onChange={set("contact")} disabled={disabled} />}</Field>
        </div>
      </Card>
      <Card className="space-y-4">
        <h3 className="font-semibold text-slate-900">Admission</h3>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Type of admission" required>{select("admission_type", options.admission_types)}</Field>
          <Field label="Bed No">{(id) => <input id={id} className={inputClass} value={f.bed_no} onChange={set("bed_no")} disabled={disabled} />}</Field>
          <Field label="Severity" required>{select("severity", options.severities)}</Field>
          <Field label="Status">
            {(id) => (
              <select id={id} className={inputClass} value={f.status} onChange={set("status")} disabled={statusDisabled}>
                {(["DRAFT", "IN_PROGRESS", "READY_FOR_REVIEW"] as AdmissionStatus[]).map((s) => (
                  <option key={s} value={s}>{STATUS_LABEL[s]}</option>
                ))}
                {admission.locked && <option value={admission.status}>{STATUS_LABEL[admission.status]}</option>}
              </select>
            )}
          </Field>
          <Field label="Admitted on" required>{(id) => <input id={id} type="datetime-local" className={inputClass} value={f.admitted_at} onChange={set("admitted_at")} disabled={disabled} required />}</Field>
        </div>
      </Card>
      <Card className="space-y-4">
        <h3 className="font-semibold text-slate-900">Discharge</h3>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Discharge date / time">{(id) => <input id={id} type="datetime-local" className={inputClass} value={f.discharged_at} onChange={set("discharged_at")} disabled={disabled} />}</Field>
          <Field label="Condition at discharge">{select("condition_at_discharge", options.discharge_conditions, false)}</Field>
          <Field label="Follow-up date">{(id) => <input id={id} type="date" className={inputClass} value={f.follow_up_date} onChange={set("follow_up_date")} disabled={disabled} />}</Field>
          <Field label="Follow-up with (doctor / department)">{(id) => <input id={id} className={inputClass} value={f.follow_up_with} onChange={set("follow_up_with")} disabled={disabled} maxLength={200} />}</Field>
        </div>
      </Card>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {!disabled && (
        <div className="flex justify-end gap-2">
          {dirty && (
            <Button type="button" variant="secondary" onClick={() => { setF(fromAdmission(admission)); setDirty(false); }}>
              Undo changes
            </Button>
          )}
          <Button type="submit" loading={busy} disabled={!dirty}>
            Save details
          </Button>
        </div>
      )}
    </form>
  );
}
