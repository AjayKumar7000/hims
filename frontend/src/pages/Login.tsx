import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { LoginResult } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Button, Card, Field, inputClass } from "../components/ui";

type Step =
  | { kind: "password" }
  | { kind: "mfa"; token: string }
  | { kind: "setup"; token: string; secret: string; qr: string }
  | { kind: "backup"; codes: string[]; result: LoginResult };

export function AuthShell({ children, title }: { children: React.ReactNode; title: string }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-brand-50 to-slate-100 px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-6 flex flex-col items-center text-center">
          <img src="/icon.svg" alt="" className="mb-3 h-12 w-12" />
          <h1 className="text-2xl font-semibold text-slate-900">{title}</h1>
          <p className="text-sm text-slate-500">HIMS · Discharge summary system</p>
        </div>
        <Card>{children}</Card>
      </div>
    </div>
  );
}

export function LoginPage() {
  const { setUser } = useAuth();
  const navigate = useNavigate();
  const [step, setStep] = useState<Step>({ kind: "password" });
  const [doctorId, setDoctorId] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice] = useState(() => {
    const r = sessionStorage.getItem("hims_signout_reason");
    sessionStorage.removeItem("hims_signout_reason");
    return r;
  });

  const finish = (r: LoginResult) => {
    if (r.user) setUser(r.user);
    navigate("/", { replace: true });
  };

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const onPassword = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const r = await api.post<LoginResult>("/api/auth/login", { doctor_id: doctorId.trim(), password });
      setPassword("");
      if (r.status === "ok") return finish(r);
      if (r.status === "mfa_required") return setStep({ kind: "mfa", token: r.mfa_token! });
      const s = await api.post<{ secret: string; qr_svg_data_uri: string }>("/api/auth/mfa/setup", { mfa_token: r.mfa_token });
      setStep({ kind: "setup", token: r.mfa_token!, secret: s.secret, qr: s.qr_svg_data_uri });
    });
  };

  const onMfa = (e: FormEvent) => {
    e.preventDefault();
    if (step.kind !== "mfa") return;
    run(async () => finish(await api.post<LoginResult>("/api/auth/mfa/verify", { mfa_token: step.token, code: code.trim() })));
  };

  const onEnable = (e: FormEvent) => {
    e.preventDefault();
    if (step.kind !== "setup") return;
    run(async () => {
      const r = await api.post<LoginResult>("/api/auth/mfa/enable", { mfa_token: step.token, code: code.trim() });
      setStep({ kind: "backup", codes: r.backup_codes ?? [], result: r });
    });
  };

  if (step.kind === "backup") {
    return (
      <AuthShell title="Save your backup codes">
        <p className="mb-3 text-sm text-slate-600">
          If you lose your phone, each code below lets you sign in once. Write them down or print this page and keep them somewhere
          safe. They will not be shown again.
        </p>
        <ul className="mb-4 grid grid-cols-2 gap-2 rounded-lg bg-slate-50 p-3 font-mono text-sm">
          {step.codes.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => window.print()}>
            Print
          </Button>
          <Button className="flex-1" onClick={() => finish(step.result)}>
            I have saved them — continue
          </Button>
        </div>
      </AuthShell>
    );
  }

  if (step.kind === "setup") {
    return (
      <AuthShell title="Set up two-step sign-in">
        <form onSubmit={onEnable} className="space-y-4">
          <ol className="list-decimal space-y-1 pl-5 text-sm text-slate-600">
            <li>Install an authenticator app (Google Authenticator, Microsoft Authenticator…).</li>
            <li>Scan this QR code with the app.</li>
            <li>Type the 6-digit code it shows.</li>
          </ol>
          <img src={step.qr} alt="QR code for authenticator app" className="mx-auto h-48 w-48 rounded-lg bg-white p-2 ring-1 ring-slate-200" />
          <details className="text-xs text-slate-500">
            <summary className="cursor-pointer">Can't scan? Enter this key instead</summary>
            <code className="mt-1 block break-all rounded bg-slate-100 p-2 text-slate-800">{step.secret}</code>
          </details>
          <Field label="6-digit code" error={error}>
            {(id) => (
              <input id={id} className={inputClass} inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required autoFocus />
            )}
          </Field>
          <Button type="submit" className="w-full" loading={busy}>
            Turn on and sign in
          </Button>
        </form>
      </AuthShell>
    );
  }

  if (step.kind === "mfa") {
    return (
      <AuthShell title="Enter your code">
        <form onSubmit={onMfa} className="space-y-4">
          <p className="text-sm text-slate-600">Open your authenticator app and enter the 6-digit code for HIMS. You can also use a backup code.</p>
          <Field label="Code" error={error}>
            {(id) => (
              <input id={id} className={inputClass} autoComplete="one-time-code" maxLength={20} value={code} onChange={(e) => setCode(e.target.value)} required autoFocus />
            )}
          </Field>
          <Button type="submit" className="w-full" loading={busy}>
            Verify
          </Button>
          <button type="button" className="w-full text-center text-sm text-slate-500 hover:underline" onClick={() => setStep({ kind: "password" })}>
            Start again
          </button>
        </form>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Sign in">
      <form onSubmit={onPassword} className="space-y-4">
        {notice && <Alert kind="info">{notice}</Alert>}
        {error && <Alert>{error}</Alert>}
        <Field label="Doctor ID" required>
          {(id) => <input id={id} className={inputClass} autoComplete="username" value={doctorId} onChange={(e) => setDoctorId(e.target.value)} required autoFocus />}
        </Field>
        <Field label="Password" required>
          {(id) => (
            <input id={id} type="password" className={inputClass} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          )}
        </Field>
        <Button type="submit" className="w-full" loading={busy}>
          Sign in
        </Button>
        <p className="text-center text-sm text-slate-600">
          New doctor?{" "}
          <Link to="/register" className="font-medium text-brand-700 hover:underline">
            Request an account
          </Link>
        </p>
        <p className="text-center text-xs text-slate-400">Forgot your password? Ask the administrator to reset it.</p>
      </form>
    </AuthShell>
  );
}
