import { api } from "./api";
import type { Report } from "./types";

// Keep the same intent across reopening a scenario or parent in this tab. Fall back to
// memory for the life of the page if session storage is unavailable.
const pending = new Map<string, string>();
type Target = string | Report;
const slot = (target: Target) =>
  typeof target === "string"
    ? `bench-save:${target}`
    : `bench-rerun:${target.id}:${target.created}`;

export function pendingSave(run: Target) {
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

export async function saveRun(target: Target) {
  const id = pendingSave(target) ?? crypto.randomUUID();
  const first = typeof target === "string";
  remember(slot(target), id);
  const saved = await api<Report>(first ? "runs" : `runs/${target.id}/rerun`, {
    method: "POST",
    headers: {
      "Idempotency-Key": id,
      ...(first ? { "Content-Type": "application/json" } : {}),
    },
    body: first ? JSON.stringify({ scenario: target }) : undefined,
    signal: AbortSignal.timeout(8000),
  });
  remember(slot(target));
  return saved;
}
