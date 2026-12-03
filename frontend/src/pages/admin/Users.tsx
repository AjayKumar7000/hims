import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError } from "../../api/client";
import type { User, UserStatus } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { Alert, Badge, Button, Card, cx, Field, inputClass, Modal, PageTitle, Spinner } from "../../components/ui";
import { fmtDateTime } from "../../lib/format";

const TABS: { key: UserStatus; label: string }[] = [
  { key: "PENDING", label: "Waiting for approval" },
  { key: "APPROVED", label: "Approved" },
  { key: "SUSPENDED", label: "Suspended" },
  { key: "REJECTED", label: "Rejected" },
];

type ReasonAction = { user: User; action: "reject" | "suspend" } | null;

export function AdminUsersPage() {
  const qc = useQueryClient();
  const { user: me } = useAuth();
  const [tab, setTab] = useState<UserStatus>("PENDING");
  const [reasonFor, setReasonFor] = useState<ReasonAction>(null);
  const [reason, setReason] = useState("");
  const [tempPw, setTempPw] = useState<{ user: User; password: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const users = useQuery({ queryKey: ["admin-users", tab], queryFn: () => api.get<User[]>(`/api/admin/users?status_filter=${tab}`) });
  const counts = useQuery({ queryKey: ["user-counts"], queryFn: () => api.get<Record<string, number>>("/api/admin/users/counts") });

  const act = async (u: User, path: string, body?: unknown) => {
    setBusy(u.id);
    setError(null);
    try {
      const r = await api.post<{ temporary_password?: string }>(`/api/admin/users/${u.id}/${path}`, body);
      if (r?.temporary_password) setTempPw({ user: u, password: r.temporary_password });
      await qc.invalidateQueries({ queryKey: ["admin-users"] });
      await qc.invalidateQueries({ queryKey: ["user-counts"] });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Action failed.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div>
      <PageTitle title="Doctor accounts" subtitle="New doctors can sign in only after you approve them." />
      <div className="mb-4 flex gap-1 overflow-x-auto rounded-xl bg-white p-1 shadow-sm ring-1 ring-slate-200">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={cx("whitespace-nowrap rounded-lg px-4 py-2 text-sm font-medium", tab === t.key ? "bg-brand-700 text-white" : "text-slate-600 hover:bg-slate-100")}
          >
            {t.label}
            {!!counts.data?.[t.key] && <span className="ml-2 rounded-full bg-white/20 px-1.5 text-xs">{counts.data[t.key]}</span>}
          </button>
        ))}
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {users.isLoading && <Spinner />}
      {users.data?.length === 0 && <Card className="text-center text-sm text-slate-500">No accounts here.</Card>}
      <div className="space-y-3">
        {users.data?.map((u) => (
          <Card key={u.id} className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-slate-900">{u.full_name}</span>
                <Badge className="bg-slate-100 text-slate-700">{u.role_name}</Badge>
                {u.totp_enabled && <Badge className="bg-emerald-50 text-emerald-700">2-step on</Badge>}
              </div>
              <div className="text-sm text-slate-600">
                ID <span className="font-mono">{u.doctor_id}</span> · {u.department || "No department"} · {u.email}
                {u.phone && ` · ${u.phone}`}
              </div>
              <div className="text-xs text-slate-400">
                Registered {fmtDateTime(u.created_at)}
                {u.last_login_at && ` · Last sign-in ${fmtDateTime(u.last_login_at)}`}
                {u.status_reason && ` · Reason: ${u.status_reason}`}
              </div>
            </div>
            {u.id !== me?.id && (
              <div className="flex flex-wrap gap-2">
                {u.status === "PENDING" && (
                  <>
                    <Button loading={busy === u.id} onClick={() => act(u, "approve")}>Approve</Button>
                    <Button variant="secondary" onClick={() => { setReason(""); setReasonFor({ user: u, action: "reject" }); }}>Reject</Button>
                  </>
                )}
                {u.status === "APPROVED" && (
                  <>
                    <Button variant="secondary" loading={busy === u.id} onClick={() => confirm(`Reset password for ${u.full_name}?`) && act(u, "reset-password")}>Reset password</Button>
                    {u.totp_enabled && <Button variant="secondary" onClick={() => confirm(`Reset two-step sign-in for ${u.full_name}? They will set it up again at next sign-in.`) && act(u, "reset-mfa")}>Reset 2-step</Button>}
                    <Button variant="danger" onClick={() => { setReason(""); setReasonFor({ user: u, action: "suspend" }); }}>Suspend</Button>
                  </>
                )}
                {(u.status === "SUSPENDED" || u.status === "REJECTED") && (
                  <Button loading={busy === u.id} onClick={() => act(u, u.status === "SUSPENDED" ? "reactivate" : "approve")}>
                    {u.status === "SUSPENDED" ? "Reactivate" : "Approve"}
                  </Button>
                )}
              </div>
            )}
          </Card>
        ))}
      </div>

      <Modal open={!!reasonFor} onClose={() => setReasonFor(null)} title={reasonFor?.action === "reject" ? "Reject registration" : "Suspend account"}>
        <div className="space-y-3">
          <p className="text-sm text-slate-600">{reasonFor?.user.full_name} ({reasonFor?.user.doctor_id})</p>
          <Field label="Reason" required={reasonFor?.action === "reject"} hint="Shown to the doctor when they try to sign in.">
            {(id) => <textarea id={id} className={inputClass} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />}
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setReasonFor(null)}>Cancel</Button>
            <Button
              variant="danger"
              disabled={reasonFor?.action === "reject" && !reason.trim()}
              onClick={async () => {
                if (!reasonFor) return;
                await act(reasonFor.user, reasonFor.action, { reason });
                setReasonFor(null);
              }}
            >
              {reasonFor?.action === "reject" ? "Reject" : "Suspend"}
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={!!tempPw} onClose={() => setTempPw(null)} title="Temporary password">
        <div className="space-y-3 text-sm">
          <p>Give this one-time password to {tempPw?.user.full_name} in person or by phone. They must choose a new password when they sign in.</p>
          <code className="block select-all rounded-lg bg-slate-100 p-3 text-center font-mono text-base">{tempPw?.password}</code>
          <p className="text-xs text-slate-500">It will not be shown again.</p>
          <div className="flex justify-end"><Button onClick={() => setTempPw(null)}>Done</Button></div>
        </div>
      </Modal>
    </div>
  );
}
