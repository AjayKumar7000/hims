/**
 * Unsynced section drafts kept on this device while offline.
 *
 * Drafts are encrypted with AES-GCM using a NON-extractable WebCrypto key that
 * lives in IndexedDB: page scripts can use it but can never read the raw key.
 * Drafts are deleted as soon as they are synced, and on sign-out.
 */

const DB_NAME = "hims-offline";
const STORE = "drafts";
const KEY_STORE = "keys";

export interface Draft {
  id: string; // `${admissionId}:${sectionKey}`
  admissionId: string;
  sectionKey: string;
  text: string;
  baseVersion: number;
  savedAt: number;
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      req.result.createObjectStore(STORE);
      req.result.createObjectStore(KEY_STORE);
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function tx<T>(db: IDBDatabase, store: string, mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest): Promise<T> {
  return new Promise((resolve, reject) => {
    const r = fn(db.transaction(store, mode).objectStore(store));
    r.onsuccess = () => resolve(r.result as T);
    r.onerror = () => reject(r.error);
  });
}

async function getKey(db: IDBDatabase): Promise<CryptoKey> {
  const existing = await tx<CryptoKey | undefined>(db, KEY_STORE, "readonly", (s) => s.get("draft-key"));
  if (existing) return existing;
  const key = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
  await tx(db, KEY_STORE, "readwrite", (s) => s.put(key, "draft-key"));
  return key;
}

function available() {
  return typeof indexedDB !== "undefined" && typeof crypto !== "undefined" && !!crypto.subtle;
}

export async function saveDraft(d: Omit<Draft, "id" | "savedAt">): Promise<void> {
  if (!available()) return;
  const db = await openDb();
  const key = await getKey(db);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const draft: Draft = { ...d, id: `${d.admissionId}:${d.sectionKey}`, savedAt: Date.now() };
  const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode(JSON.stringify(draft)));
  await tx(db, STORE, "readwrite", (s) => s.put({ iv, ct }, draft.id));
}

export async function loadDraft(admissionId: string, sectionKey: string): Promise<Draft | null> {
  if (!available()) return null;
  try {
    const db = await openDb();
    const rec = await tx<{ iv: Uint8Array; ct: ArrayBuffer } | undefined>(db, STORE, "readonly", (s) =>
      s.get(`${admissionId}:${sectionKey}`),
    );
    if (!rec) return null;
    const key = await getKey(db);
    const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: rec.iv }, key, rec.ct);
    return JSON.parse(new TextDecoder().decode(plain)) as Draft;
  } catch {
    return null;
  }
}

export async function deleteDraft(admissionId: string, sectionKey: string): Promise<void> {
  if (!available()) return;
  const db = await openDb();
  await tx(db, STORE, "readwrite", (s) => s.delete(`${admissionId}:${sectionKey}`));
}

export async function clearAllDrafts(): Promise<void> {
  if (!available()) return;
  try {
    const db = await openDb();
    await tx(db, STORE, "readwrite", (s) => s.clear());
  } catch {
    /* ignore */
  }
}
