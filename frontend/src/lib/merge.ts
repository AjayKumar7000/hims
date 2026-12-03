/**
 * Merge rules for a section edited on this device while the server copy changed.
 * OCR only ever APPENDS to a section, so if the server text still starts with
 * the text we last saw, we can add the new part to our local edits safely.
 * Anything else is a real conflict and the doctor chooses.
 */
export type MergeResult = { kind: "merged"; text: string; added: string } | { kind: "conflict" };

export function mergeAppend(baseText: string, localText: string, serverText: string): MergeResult {
  if (!serverText.startsWith(baseText)) return { kind: "conflict" };
  const added = serverText.slice(baseText.length).replace(/^\s+/, "");
  if (!added) return { kind: "merged", text: localText, added: "" };
  const text = localText.trim() ? `${localText.replace(/\s+$/, "")}\n\n${added}` : added;
  return { kind: "merged", text, added };
}
