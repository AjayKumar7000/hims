import { useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { MedList, Medication } from "../api/types";
import { Alert, Badge, Button, cx } from "./ui";

const EMPTY: Medication = { drug: "", dose: "", route: "", frequency: "", duration: "", notes: "", confirmed: true, source: "MANUAL" };
const COLS: { key: keyof Medication; label: string; width: string }[] = [
  { key: "drug", label: "Medicine", width: "min-w-[12rem]" },
  { key: "dose", label: "Dose", width: "w-24" },
  { key: "route", label: "Route", width: "w-20" },
  { key: "frequency", label: "Frequency", width: "w-28" },
  { key: "duration", label: "Duration", width: "w-28" },
  { key: "notes", label: "Notes", width: "min-w-[8rem]" },
];

export function MedicationTable({
  admissionId,
  listType,
  title,
  rows: serverRows,
  locked,
}: {
  admissionId: string;
  listType: MedList;
  title: string;
  rows: Medication[];
  locked: boolean;
}) {
  const qc = useQueryClient();
  const [rows, setRows] = useState<Medication[]>(serverRows);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!dirty) setRows(serverRows);
  }, [serverRows, dirty]);

  const update = (i: number, patch: Partial<Medication>) => {
    setRows((r) => r.map((row, j) => (j === i ? { ...row, ...patch } : row)));
    setDirty(true);
    setSaved(false);
  };

  const save = async () => {
    const clean = rows.filter((r) => r.drug.trim());
    setBusy(true);
    setError(null);
    try {
      await api.put(`/api/admissions/${admissionId}/medications`, { list_type: listType, rows: clean });
      setDirty(false);
      setSaved(true);
      await qc.invalidateQueries({ queryKey: ["admission", admissionId] });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save medicines.");
    } finally {
      setBusy(false);
    }
  };

  const unconfirmed = rows.filter((r) => !r.confirmed).length;
  const cell = "w-full rounded border-0 bg-transparent px-2 py-1.5 text-sm ring-1 ring-inset ring-transparent hover:ring-slate-200 focus:bg-white focus:ring-brand-500 disabled:hover:ring-transparent";

  return (
    <div className="rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold text-slate-900">{title}</h3>
        {unconfirmed > 0 && <Badge className="bg-amber-100 text-amber-800">{unconfirmed} to confirm</Badge>}
      </div>
      {rows.length === 0 && <p className="text-sm text-slate-500">No medicines listed. Rows are suggested automatically from uploaded prescriptions.</p>}
      {rows.length > 0 && (
        <div className="-mx-4 overflow-x-auto px-4">
          <table className="min-w-full text-sm">
            <thead className="text-left text-xs font-semibold uppercase text-slate-500">
              <tr>
                <th className="w-8 px-1 py-2" title="Confirmed">
                  ✓
                </th>
                {COLS.map((c) => (
                  <th key={c.key} className={cx("px-2 py-2", c.width)}>
                    {c.label}
                  </th>
                ))}
                <th className="w-8" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r, i) => (
                <tr key={i} className={cx(!r.confirmed && "bg-amber-50")}>
                  <td className="px-1">
                    <input
                      type="checkbox"
                      aria-label="Confirmed"
                      className="h-4 w-4 rounded border-slate-300 text-brand-700"
                      checked={r.confirmed}
                      disabled={locked}
                      onChange={(e) => update(i, { confirmed: e.target.checked })}
                    />
                  </td>
                  {COLS.map((c) => (
                    <td key={c.key} className="px-0.5">
                      <input aria-label={c.label} className={cell} value={String(r[c.key] ?? "")} disabled={locked} onChange={(e) => update(i, { [c.key]: e.target.value })} />
                    </td>
                  ))}
                  <td>
                    {!locked && (
                      <button
                        aria-label="Remove row"
                        className="rounded p-1 text-slate-400 hover:text-red-600"
                        onClick={() => {
                          setRows(rows.filter((_, j) => j !== i));
                          setDirty(true);
                        }}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows.some((r) => r.source === "OCR") && <p className="mt-1 text-xs text-slate-500">Highlighted rows were read automatically from uploads. Check and tick each one.</p>}
        </div>
      )}
      {error && <div className="mt-2"><Alert>{error}</Alert></div>}
      {!locked && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button variant="secondary" className="px-3 py-1.5" onClick={() => { setRows([...rows, { ...EMPTY }]); setDirty(true); }}>
            <Plus className="h-4 w-4" /> Add medicine
          </Button>
          {unconfirmed > 0 && (
            <Button variant="ghost" className="px-3 py-1.5" onClick={() => { setRows(rows.map((r) => ({ ...r, confirmed: true }))); setDirty(true); }}>
              Confirm all
            </Button>
          )}
          <Button className="ml-auto px-3 py-1.5" onClick={save} loading={busy} disabled={!dirty}>
            Save medicines
          </Button>
          {saved && !dirty && <span className="self-center text-xs text-emerald-700">Saved</span>}
        </div>
      )}
    </div>
  );
}
