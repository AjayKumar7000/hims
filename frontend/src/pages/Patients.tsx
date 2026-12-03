import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Search, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { AdmissionListItem, AdmissionStatus } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Badge, Button, Card, inputClass, PageTitle, Spinner } from "../components/ui";
import { fmtDateTime, SEVERITY_COLOR, STATUS_COLOR, STATUS_LABEL } from "../lib/format";

interface Filters {
  q: string;
  admission_type: string;
  severity: string;
  status: string;
  date_from: string;
  date_to: string;
}
const EMPTY: Filters = { q: "", admission_type: "", severity: "", status: "", date_from: "", date_to: "" };

function useDebounced<T>(value: T, ms = 350) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function PatientsPage() {
  const { options } = useAuth();
  const navigate = useNavigate();
  const [filters, setFilters] = useState<Filters>(() => {
    try {
      return { ...EMPTY, ...JSON.parse(sessionStorage.getItem("hims_patient_filters") || "{}"), q: "" };
    } catch {
      return EMPTY;
    }
  });
  const [page, setPage] = useState(1);
  const debounced = useDebounced(filters);

  useEffect(() => {
    // Remember filters for this tab only — but never the search text (could be a name).
    try {
      sessionStorage.setItem("hims_patient_filters", JSON.stringify({ ...filters, q: "" }));
    } catch {
      /* storage unavailable */
    }
    setPage(1);
  }, [filters]);

  const q = useQuery({
    queryKey: ["admissions", debounced, page],
    queryFn: () =>
      api.post<{ items: AdmissionListItem[]; total: number; page_size: number }>("/api/admissions/search", {
        q: debounced.q || null,
        admission_type: debounced.admission_type || null,
        severity: debounced.severity || null,
        status: debounced.status || null,
        date_from: debounced.date_from ? new Date(debounced.date_from + "T00:00:00").toISOString() : null,
        date_to: debounced.date_to ? new Date(debounced.date_to + "T23:59:59").toISOString() : null,
        page,
        page_size: 20,
      }),
    placeholderData: keepPreviousData,
  });

  const set = (k: keyof Filters) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setFilters({ ...filters, [k]: e.target.value });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;

  return (
    <div>
      <PageTitle
        title="Patients"
        subtitle={q.data ? `${q.data.total} admission(s)` : undefined}
        actions={
          <Button onClick={() => navigate("/patients/new")}>
            <UserPlus className="h-4 w-4" /> Add Patient
          </Button>
        }
      />
      <Card className="mb-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <div className="relative sm:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input aria-label="Search" placeholder="Name, UHID or bed no" className={inputClass + " pl-9"} value={filters.q} onChange={set("q")} />
          </div>
          <select aria-label="Admission type" className={inputClass} value={filters.admission_type} onChange={set("admission_type")}>
            <option value="">All types</option>
            {options?.admission_types.map((t) => <option key={t}>{t}</option>)}
          </select>
          <select aria-label="Severity" className={inputClass} value={filters.severity} onChange={set("severity")}>
            <option value="">All severities</option>
            {options?.severities.map((t) => <option key={t}>{t}</option>)}
          </select>
          <select aria-label="Status" className={inputClass} value={filters.status} onChange={set("status")}>
            <option value="">All statuses</option>
            {(Object.keys(STATUS_LABEL) as AdmissionStatus[]).map((s) => (
              <option key={s} value={s}>
                {STATUS_LABEL[s]}
              </option>
            ))}
          </select>
          <div className="flex gap-2">
            <input aria-label="Admitted from" type="date" className={inputClass} value={filters.date_from} onChange={set("date_from")} />
            <input aria-label="Admitted to" type="date" className={inputClass} value={filters.date_to} onChange={set("date_to")} />
          </div>
        </div>
        {JSON.stringify(filters) !== JSON.stringify(EMPTY) && (
          <button className="mt-2 text-xs text-brand-700 hover:underline" onClick={() => setFilters(EMPTY)}>
            Clear filters
          </button>
        )}
      </Card>

      {q.isLoading && <Spinner />}
      {q.isError && <Alert>{(q.error as Error).message}</Alert>}
      {q.data && q.data.items.length === 0 && (
        <Card className="text-center text-sm text-slate-500">No patients found.</Card>
      )}
      {q.data && q.data.items.length > 0 && (
        <>
          {/* Table on larger screens */}
          <div className="hidden overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200 md:block">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3">Patient</th>
                  <th className="px-4 py-3">UHID</th>
                  <th className="px-4 py-3">Type / Bed</th>
                  <th className="px-4 py-3">Severity</th>
                  <th className="px-4 py-3">Admitted</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {q.data.items.map((a) => (
                  <tr key={a.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/admissions/${a.id}`)}>
                    <td className="px-4 py-3">
                      <Link to={`/admissions/${a.id}`} className="font-medium text-slate-900 hover:text-brand-700" onClick={(e) => e.stopPropagation()}>
                        {a.patient.name}
                      </Link>
                      <div className="text-xs text-slate-500">
                        {a.patient.age} y · {a.patient.gender}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{a.patient.uhid || "—"}</td>
                    <td className="px-4 py-3 text-slate-600">
                      {a.admission_type} {a.bed_no && `· ${a.bed_no}`}
                    </td>
                    <td className="px-4 py-3">
                      <Badge className={SEVERITY_COLOR[a.severity] ?? "bg-slate-100"}>{a.severity}</Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{fmtDateTime(a.admitted_at)}</td>
                    <td className="px-4 py-3">
                      <Badge className={STATUS_COLOR[a.status]}>{STATUS_LABEL[a.status]}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {/* Cards on phones */}
          <ul className="space-y-2 md:hidden">
            {q.data.items.map((a) => (
              <li key={a.id}>
                <Link to={`/admissions/${a.id}`} className="block rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="font-medium text-slate-900">{a.patient.name}</div>
                      <div className="text-xs text-slate-500">
                        {a.patient.age} y · {a.patient.gender} {a.patient.uhid && `· ${a.patient.uhid}`}
                      </div>
                    </div>
                    <Badge className={STATUS_COLOR[a.status]}>{STATUS_LABEL[a.status]}</Badge>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                    <span>
                      {a.admission_type} {a.bed_no && `· Bed ${a.bed_no}`}
                    </span>
                    <Badge className={SEVERITY_COLOR[a.severity] ?? "bg-slate-100"}>{a.severity}</Badge>
                    <span>{fmtDateTime(a.admitted_at)}</span>
                  </div>
                </Link>
              </li>
            ))}
          </ul>
          {pages > 1 && (
            <div className="mt-4 flex items-center justify-center gap-3 text-sm">
              <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                Previous
              </Button>
              <span className="text-slate-600">
                Page {page} of {pages}
              </span>
              <Button variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                Next
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
