import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, XCircle } from "lucide-react";
import { useParams } from "react-router-dom";
import { api } from "../api/client";
import { Alert, Spinner } from "../components/ui";
import { fmtDateTime } from "../lib/format";
import { AuthShell } from "./Login";

interface VerifyResult {
  valid: boolean;
  message?: string;
  superseded?: boolean;
  version?: number;
  finalised_at?: string;
  doctor_name?: string;
  doctor_id?: string;
  hospital?: string;
  patient_initials?: string;
}

/** Public page reached by scanning the QR code on a printed summary. */
export function VerifyPage() {
  const { code = "" } = useParams();
  const q = useQuery({ queryKey: ["verify", code], queryFn: () => api.get<VerifyResult>(`/api/public/verify/${encodeURIComponent(code)}`) });
  const r = q.data;
  return (
    <AuthShell title="Verify discharge summary">
      {q.isLoading && <Spinner />}
      {q.isError && <Alert>Could not check this code right now.</Alert>}
      {r && !r.valid && (
        <div className="flex items-start gap-3 text-red-700">
          <XCircle className="h-6 w-6 shrink-0" />
          <p>{r.message}</p>
        </div>
      )}
      {r?.valid && (
        <div className="space-y-3">
          <div className="flex items-center gap-2 font-semibold text-emerald-700">
            <CheckCircle2 className="h-6 w-6" /> Genuine summary issued by {r.hospital}
          </div>
          {r.superseded && <Alert kind="warning">A newer version of this summary exists. Ask the hospital for the latest copy.</Alert>}
          <dl className="space-y-1 text-sm">
            <div className="flex gap-2"><dt className="w-32 text-slate-500">Patient initials</dt><dd>{r.patient_initials}</dd></div>
            <div className="flex gap-2"><dt className="w-32 text-slate-500">Version</dt><dd>{r.version}</dd></div>
            <div className="flex gap-2"><dt className="w-32 text-slate-500">Finalised</dt><dd>{fmtDateTime(r.finalised_at)}</dd></div>
            <div className="flex gap-2"><dt className="w-32 text-slate-500">Doctor</dt><dd>{r.doctor_name} ({r.doctor_id})</dd></div>
          </dl>
          <p className="text-xs text-slate-500">For privacy, no clinical details are shown here.</p>
        </div>
      )}
    </AuthShell>
  );
}
