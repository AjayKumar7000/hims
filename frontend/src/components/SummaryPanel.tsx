import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BadgeCheck, FileDown, Lock, PencilLine, Sparkles, LogOut as DischargeIcon } from "lucide-react";
import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { AdmissionDetail, AiDraft, Medication, SummaryPreview } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { fmtDate, fmtDateTime } from "../lib/format";
import { AiDraftDialog } from "./AiDraftDialog";
import { Alert, Badge, Button, buttonClass, Card, Modal, Spinner } from "./ui";

function MedRows({ rows }: { rows: Medication[] }) {
  if (!rows.length) return null;
  return (
    <div className="-mx-4 overflow-x-auto px-4">
      <table className="mt-2 min-w-full text-sm">
        <thead className="bg-brand-700 text-left text-xs text-white">
          <tr>{["#", "Medicine", "Dose", "Route", "Frequency", "Duration", "Notes"].map((h) => <th key={h} className="px-2 py-1">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((m, i) => (
            <tr key={i}>
              <td className="px-2 py-1">{i + 1}</td>
              <td className="px-2 py-1">{m.drug}</td>
              <td className="px-2 py-1">{m.dose}</td>
              <td className="px-2 py-1">{m.route}</td>
              <td className="px-2 py-1">{m.frequency}</td>
              <td className="px-2 py-1">{m.duration}</td>
              <td className="px-2 py-1">{m.notes}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function SummaryPanel({ admission, editable }: { admission: AdmissionDetail; editable: boolean }) {
  const qc = useQueryClient();
  const preview = useQuery({
    queryKey: ["preview", admission.id, admission.version, admission.sections.map((s) => s.version).join(","), admission.medications],
    queryFn: () => api.get<SummaryPreview>(`/api/admissions/${admission.id}/summary/preview`),
  });
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { options } = useAuth();
  const [aiBusy, setAiBusy] = useState(false);
  const [aiDraft, setAiDraft] = useState<AiDraft | null>(null);

  const runAiDraft = async () => {
    // A finalised summary is read-only, so applying AI suggestions needs it unlocked (same as Amend).
    if (admission.locked && !confirm(
      "This summary is finalised. To apply AI suggestions it will be unlocked for corrections. " +
      "Finalising again creates a new version; the old one is kept. Continue?")) return;
    setAiBusy(true);
    setError(null);
    try {
      if (admission.locked) {
        await api.post(`/api/admissions/${admission.id}/summary/amend`);
        await qc.invalidateQueries({ queryKey: ["admission", admission.id] });
      }
      setAiDraft(await api.post<AiDraft>(`/api/admissions/${admission.id}/summary/ai-draft`));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The AI draft failed.");
    } finally {
      setAiBusy(false);
    }
  };

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: ["admission", admission.id] });
      setConfirmOpen(false);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Action failed.");
    } finally {
      setBusy(false);
    }
  };

  const finalise = () =>
    act(() => api.post(`/api/admissions/${admission.id}/summary/finalise`, { version: admission.version, acknowledge_incomplete: ack }));

  const checklist = preview.data?.checklist ?? [];
  const c = preview.data?.content;
  const current = admission.summaries.find((s) => s.status === "FINAL");

  return (
    <div className="space-y-4">
      {/* Actions */}
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          {admission.locked ? (
            <Badge className="bg-emerald-100 text-emerald-800">
              <Lock className="mr-1 h-3 w-3" /> Finalised — read-only
            </Badge>
          ) : (
            <Badge className="bg-amber-100 text-amber-800">Draft — not yet finalised</Badge>
          )}
          <div className="ml-auto flex flex-wrap gap-2">
            <a className={buttonClass("secondary")} href={`/api/admissions/${admission.id}/summary/draft.pdf`} target="_blank" rel="noreferrer">
              <FileDown className="h-4 w-4" /> Draft PDF
            </a>
            {current && (
              <a className={buttonClass("primary")} href={`/api/summaries/${current.id}/pdf`} target="_blank" rel="noreferrer">
                <FileDown className="h-4 w-4" /> Final PDF (v{current.version_no})
              </a>
            )}
            {editable && options?.ai_summary_agent_enabled && (
              <Button variant="secondary" loading={aiBusy} onClick={runAiDraft} title="The local AI model reads all sections and rewrites them as proper sentences for you to review">
                <Sparkles className="h-4 w-4" /> {aiBusy ? "AI is writing…" : "Generate summary with AI"}
              </Button>
            )}
            {editable && !admission.locked && (
              <Button onClick={() => { setAck(false); setConfirmOpen(true); }}>
                <BadgeCheck className="h-4 w-4" /> Finalise summary
              </Button>
            )}
            {editable && admission.locked && (
              <Button variant="secondary" loading={busy} onClick={() => confirm("Unlock to make corrections? Finalising again will create a new version; the old one is kept.") && act(() => api.post(`/api/admissions/${admission.id}/summary/amend`))}>
                <PencilLine className="h-4 w-4" /> Amend
              </Button>
            )}
            {editable && admission.status === "FINALISED" && (
              <Button variant="secondary" loading={busy} onClick={() => confirm("Mark this patient as discharged?") && act(() => api.post(`/api/admissions/${admission.id}/discharge`))}>
                <DischargeIcon className="h-4 w-4" /> Mark discharged
              </Button>
            )}
          </div>
        </div>
        {error && <Alert>{error}</Alert>}
        {aiBusy && <Spinner label="The local AI model is writing the summary. On this server it can take 5–15 minutes — keep this page open…" />}
        {!admission.locked && checklist.length > 0 && (
          <div className="rounded-lg bg-amber-50 p-3 ring-1 ring-amber-200">
            <p className="mb-1 flex items-center gap-2 text-sm font-medium text-amber-900">
              <AlertTriangle className="h-4 w-4" /> Before finalising, check:
            </p>
            <ul className="list-disc space-y-0.5 pl-6 text-sm text-amber-900">
              {checklist.map((i) => <li key={i.code + (i.section ?? "")}>{i.message}</li>)}
            </ul>
          </div>
        )}
        {admission.summaries.length > 0 && (
          <div>
            <h4 className="mb-1 text-sm font-semibold text-slate-700">Versions</h4>
            <ul className="divide-y divide-slate-100 text-sm">
              {admission.summaries.map((s) => (
                <li key={s.id} className="flex flex-wrap items-center gap-2 py-1.5">
                  <span className="font-medium">v{s.version_no}</span>
                  <Badge className={s.status === "FINAL" ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-600"}>{s.status === "FINAL" ? "Current" : "Superseded"}</Badge>
                  <span className="text-slate-500">{fmtDateTime(s.finalised_at)} by {s.finalised_by_name}</span>
                  <span className="font-mono text-xs text-slate-400">ID {s.verification_code}</span>
                  <a className="ml-auto text-brand-700 hover:underline" href={`/api/summaries/${s.id}/pdf`} target="_blank" rel="noreferrer">PDF</a>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      {/* Preview */}
      {preview.isLoading && <Spinner label="Building preview…" />}
      {c && (
        <Card className="space-y-3">
          <div className="border-b-2 border-brand-700 pb-2">
            <div className="text-lg font-bold text-brand-700">{c.hospital.name}</div>
            <div className="text-xs text-slate-500">{[c.hospital.address, c.hospital.phone, c.hospital.email].filter(Boolean).join(" · ")}</div>
          </div>
          <h2 className="text-center text-base font-bold tracking-wide">DISCHARGE SUMMARY {!admission.locked && <span className="text-red-600">(DRAFT)</span>}</h2>
          <dl className="grid grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
            {[
              ["Patient", c.patient.name],
              ["UHID / MRN", c.patient.uhid || "—"],
              ["Age / Gender", `${c.patient.age} y / ${c.patient.gender}`],
              ["Admission type / Bed", `${c.admission.type}${c.admission.bed_no ? " / " + c.admission.bed_no : ""}`],
              ["Admitted", fmtDateTime(c.admission.admitted_at)],
              ["Discharged", fmtDateTime(c.admission.discharged_at)],
              ["Severity on admission", c.admission.severity],
              ["Condition at discharge", c.admission.condition_at_discharge || "—"],
            ].map(([k, v]) => (
              <div key={k} className="flex gap-2">
                <dt className="w-40 shrink-0 text-slate-500">{k}</dt>
                <dd className="font-medium text-slate-900">{v}</dd>
              </div>
            ))}
          </dl>
          {c.sections.map((s, i) => {
            const showGroup = s.group && c.sections[i - 1]?.group !== s.group;
            return (
              <div key={s.key}>
                {showGroup && <h3 className="mt-3 border-b border-slate-200 text-sm font-bold text-brand-700">{s.group}</h3>}
                <h4 className={s.group ? "mt-2 text-sm font-semibold text-slate-700" : "mt-3 border-b border-slate-200 text-sm font-bold text-brand-700"}>{s.title}</h4>
                {s.text.trim() ? <p className="whitespace-pre-wrap text-sm text-slate-800">{s.text}</p> : <p className="text-sm italic text-slate-400">Not recorded</p>}
                {s.key === "drug_history" && <MedRows rows={c.medications.history} />}
                {s.key === "post_discharge_instructions" && c.medications.discharge.length > 0 && (
                  <>
                    <h4 className="mt-2 text-sm font-semibold text-slate-700">Discharge medications</h4>
                    <MedRows rows={c.medications.discharge} />
                  </>
                )}
              </div>
            );
          })}
          <div>
            <h4 className="mt-3 border-b border-slate-200 text-sm font-bold text-brand-700">Follow-up</h4>
            <p className="text-sm">
              {fmtDate(c.admission.follow_up_date)} {c.admission.follow_up_with && `· ${c.admission.follow_up_with}`}
            </p>
          </div>
          <div className="pt-4 text-right text-sm">
            <div className="font-semibold">{c.doctor.name}</div>
            <div className="text-slate-500">Doctor ID: {c.doctor.doctor_id}</div>
          </div>
        </Card>
      )}

      <AiDraftDialog
        admissionId={admission.id}
        draft={aiDraft}
        onClose={() => setAiDraft(null)}
        onSaved={() => qc.invalidateQueries({ queryKey: ["admission", admission.id] })}
      />

      <Modal open={confirmOpen} onClose={() => setConfirmOpen(false)} title="Finalise discharge summary">
        <div className="space-y-3 text-sm">
          <p>
            Finalising locks the summary and records you as the reviewing doctor. You can still make corrections later with <b>Amend</b>,
            which creates a new version; this version is always kept.
          </p>
          {checklist.length > 0 && (
            <>
              <Alert kind="warning">
                <ul className="list-disc pl-5">{checklist.map((i) => <li key={i.code + (i.section ?? "")}>{i.message}</li>)}</ul>
              </Alert>
              <label className="flex items-start gap-2">
                <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-slate-300 text-brand-700" checked={ack} onChange={(e) => setAck(e.target.checked)} />
                <span>I have reviewed these points and want to finalise anyway.</span>
              </label>
            </>
          )}
          {error && <Alert>{error}</Alert>}
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setConfirmOpen(false)}>Cancel</Button>
            <Button onClick={finalise} loading={busy} disabled={checklist.length > 0 && !ack}>Finalise</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
