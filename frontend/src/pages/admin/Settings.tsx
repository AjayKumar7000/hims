import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../../api/client";
import { Alert, Button, Card, Field, inputClass, PageTitle, Spinner } from "../../components/ui";

interface AdminSettings {
  hospital_name: string;
  hospital_address: string;
  hospital_phone: string;
  hospital_email: string;
  admission_types: string[];
  severities: string[];
  genders: string[];
  discharge_conditions: string[];
  mfa_required: boolean;
  mfa_required_doctors: boolean;
  ai_summary_agent_enabled: boolean;
  idle_timeout_minutes: number;
  share_within_department: boolean;
  ai_tidy_enabled: boolean;
  password_min_length: number;
  timezone: string;
  has_logo: boolean;
}

const LISTS: { key: "admission_types" | "severities" | "genders" | "discharge_conditions"; label: string }[] = [
  { key: "admission_types", label: "Types of admission" },
  { key: "severities", label: "Severity levels" },
  { key: "genders", label: "Gender options" },
  { key: "discharge_conditions", label: "Condition at discharge" },
];

function Toggle({ label, hint, checked, onChange }: { label: string; hint: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <input type="checkbox" className="mt-1 h-4 w-4 rounded border-slate-300 text-brand-700" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>
        <span className="block text-sm font-medium text-slate-800">{label}</span>
        <span className="block text-xs text-slate-500">{hint}</span>
      </span>
    </label>
  );
}

export function AdminSettingsPage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-settings"], queryFn: () => api.get<AdminSettings>("/api/admin/settings") });
  const [s, setS] = useState<AdminSettings | null>(null);
  const [lists, setLists] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (q.data) {
      setS(q.data);
      setLists(Object.fromEntries(LISTS.map((l) => [l.key, q.data[l.key].join("\n")])));
    }
  }, [q.data]);

  if (q.isLoading || !s) return <Spinner />;

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const body = {
        ...s,
        ...Object.fromEntries(LISTS.map((l) => [l.key, lists[l.key].split("\n").map((x) => x.trim()).filter(Boolean)])),
      };
      delete (body as Partial<AdminSettings>).has_logo;
      await api.put("/api/admin/settings", body);
      await qc.invalidateQueries({ queryKey: ["admin-settings"] });
      await qc.invalidateQueries({ queryKey: ["options"] });
      setMsg({ kind: "success", text: "Settings saved." });
    } catch (err) {
      setMsg({ kind: "error", text: err instanceof ApiError ? err.message : "Could not save." });
    } finally {
      setBusy(false);
    }
  };

  const uploadLogo = async (file: File | undefined) => {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    try {
      await api.upload("/api/admin/settings/logo", form);
      await qc.invalidateQueries({ queryKey: ["admin-settings"] });
      setMsg({ kind: "success", text: "Logo uploaded. It appears on new PDFs." });
    } catch (err) {
      setMsg({ kind: "error", text: err instanceof ApiError ? err.message : "Upload failed." });
    }
  };

  const text = (k: keyof AdminSettings) => (e: React.ChangeEvent<HTMLInputElement>) => setS({ ...s, [k]: e.target.value });

  return (
    <form onSubmit={save} className="space-y-4">
      <PageTitle title="Settings" actions={<Button type="submit" loading={busy}>Save settings</Button>} />
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <Card className="space-y-4">
        <h2 className="font-semibold text-slate-900">Hospital letterhead</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Hospital name" required>{(id) => <input id={id} className={inputClass} value={s.hospital_name} onChange={text("hospital_name")} required />}</Field>
          <Field label="Phone">{(id) => <input id={id} className={inputClass} value={s.hospital_phone} onChange={text("hospital_phone")} />}</Field>
          <Field label="Address">{(id) => <input id={id} className={inputClass} value={s.hospital_address} onChange={text("hospital_address")} />}</Field>
          <Field label="Email">{(id) => <input id={id} type="email" className={inputClass} value={s.hospital_email} onChange={text("hospital_email")} />}</Field>
          <Field label="Time zone for printed summaries" hint="e.g. Asia/Kolkata. Leave blank to use the server's time zone.">
            {(id) => <input id={id} className={inputClass} value={s.timezone ?? ""} onChange={text("timezone")} placeholder="Asia/Kolkata" />}
          </Field>
        </div>
        <Field label="Logo" hint={s.has_logo ? "A logo is set. Upload a new image to replace it." : "PNG or JPG, shown at the top of each PDF."}>
          {(id) => <input id={id} type="file" accept="image/png,image/jpeg" className="text-sm" onChange={(e) => uploadLogo(e.target.files?.[0])} />}
        </Field>
      </Card>
      <Card className="space-y-4">
        <h2 className="font-semibold text-slate-900">Dropdown options</h2>
        <p className="text-sm text-slate-500">One option per line. Existing records keep their old values.</p>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {LISTS.map((l) => (
            <Field key={l.key} label={l.label}>
              {(id) => <textarea id={id} rows={5} className={inputClass} value={lists[l.key] ?? ""} onChange={(e) => setLists({ ...lists, [l.key]: e.target.value })} />}
            </Field>
          ))}
        </div>
      </Card>
      <Card className="space-y-4">
        <h2 className="font-semibold text-slate-900">Security & features</h2>
        <Toggle label="Require two-step sign-in for administrators" hint="Strongly recommended. Admins set it up at their next sign-in." checked={s.mfa_required} onChange={(v) => setS({ ...s, mfa_required: v })} />
        <Toggle label="Require two-step sign-in for doctors" hint="Off: doctors sign in with Doctor ID and password only. On: they also need a code from an authenticator app." checked={s.mfa_required_doctors} onChange={(v) => setS({ ...s, mfa_required_doctors: v })} />
        <Toggle label="Let doctors view colleagues' patients in the same department" hint="Read-only. Only the treating doctor can edit or finalise." checked={s.share_within_department} onChange={(v) => setS({ ...s, share_within_department: v })} />
        <Toggle label="Enable AI tidy-up of OCR text" hint="Uses a model on this server only (Ollama). Doctors must review and accept every change." checked={s.ai_tidy_enabled} onChange={(v) => setS({ ...s, ai_tidy_enabled: v })} />
        <Toggle label="Enable AI summary agent" hint="A local model (Llama 3.1 in Ollama, on this server only) reads all sections together and suggests a cleaned-up summary, missing items and contradictions. Notes never leave this server. Needs Ollama with llama3.1:8b installed. It is a small model and can make mistakes — doctors must review and accept every suggestion." checked={s.ai_summary_agent_enabled} onChange={(v) => setS({ ...s, ai_summary_agent_enabled: v })} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Sign out after inactivity (minutes)">{(id) => <input id={id} type="number" min={5} max={120} className={inputClass} value={s.idle_timeout_minutes} onChange={(e) => setS({ ...s, idle_timeout_minutes: Number(e.target.value) })} />}</Field>
          <Field label="Minimum password length">{(id) => <input id={id} type="number" min={10} max={64} className={inputClass} value={s.password_min_length} onChange={(e) => setS({ ...s, password_min_length: Number(e.target.value) })} />}</Field>
        </div>
      </Card>
    </form>
  );
}
