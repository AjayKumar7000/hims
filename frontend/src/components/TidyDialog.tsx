import { wordDiff } from "../lib/diff";
import { Alert, Button, Modal } from "./ui";

export function TidyDialog({
  open,
  original,
  suggestion,
  model,
  onAccept,
  onClose,
}: {
  open: boolean;
  original: string;
  suggestion: string;
  model: string;
  onAccept: () => void;
  onClose: () => void;
}) {
  const parts = open ? wordDiff(original, suggestion) : [];
  return (
    <Modal open={open} onClose={onClose} title="AI tidy-up suggestion" wide>
      <Alert kind="warning">
        Suggested by a local AI model ({model}). Check every change carefully — <b>you</b> are responsible for the final text. Red =
        removed, green = added.
      </Alert>
      <div className="mt-3 max-h-[55vh] overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm ring-1 ring-slate-200">
        {parts.map((p, i) =>
          p.type === "same" ? (
            <span key={i}>{p.text}</span>
          ) : p.type === "added" ? (
            <ins key={i} className="bg-emerald-100 text-emerald-900 no-underline">
              {p.text}
            </ins>
          ) : (
            <del key={i} className="bg-red-100 text-red-800">
              {p.text}
            </del>
          ),
        )}
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>
          Discard
        </Button>
        <Button onClick={onAccept}>Accept changes</Button>
      </div>
    </Modal>
  );
}
