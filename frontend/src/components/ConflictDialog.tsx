import { Button, Modal } from "./ui";

/** Shown when the same section was changed on two devices. */
export function ConflictDialog({
  open,
  title,
  mine,
  theirs,
  onKeepMine,
  onUseTheirs,
  onCombine,
}: {
  open: boolean;
  title: string;
  mine: string;
  theirs: string;
  onKeepMine: () => void;
  onUseTheirs: () => void;
  onCombine: () => void;
}) {
  return (
    <Modal open={open} onClose={onCombine} title={`${title}: changed somewhere else`} wide>
      <p className="mb-3 text-sm text-slate-600">
        This section was changed on another device (or by the OCR reader) while you were editing. Nothing has been lost. Choose which
        version to keep.
      </p>
      <div className="grid gap-3 md:grid-cols-2">
        <div>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">Your version (this device)</h3>
          <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-sky-50 p-3 text-sm ring-1 ring-sky-200">{mine || "(empty)"}</pre>
        </div>
        <div>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">Saved version (server)</h3>
          <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-amber-50 p-3 text-sm ring-1 ring-amber-200">{theirs || "(empty)"}</pre>
        </div>
      </div>
      <div className="mt-4 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button variant="secondary" onClick={onUseTheirs}>
          Use saved version
        </Button>
        <Button variant="secondary" onClick={onCombine}>
          Combine both, then I'll edit
        </Button>
        <Button onClick={onKeepMine}>Keep my version</Button>
      </div>
    </Modal>
  );
}
