import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Lock } from "lucide-react";
import { useEffect } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { AdmissionDetail } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { DetailsForm } from "../components/DetailsForm";
import { MedicationTable } from "../components/MedicationTable";
import { SectionEditor } from "../components/SectionEditor";
import { SummaryPanel } from "../components/SummaryPanel";
import { Alert, Badge, cx, Spinner } from "../components/ui";
import { fmtDateTime, SEVERITY_COLOR, STATUS_COLOR, STATUS_LABEL } from "../lib/format";

const TABS = [
  { key: "sections", label: "Clinical notes" },
  { key: "medicines", label: "Medicines" },
  { key: "details", label: "Details" },
  { key: "summary", label: "Discharge summary" },
] as const;

/** Live updates: the server pushes a "changed" event when anything on this
 * admission changes (OCR finished, another device saved…). */
function useLiveUpdates(id: string | undefined) {
  const qc = useQueryClient();
  useEffect(() => {
    if (!id || typeof EventSource === "undefined") return;
    const es = new EventSource(`/api/admissions/${id}/events`);
    es.addEventListener("changed", () => qc.invalidateQueries({ queryKey: ["admission", id] }));
    return () => es.close();
  }, [id, qc]);
}

export function AdmissionPage() {
  const { id } = useParams();
  const { user, options } = useAuth();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as (typeof TABS)[number]["key"]) || "sections";
  useLiveUpdates(id);

  const q = useQuery({
    queryKey: ["admission", id],
    queryFn: () => api.get<AdmissionDetail>(`/api/admissions/${id}`),
    // Poll gently while OCR is running, as a fallback to live updates.
    refetchInterval: (query) =>
      query.state.data?.attachments.some((a) => a.status === "QUEUED" || a.status === "PROCESSING") ? 5000 : false,
  });

  if (q.isLoading) return <Spinner />;
  if (q.isError || !q.data) return <Alert>{(q.error as Error)?.message ?? "Not found."}</Alert>;
  const a = q.data;
  const editable = a.doctor_id === user?.doctor_id;
  const locked = a.locked || !editable;

  // Group sub-sections (e.g. the three parts of "Brief history…") under one heading.
  const sectionDefs = options?.sections ?? a.sections.map((s) => ({ key: s.key, title: s.title, group: s.group }));

  return (
    <div>
      <Link to="/patients" className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-brand-700">
        <ArrowLeft className="h-4 w-4" /> Patients
      </Link>

      <div className="mb-4 rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h1 className="text-xl font-semibold text-slate-900">{a.patient.name}</h1>
            <p className="text-sm text-slate-500">
              {a.patient.age} y · {a.patient.gender}
              {a.patient.uhid && ` · UHID ${a.patient.uhid}`}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge className={STATUS_COLOR[a.status]}>{STATUS_LABEL[a.status]}</Badge>
            <Badge className={SEVERITY_COLOR[a.severity] ?? "bg-slate-100"}>{a.severity}</Badge>
          </div>
        </div>
        <p className="mt-2 text-sm text-slate-600">
          {a.admission_type}
          {a.bed_no && ` · Bed ${a.bed_no}`} · Admitted {fmtDateTime(a.admitted_at)} · {a.doctor_name}
        </p>
        {a.locked && (
          <p className="mt-2 flex items-center gap-1 text-sm text-emerald-700">
            <Lock className="h-4 w-4" /> Finalised. Use “Amend” on the Discharge summary tab to make corrections.
          </p>
        )}
        {!editable && <p className="mt-2 text-sm text-slate-500">Read-only: this patient belongs to {a.doctor_name}.</p>}
      </div>

      <div className="mb-4 flex gap-1 overflow-x-auto rounded-xl bg-white p-1 shadow-sm ring-1 ring-slate-200" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => setParams({ tab: t.key }, { replace: true })}
            className={cx(
              "whitespace-nowrap rounded-lg px-4 py-2 text-sm font-medium",
              tab === t.key ? "bg-brand-700 text-white" : "text-slate-600 hover:bg-slate-100",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "sections" && (
        <div className="space-y-4">
          {sectionDefs.map((def, i) => {
            const section = a.sections.find((s) => s.key === def.key);
            if (!section) return null;
            const groupStart = def.group && sectionDefs[i - 1]?.group !== def.group;
            const number = new Set(sectionDefs.slice(0, i + 1).map((d) => d.group ?? d.key)).size;
            return (
              <div key={def.key}>
                {groupStart && (
                  <h2 className="mb-2 mt-6 text-base font-semibold text-brand-700">
                    {number}. {def.group}
                  </h2>
                )}
                <div className={def.group ? "ml-0 sm:ml-4" : ""}>
                  {!def.group && <div className="mb-1 text-xs font-semibold text-brand-700">Section {number}</div>}
                  <SectionEditor
                    admissionId={a.id}
                    section={section}
                    attachments={a.attachments.filter((x) => x.section_key === def.key)}
                    locked={locked}
                    aiEnabled={!!options?.ai_tidy_enabled}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}

      {tab === "medicines" && (
        <div className="space-y-4">
          <MedicationTable admissionId={a.id} listType="HISTORY" title="Drug history" rows={a.medications.HISTORY} locked={locked} />
          <MedicationTable admissionId={a.id} listType="DISCHARGE" title="Discharge medications" rows={a.medications.DISCHARGE} locked={locked} />
        </div>
      )}

      {tab === "details" && <DetailsForm admission={a} editable={editable} />}
      {tab === "summary" && <SummaryPanel admission={a} editable={editable} />}
    </div>
  );
}
