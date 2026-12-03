import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { Alert, Button, Field, inputClass } from "../components/ui";
import { passwordHints } from "../lib/password";
import { AuthShell } from "./Login";

const EMPTY = { doctor_id: "", full_name: "", email: "", phone: "", department: "", password: "", confirm_password: "" };

export function RegisterPage() {
  const [f, setF] = useState(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof EMPTY) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const hints = passwordHints(f.password, 12);
  const mismatch = f.confirm_password.length > 0 && f.password !== f.confirm_password;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<{ message: string }>("/api/auth/register", f);
      setDone(r.message);
      setF(EMPTY);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Registration failed.");
    } finally {
      setBusy(false);
    }
  };

  if (done) {
    return (
      <AuthShell title="Request sent">
        <Alert kind="success">{done}</Alert>
        <Link to="/login" className="mt-4 block text-center text-sm font-medium text-brand-700 hover:underline">
          Back to sign in
        </Link>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Request a doctor account">
      <form onSubmit={submit} className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <Field label="Doctor ID (registration number)" required hint="This is what you will sign in with.">
          {(id) => <input id={id} className={inputClass} value={f.doctor_id} onChange={set("doctor_id")} required minLength={3} maxLength={64} autoComplete="username" />}
        </Field>
        <Field label="Full name" required>
          {(id) => <input id={id} className={inputClass} value={f.full_name} onChange={set("full_name")} required maxLength={128} autoComplete="name" />}
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Email" required>
            {(id) => <input id={id} type="email" className={inputClass} value={f.email} onChange={set("email")} required autoComplete="email" />}
          </Field>
          <Field label="Phone">
            {(id) => <input id={id} type="tel" className={inputClass} value={f.phone} onChange={set("phone")} maxLength={32} autoComplete="tel" />}
          </Field>
        </div>
        <Field label="Department / speciality">
          {(id) => <input id={id} className={inputClass} value={f.department} onChange={set("department")} maxLength={128} />}
        </Field>
        <Field label="Password" required>
          {(id) => <input id={id} type="password" className={inputClass} value={f.password} onChange={set("password")} required autoComplete="new-password" />}
        </Field>
        {f.password && hints.length > 0 && (
          <ul className="list-disc pl-5 text-xs text-amber-700">
            {hints.map((h) => (
              <li key={h}>{h}</li>
            ))}
          </ul>
        )}
        <Field label="Confirm password" required error={mismatch ? "Passwords do not match." : null}>
          {(id) => <input id={id} type="password" className={inputClass} value={f.confirm_password} onChange={set("confirm_password")} required autoComplete="new-password" />}
        </Field>
        <Button type="submit" className="w-full" loading={busy} disabled={mismatch || hints.length > 0}>
          Send request
        </Button>
        <p className="text-center text-sm text-slate-600">
          Already approved?{" "}
          <Link to="/login" className="font-medium text-brand-700 hover:underline">
            Sign in
          </Link>
        </p>
      </form>
    </AuthShell>
  );
}
