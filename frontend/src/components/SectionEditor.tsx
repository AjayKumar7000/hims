import { useQueryClient } from "@tanstack/react-query";
import { Camera, CheckCircle2, CloudOff, Loader2, Sparkles, Upload } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Attachment, Section } from "../api/types";
import { mergeAppend } from "../lib/merge";
import { deleteDraft, loadDraft, saveDraft } from "../lib/offlineDrafts";
import { AttachmentList } from "./AttachmentList";
import { CameraCapture } from "./CameraCapture";
import { ConflictDialog } from "./ConflictDialog";
import { TidyDialog } from "./TidyDialog";
import { Button, cx } from "./ui";

type SaveState = "idle" | "saving" | "saved" | "offline" | "error";
const AUTOSAVE_MS = 1500;
const ACCEPT = "image/jpeg,image/png,image/heic,image/heif,image/webp,application/pdf";

interface Props {
  admissionId: string;
  section: Section;
  attachments: Attachment[];
  locked: boolean;
  aiEnabled: boolean;
}

export function SectionEditor({ admissionId, section, attachments, locked, aiEnabled }: Props) {
  const qc = useQueryClient();
  const [text, setText] = useState(section.text);
  const [reviewed, setReviewed] = useState(section.reviewed);
  const [dirty, setDirty] = useState(false);
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [message, setMessage] = useState<string | null>(null);
  const [conflict, setConflict] = useState<Section | null>(null);
  const [uploading, setUploading] = useState(0);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [tidy, setTidy] = useState<{ suggestion: string; model: string } | null>(null);
  const [tidyBusy, setTidyBusy] = useState(false);
  const [dragOver, setDragOver] = useState(false);

  // Refs hold the latest values for async callbacks.
  const base = useRef({ text: section.text, version: section.version });
  const textRef = useRef(text);
  textRef.current = text;
  const saving = useRef(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const cameraInput = useRef<HTMLInputElement>(null);

  /** Bring a newer server copy into the editor without losing local typing. */
  const absorbServer = useCallback((server: Section, localDirty: boolean) => {
    if (server.version <= base.current.version) return "same" as const;
    if (!localDirty) {
      base.current = { text: server.text, version: server.version };
      setText(server.text);
      setReviewed(server.reviewed);
      return "replaced" as const;
    }
    const m = mergeAppend(base.current.text, textRef.current, server.text);
    if (m.kind === "merged") {
      base.current = { text: server.text, version: server.version };
      setText(m.text);
      setReviewed(server.reviewed);
      if (m.added) setMessage("New text read from an upload was added at the end. Please check it.");
      return "merged" as const;
    }
    setConflict(server);
    return "conflict" as const;
  }, []);

  const save = useCallback(
    async (opts: { reviewed?: boolean } = {}) => {
      if (saving.current || locked) return;
      saving.current = true;
      setSaveState("saving");
      const sent = textRef.current;
      try {
        const res = await api.put<Section>(`/api/admissions/${admissionId}/sections/${section.key}`, {
          text: sent,
          version: base.current.version,
          reviewed: opts.reviewed,
        });
        base.current = { text: res.text, version: res.version };
        setReviewed(res.reviewed);
        if (textRef.current === sent) setDirty(false);
        setSaveState("saved");
        await deleteDraft(admissionId, section.key);
        qc.invalidateQueries({ queryKey: ["admission", admissionId] });
      } catch (e) {
        if (e instanceof ApiError && e.status === 409) {
          const current = (e.detail as { current?: Section })?.current;
          if (current && absorbServer(current, true) === "merged") {
            setDirty(true); // autosave will push the merged text
            setSaveState("idle");
          } else setSaveState("idle");
        } else if (e instanceof ApiError && e.isOffline) {
          await saveDraft({ admissionId, sectionKey: section.key, text: sent, baseVersion: base.current.version });
          setSaveState("offline");
        } else {
          setSaveState("error");
          setMessage(e instanceof ApiError ? e.message : "Could not save.");
        }
      } finally {
        saving.current = false;
      }
    },
    [admissionId, section.key, locked, absorbServer, qc],
  );

  // Restore an unsynced draft from this device (e.g. after going offline).
  useEffect(() => {
    let cancelled = false;
    loadDraft(admissionId, section.key).then((d) => {
      if (cancelled || !d || d.text === section.text) return;
      if (d.baseVersion === section.version) {
        setText(d.text);
        setDirty(true);
        setMessage("Restored changes that had not been synced yet.");
      } else {
        setText(d.text);
        setDirty(true);
        setConflict(section);
      }
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [admissionId, section.key]);

  // Server copy changed (live update, OCR result, another device).
  useEffect(() => {
    absorbServer(section, dirty);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [section.version]);

  // Autosave after typing stops.
  useEffect(() => {
    if (!dirty || conflict || locked) return;
    const t = setTimeout(() => save(), AUTOSAVE_MS);
    return () => clearTimeout(t);
  }, [text, dirty, conflict, locked, save]);

  // Retry when the connection comes back.
  useEffect(() => {
    const onOnline = () => dirty && save();
    window.addEventListener("online", onOnline);
    return () => window.removeEventListener("online", onOnline);
  }, [dirty, save]);

  const upload = async (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length) return;
    setMessage(null);
    setUploading((n) => n + list.length);
    for (const file of list) {
      const form = new FormData();
      form.append("section_key", section.key);
      form.append("file", file);
      try {
        await api.upload(`/api/admissions/${admissionId}/attachments`, form);
      } catch (e) {
        setMessage(`${file.name}: ${e instanceof ApiError ? e.message : "upload failed"}`);
      } finally {
        setUploading((n) => n - 1);
      }
    }
    qc.invalidateQueries({ queryKey: ["admission", admissionId] });
  };

  const openCamera = () => {
    const touch = window.matchMedia?.("(pointer: coarse)").matches;
    if (touch) cameraInput.current?.click();
    else setCameraOpen(true);
  };

  const runTidy = async () => {
    setTidyBusy(true);
    try {
      if (dirty) await save();
      const r = await api.post<{ suggestion: string; model: string }>(`/api/admissions/${admissionId}/sections/${section.key}/tidy`);
      setTidy(r);
    } catch (e) {
      setMessage(e instanceof ApiError ? e.message : "AI tidy-up failed.");
    } finally {
      setTidyBusy(false);
    }
  };

  const processing = attachments.some((a) => a.status === "QUEUED" || a.status === "PROCESSING");
  const lines = Math.min(22, Math.max(4, text.split("\n").length + 1));

  return (
    <div
      className={cx("rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200", dragOver && "ring-2 ring-brand-500")}
      onDragOver={(e) => {
        if (locked) return;
        e.preventDefault();
        setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragOver(false);
        if (!locked) upload(e.dataTransfer.files);
      }}
    >
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold text-slate-900">{section.title}</h3>
        <div className="flex items-center gap-2 text-xs">
          {saveState === "saving" && (
            <span className="flex items-center gap-1 text-slate-500">
              <Loader2 className="h-3 w-3 animate-spin" /> Saving…
            </span>
          )}
          {saveState === "saved" && !dirty && <span className="text-emerald-700">Saved</span>}
          {saveState === "offline" && (
            <span className="flex items-center gap-1 text-amber-700">
              <CloudOff className="h-3 w-3" /> Kept on this device
            </span>
          )}
          {dirty && saveState !== "saving" && saveState !== "offline" && <span className="text-slate-400">Unsaved</span>}
        </div>
      </div>

      <textarea
        aria-label={section.title}
        className="block w-full resize-y rounded-lg border-0 px-3 py-2 text-sm leading-relaxed text-slate-900 ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand-500 disabled:bg-slate-50"
        rows={lines}
        value={text}
        disabled={locked}
        placeholder={locked ? "" : "Type here, or upload / photograph the notes below"}
        onChange={(e) => {
          setText(e.target.value);
          setDirty(true);
          setSaveState("idle");
        }}
        onBlur={() => dirty && save()}
      />

      {message && <p className="mt-2 text-xs text-amber-700">{message}</p>}

      {!locked && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button variant="secondary" onClick={() => fileInput.current?.click()} className="px-3 py-1.5">
            <Upload className="h-4 w-4" /> Upload
          </Button>
          <Button variant="secondary" onClick={openCamera} className="px-3 py-1.5">
            <Camera className="h-4 w-4" /> Take photo
          </Button>
          {aiEnabled && text.trim() && (
            <Button variant="ghost" onClick={runTidy} loading={tidyBusy} className="px-3 py-1.5" title="Suggest a cleaned-up version (you review every change)">
              <Sparkles className="h-4 w-4" /> Tidy up
            </Button>
          )}
          <label className="ml-auto flex cursor-pointer items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              className="h-4 w-4 rounded border-slate-300 text-brand-700 focus:ring-brand-500"
              checked={reviewed}
              disabled={!text.trim()}
              onChange={(e) => {
                setReviewed(e.target.checked);
                save({ reviewed: e.target.checked });
              }}
            />
            <CheckCircle2 className={cx("h-4 w-4", reviewed ? "text-emerald-600" : "text-slate-300")} />
            I have checked this text
          </label>
          <input ref={fileInput} type="file" accept={ACCEPT} multiple hidden onChange={(e) => { upload(e.target.files ?? []); e.target.value = ""; }} />
          <input ref={cameraInput} type="file" accept="image/*" capture="environment" hidden onChange={(e) => { upload(e.target.files ?? []); e.target.value = ""; }} />
        </div>
      )}

      {(uploading > 0 || processing) && (
        <p className="mt-2 flex items-center gap-2 text-xs text-sky-700">
          <Loader2 className="h-3 w-3 animate-spin" />
          {uploading > 0 ? `Uploading ${uploading} file(s)…` : "Reading text from your upload. It will appear in the box above automatically."}
        </p>
      )}

      {attachments.length > 0 && (
        <div className="mt-3">
          <AttachmentList admissionId={admissionId} items={attachments} locked={locked} />
        </div>
      )}

      <CameraCapture open={cameraOpen} onClose={() => setCameraOpen(false)} onCapture={(f) => upload([f])} />
      <ConflictDialog
        open={!!conflict}
        title={section.title}
        mine={text}
        theirs={conflict?.text ?? ""}
        onKeepMine={() => {
          if (!conflict) return;
          base.current = { text: conflict.text, version: conflict.version };
          setConflict(null);
          setDirty(true);
        }}
        onUseTheirs={() => {
          if (!conflict) return;
          base.current = { text: conflict.text, version: conflict.version };
          setText(conflict.text);
          setConflict(null);
          setDirty(false);
          deleteDraft(admissionId, section.key);
        }}
        onCombine={() => {
          if (!conflict) return;
          base.current = { text: conflict.text, version: conflict.version };
          setText(`${text}\n\n----- Saved version from other device -----\n${conflict.text}`);
          setConflict(null);
          setDirty(true);
        }}
      />
      <TidyDialog
        open={!!tidy}
        original={text}
        suggestion={tidy?.suggestion ?? ""}
        model={tidy?.model ?? ""}
        onClose={() => setTidy(null)}
        onAccept={() => {
          if (tidy) {
            setText(tidy.suggestion);
            setDirty(true);
          }
          setTidy(null);
        }}
      />
    </div>
  );
}
