import { useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import type { User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Button, Card, Field, inputClass, PageTitle } from "../components/ui";
import { passwordHints } from "../lib/password";

export function ChangePasswordForm({ onDone }: { onDone?: () => void }) {
  const { user, setUser, options } = useAuth();
  const [f, setF] = useState({ current_password: "", new_password: "", confirm_password: "" });
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const hints = passwordHints(f.new_password, options?.password_min_length ?? 12);
  const mismatch = !!f.confirm_password && f.new_password !== f.confirm_password;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await api.post("/api/auth/change-password", f);
      setF({ current_password: "", new_password: "", confirm_password: "" });
      setMsg({ kind: "success", text: "Password changed." });
      if (user) setUser({ ...user, must_change_password: false });
      onDone?.();
    } catch (err) {
      setMsg({ kind: "error", text: err instanceof ApiError ? err.message : "Could not change password." });
    } finally {
      setBusy(false);
    }
  };

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <form onSubmit={submit} className="space-y-3">
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <Field label="Current password" required>{(id) => <input id={id} type="password" className={inputClass} value={f.current_password} onChange={set("current_password")} autoComplete="current-password" required />}</Field>
      <Field label="New password" required>{(id) => <input id={id} type="password" className={inputClass} value={f.new_password} onChange={set("new_password")} autoComplete="new-password" required />}</Field>
      {f.new_password && hints.length > 0 && <ul className="list-disc pl-5 text-xs text-amber-700">{hints.map((h) => <li key={h}>{h}</li>)}</ul>}
      <Field label="Confirm new password" required error={mismatch ? "Passwords do not match." : null}>{(id) => <input id={id} type="password" className={inputClass} value={f.confirm_password} onChange={set("confirm_password")} autoComplete="new-password" required />}</Field>
      <Button type="submit" loading={busy} disabled={mismatch || hints.length > 0}>Change password</Button>
    </form>
  );
}

export function ProfilePage() {
  const { user, setUser, can, options } = useAuth();
  const [sigMsg, setSigMsg] = useState<string | null>(null);
  const [sigVersion, setSigVersion] = useState(0);
  if (!user) return null;
  const isAdminAccount = can("users.manage") || can("settings.manage") || can("audit.read");
  const twoStep =
    isAdminAccount || options?.mfa_required_doctors ? (user.totp_enabled ? "On" : "Off") : "Not used (Doctor ID + password)";

  const uploadSignature = async (file: File | undefined) => {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    try {
      setUser(await api.upload<User>("/api/auth/signature", form));
      setSigVersion((v) => v + 1);
      setSigMsg("Signature saved. It will be printed on finalised summaries.");
    } catch (e) {
      setSigMsg(e instanceof ApiError ? e.message : "Upload failed.");
    }
  };

  return (
    <div className="space-y-4">
      <PageTitle title="My profile" />
      <Card>
        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          {[
            ["Name", user.full_name],
            ["Doctor ID", user.doctor_id],
            ["Email", user.email],
            ["Phone", user.phone || "—"],
            ["Department", user.department || "—"],
            ["Role", user.role_name],
            ["Two-step sign-in", twoStep],
          ].map(([k, v]) => (
            <div key={k} className="flex gap-2">
              <dt className="w-36 text-slate-500">{k}</dt>
              <dd className="font-medium text-slate-900">{v}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-xs text-slate-500">To change your name, email or department, contact the administrator.</p>
      </Card>
      {user.permissions.includes("summary.finalise") && (
        <Card className="space-y-3">
          <h2 className="font-semibold text-slate-900">Signature</h2>
          {user.has_signature && <img src={`/api/auth/signature?v=${sigVersion}`} alt="Your signature" className="h-16 rounded bg-white p-1 ring-1 ring-slate-200" />}
          <input type="file" accept="image/png,image/jpeg" className="text-sm" onChange={(e) => uploadSignature(e.target.files?.[0])} />
          <p className="text-xs text-slate-500">Sign on white paper, take a photo, and upload it. Used only on summaries you finalise.</p>
          {sigMsg && <p className="text-sm text-slate-700">{sigMsg}</p>}
        </Card>
      )}
      <Card>
        <h2 className="mb-3 font-semibold text-slate-900">Change password</h2>
        <ChangePasswordForm />
      </Card>
    </div>
  );
}
