import { useQuery } from "@tanstack/react-query";
import { Download, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import type { AuditRow } from "../../api/types";
import { Alert, Badge, Button, buttonClass, Card, inputClass, PageTitle, Spinner } from "../../components/ui";
import { fmtDateTime } from "../../lib/format";

export function AdminAuditPage() {
  const [action, setAction] = useState("");
  const [targetId, setTargetId] = useState("");
  const [page, setPage] = useState(1);
  const [check, setCheck] = useState<{ ok: boolean; rows_checked: number; first_bad_row_id: number | null } | null>(null);

  const params = new URLSearchParams({ page: String(page), page_size: "50" });
  if (action) params.set("action", action);
  if (targetId) params.set("target_id", targetId);
  const q = useQuery({ queryKey: ["audit", action, targetId, page], queryFn: () => api.get<{ items: AuditRow[] }>(`/api/admin/audit?${params}`) });

  return (
    <div>
      <PageTitle
        title="Audit log"
        subtitle="Every sign-in, view, change and export. Entries cannot be edited or deleted."
        actions={
          <>
            <Button variant="secondary" onClick={async () => setCheck(await api.get("/api/admin/audit/verify"))}>
              <ShieldCheck className="h-4 w-4" /> Check integrity
            </Button>
            <a className={buttonClass("secondary")} href="/api/admin/audit/export">
              <Download className="h-4 w-4" /> Export CSV
            </a>
          </>
        }
      />
      {check && (
        <div className="mb-3">
          <Alert kind={check.ok ? "success" : "error"}>
            {check.ok
              ? `All ${check.rows_checked} entries are intact.`
              : `Tampering detected at entry #${check.first_bad_row_id}. Contact your security team.`}
          </Alert>
        </div>
      )}
      <Card className="mb-3 grid gap-3 sm:grid-cols-3">
        <input aria-label="Action" placeholder="Action, e.g. auth.login" className={inputClass} value={action} onChange={(e) => { setAction(e.target.value.trim()); setPage(1); }} />
        <input aria-label="Target id" placeholder="Target id" className={inputClass} value={targetId} onChange={(e) => { setTargetId(e.target.value.trim()); setPage(1); }} />
      </Card>
      {q.isLoading && <Spinner />}
      {q.data && (
        <div className="overflow-x-auto rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">#</th>
                <th className="px-3 py-2">When</th>
                <th className="px-3 py-2">Who</th>
                <th className="px-3 py-2">Action</th>
                <th className="px-3 py-2">Target</th>
                <th className="px-3 py-2">IP</th>
                <th className="px-3 py-2">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.items.map((r) => (
                <tr key={r.id} className={r.success ? "" : "bg-red-50"}>
                  <td className="px-3 py-2 text-slate-400">{r.id}</td>
                  <td className="whitespace-nowrap px-3 py-2">{fmtDateTime(r.at)}</td>
                  <td className="px-3 py-2 font-mono text-xs">{r.actor ?? "—"}</td>
                  <td className="px-3 py-2">
                    <Badge className={r.success ? "bg-slate-100 text-slate-700" : "bg-red-100 text-red-800"}>{r.action}</Badge>
                  </td>
                  <td className="px-3 py-2 font-mono text-xs text-slate-500">{r.target_type ? `${r.target_type}:${r.target_id?.slice(0, 8)}` : "—"}</td>
                  <td className="px-3 py-2 text-xs text-slate-500">{r.ip}</td>
                  <td className="max-w-xs truncate px-3 py-2 text-xs text-slate-500" title={r.details ? JSON.stringify(r.details) : ""}>
                    {r.details ? JSON.stringify(r.details) : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="mt-3 flex justify-center gap-2">
        <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Newer</Button>
        <Button variant="secondary" disabled={(q.data?.items.length ?? 0) < 50} onClick={() => setPage(page + 1)}>Older</Button>
      </div>
    </div>
  );
}
