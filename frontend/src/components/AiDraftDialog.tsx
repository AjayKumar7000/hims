import { AlertTriangle, Check, X } from "lucide-react";
import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { AiDraft, AiSuggestion } from "../api/types";
import { wordDiff } from "../lib/diff";
import { Alert, Badge, Button, Modal } from "./ui";

type Decision = "accepted" | "discarded" | { error: string };

function Diff({ original, suggestion }: { original: string; suggestion: string }) {
  return (
    <div className="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm ring-1 ring-slate-200">
      {wordDiff(original, suggestion).map((p, i) =>
        p.type === "same" ? (
          <span key={i}>{p.text}</span>
        ) : p.type === "added" ? (
          <ins key={i} className="bg-emerald-100 text-emerald-900 no-underline">{p.text}</ins>
        ) : (
          <del key={i} className="bg-red-100 text-red-800">{p.text}</del>
        ),
      )}
    </div>
  );
}

/** Shows the AI model's suggestions section by section. Nothing is saved until the doctor clicks Accept. */
export function AiDraftDialog({
  admissionId,
  draft,
  onClose,
  onSaved,
}: {
  admissionId: string;
  draft: AiDraft | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [decisions, setDecisions] = useState<Record<string, Decision>>({});
  const [busy, setBusy] = useState<string | null>(null);

  const accept = async (s: AiSuggestion) => {
    setBusy(s.key);
    try {
      await api.put(`/api/admissions/${admissionId}/sections/${s.key}`, { text: s.suggestion, version: s.version });
      setDecisions((d) => ({ ...d, [s.key]: "accepted" }));
      onSaved();
    } catch (e) {
      const msg =
        e instanceof ApiError && e.status === 409
          ? "This section was changed on another device after the draft was made. Run the AI draft again."
          : e instanceof ApiError
            ? e.message
            : "Could not save.";
      setDecisions((d) => ({ ...d, [s.key]: { error: msg } }));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Modal open={!!draft} onClose={onClose} title="AI summary draft" wide>
      {draft && (
        <div className="space-y-4">
          <Alert kind="warning">
            Suggested by a local AI model ({draft.model}). It can make mistakes. Read every change — <b>you</b> are responsible for the final summary. Red = removed,
            green = added. Nothing is saved until you click <b>Accept</b>.
          </Alert>

          {draft.conflicts.length > 0 && (
            <div className="rounded-lg bg-red-50 p-3 ring-1 ring-red-200">
              <p className="mb-1 flex items-center gap-2 text-sm font-semibold text-red-900">
                <AlertTriangle className="h-4 w-4" /> Possible contradictions
              </p>
              <ul className="list-disc space-y-0.5 pl-6 text-sm text-red-900">{draft.conflicts.map((c, i) => <li key={i}>{c}</li>)}</ul>
            </div>
          )}
          {draft.missing.length > 0 && (
            <div className="rounded-lg bg-amber-50 p-3 ring-1 ring-amber-200">
              <p className="mb-1 text-sm font-semibold text-amber-900">Missing from the notes</p>
              <ul className="list-disc space-y-0.5 pl-6 text-sm text-amber-900">{draft.missing.map((m, i) => <li key={i}>{m}</li>)}</ul>
            </div>
          )}

          {draft.suggestions.length === 0 && <p className="text-sm text-slate-600">The AI model has no changes to suggest for the sections.</p>}

          {draft.suggestions.map((s) => {
            const d = decisions[s.key];
            return (
              <div key={s.key} className="space-y-2 rounded-xl border border-slate-200 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="font-semibold text-slate-900">{s.title}</h3>
                  {d === "accepted" && <Badge className="bg-emerald-100 text-emerald-800">Saved</Badge>}
                  {d === "discarded" && <Badge className="bg-slate-100 text-slate-600">Discarded</Badge>}
                </div>
                {s.unsupported_numbers.length > 0 && (
                  <Alert>
                    These numbers are <b>not in your notes</b> and may be made up — check them: {s.unsupported_numbers.join(", ")}
                  </Alert>
                )}
                {(s.omitted_numbers?.length ?? 0) > 0 && (
                  <Alert kind="warning">
                    The AI <b>left out</b> these values from your notes — accepting would remove them: {s.omitted_numbers.join(", ")}
                  </Alert>
                )}
                <Diff original={s.original} suggestion={s.suggestion} />
                {typeof d === "object" && <Alert>{d.error}</Alert>}
                {d !== "accepted" && d !== "discarded" && (
                  <div className="flex justify-end gap-2">
                    <Button variant="secondary" onClick={() => setDecisions((x) => ({ ...x, [s.key]: "discarded" }))}>
                      <X className="h-4 w-4" /> Discard
                    </Button>
                    <Button loading={busy === s.key} onClick={() => accept(s)}>
                      <Check className="h-4 w-4" /> Accept
                    </Button>
                  </div>
                )}
              </div>
            );
          })}

          <div className="flex justify-end">
            <Button variant="secondary" onClick={onClose}>Close</Button>
          </div>
        </div>
      )}
    </Modal>
  );
}
