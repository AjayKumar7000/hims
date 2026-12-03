import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileText, Loader2, RotateCcw, ScanText, Trash2 } from "lucide-react";
import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { Attachment, OcrResult } from "../api/types";
import { fileSize } from "../lib/format";
import { Badge, Button, Modal } from "./ui";

const STATUS: Record<Attachment["status"], { label: string; cls: string }> = {
  QUEUED: { label: "Waiting to read", cls: "bg-slate-100 text-slate-700" },
  PROCESSING: { label: "Reading text…", cls: "bg-sky-100 text-sky-800" },
  DONE: { label: "Text added", cls: "bg-emerald-100 text-emerald-800" },
  FAILED: { label: "Could not read", cls: "bg-red-100 text-red-800" },
};

function OcrDetails({ att }: { att: Attachment }) {
  const q = useQuery({
    queryKey: ["ocr", att.id, att.updated_at],
    queryFn: () => api.get<OcrResult>(`/api/attachments/${att.id}/ocr`),
    enabled: att.status === "DONE",
    staleTime: Infinity,
  });
  if (!q.data) return null;
  const pct = q.data.confidence != null ? Math.round(q.data.confidence * 100) : null;
  return (
    <div className="mt-1 space-y-1 text-xs">
      <div className={pct != null && pct < 80 ? "text-amber-700" : "text-slate-500"}>
        {pct != null ? `Reading confidence ${pct}%` : "Confidence not available — please check all text"}
        {q.data.page_count > 1 && ` · ${q.data.page_count} pages`}
      </div>
      {q.data.low_confidence_words.length > 0 && (
        <div className="flex flex-wrap items-center gap-1">
          <span className="text-amber-700">Check these words:</span>
          {q.data.low_confidence_words.slice(0, 15).map((w) => (
            <mark key={w} className="rounded bg-amber-100 px-1 text-amber-900">
              {w}
            </mark>
          ))}
        </div>
      )}
    </div>
  );
}

export function AttachmentList({ admissionId, items, locked }: { admissionId: string; items: Attachment[]; locked: boolean }) {
  const qc = useQueryClient();
  const [viewing, setViewing] = useState<Attachment | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ocr = useQuery({
    queryKey: ["ocr-view", viewing?.id],
    queryFn: () => api.get<OcrResult>(`/api/attachments/${viewing!.id}/ocr`),
    enabled: !!viewing && viewing.status === "DONE",
  });

  const act = async (id: string, fn: () => Promise<unknown>) => {
    setBusy(id);
    setError(null);
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: ["admission", admissionId] });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Action failed.");
    } finally {
      setBusy(null);
    }
  };

  if (!items.length) return null;
  return (
    <>
      {error && <p className="text-xs text-red-600">{error}</p>}
      <ul className="grid gap-2 sm:grid-cols-2">
        {items.map((a) => {
          const isImage = a.content_type.startsWith("image/");
          return (
            <li key={a.id} className="flex gap-3 rounded-lg bg-slate-50 p-2 ring-1 ring-slate-200">
              <button className="h-16 w-16 shrink-0 overflow-hidden rounded-md bg-white ring-1 ring-slate-200" onClick={() => setViewing(a)} title="View">
                {isImage ? (
                  <img src={`/api/attachments/${a.id}/file`} alt={a.original_filename} className="h-full w-full object-cover" loading="lazy" />
                ) : (
                  <FileText className="m-auto h-8 w-8 text-slate-400" />
                )}
              </button>
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium text-slate-800" title={a.original_filename}>
                  {a.original_filename}
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                  <Badge className={STATUS[a.status].cls}>
                    {a.status === "PROCESSING" && <Loader2 className="mr-1 h-3 w-3 animate-spin" />}
                    {a.status === "DONE" && <CheckCircle2 className="mr-1 h-3 w-3" />}
                    {a.status === "FAILED" && <AlertTriangle className="mr-1 h-3 w-3" />}
                    {STATUS[a.status].label}
                  </Badge>
                  <span>{fileSize(a.size_bytes)}</span>
                </div>
                {a.status === "FAILED" && a.error && <div className="mt-1 text-xs text-red-700">{a.error}</div>}
                {a.status === "DONE" && <OcrDetails att={a} />}
              </div>
              {!locked && (
                <div className="flex flex-col gap-1">
                  {a.status === "FAILED" && (
                    <button className="rounded p-1 text-slate-500 hover:bg-white" title="Try reading again" disabled={busy === a.id} onClick={() => act(a.id, () => api.post(`/api/attachments/${a.id}/retry`))}>
                      <RotateCcw className="h-4 w-4" />
                    </button>
                  )}
                  <button
                    className="rounded p-1 text-slate-500 hover:bg-white hover:text-red-600"
                    title="Remove file"
                    disabled={busy === a.id}
                    onClick={() => confirm("Remove this file? Text already added to the section stays.") && act(a.id, () => api.del(`/api/attachments/${a.id}`))}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </ul>

      <Modal open={!!viewing} onClose={() => setViewing(null)} title={viewing?.original_filename ?? ""} wide>
        {viewing && (
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-lg bg-slate-100 p-2">
              {viewing.content_type.startsWith("image/") ? (
                <img src={`/api/attachments/${viewing.id}/file`} alt={viewing.original_filename} className="mx-auto max-h-[70vh] object-contain" />
              ) : (
                <a href={`/api/attachments/${viewing.id}/file`} target="_blank" rel="noreferrer" className="text-sm text-brand-700 underline">
                  Open PDF in a new tab
                </a>
              )}
            </div>
            <div>
              <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-700">
                <ScanText className="h-4 w-4" /> Text read from this file (original)
              </h3>
              {viewing.status !== "DONE" ? (
                <p className="text-sm text-slate-500">{STATUS[viewing.status].label}</p>
              ) : ocr.data ? (
                <pre className="max-h-[65vh] overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm text-slate-800 ring-1 ring-slate-200">{ocr.data.raw_text || "(no text found)"}</pre>
              ) : (
                <Loader2 className="h-5 w-5 animate-spin text-slate-400" />
              )}
              <p className="mt-2 text-xs text-slate-500">This is the unedited OCR output. Corrections go in the section text box.</p>
            </div>
          </div>
        )}
        <div className="mt-3 flex justify-end">
          <Button variant="secondary" onClick={() => setViewing(null)}>
            Close
          </Button>
        </div>
      </Modal>
    </>
  );
}
