import { api } from "./api";
import type { Report } from "./types";

// Keep the same intent across reopening a parent in this tab. Fall back to
// memory for the life of the page if session storage is unavailable.
const pending = new Map<string, string>();
const slot = (run: Report) => `bench-rerun:${run.id}:${run.created}`;

export function pendingRerun(run: Report) {
  const key = slot(run);
  try {
    return pending.get(key) ?? sessionStorage.getItem(key);
  } catch {
    return pending.get(key);
  }
}

function remember(key: string, id?: string) {
  if (id) pending.set(key, id);
  else pending.delete(key);
  try {
    if (id) sessionStorage.setItem(key, id);
    else sessionStorage.removeItem(key);
  } catch {
    // The in-memory entry still protects retries on this page.
  }
}

export async function rerun(parent: Report) {
  const id = pendingRerun(parent) ?? crypto.randomUUID();
  remember(slot(parent), id);
  const child = await api<Report>("runs/" + parent.id + "/rerun", {
    method: "POST",
    headers: { "Idempotency-Key": id },
    signal: AbortSignal.timeout(8000),
  });
  remember(slot(parent));
  return child;
}
