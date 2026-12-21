import { api } from "./api";
import type { Report, Result } from "./types";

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

// A 201 can arrive without the full report. Keep the pending key until
// both traces are usable by the inspector, including their selected steps.
function completeTrace(trace: Result) {
  return (
    typeof trace?.passed === "boolean" &&
    typeof trace.title === "string" &&
    typeof trace.diagnosis === "string" &&
    Number.isFinite(trace.duration) &&
    Array.isArray(trace.steps) &&
    Number.isInteger(trace.focus) &&
    !!trace.steps[trace.focus] &&
    trace.steps.every(
      (step) =>
        typeof step?.kind === "string" &&
        typeof step.name === "string" &&
        typeof step.detail === "string" &&
        Number.isFinite(step.at) &&
        step.headers != null &&
        step.body != null,
    ) &&
    Array.isArray(trace.checks) &&
    trace.checks.length > 0 &&
    trace.checks.every(
      (check) =>
        typeof check?.passed === "boolean" &&
        typeof check.name === "string" &&
        typeof check.expected === "string" &&
        typeof check.actual === "string",
    )
  );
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
  });
  if (
    !saved?.id ||
    !Number.isSafeInteger(saved.id) ||
    saved.id < 1 ||
    !saved.created ||
    typeof saved.name !== "string" ||
    saved.scenario !== (first ? target : target.scenario) ||
    saved.parent !== (first ? null : target.id) ||
    !completeTrace(saved.result) ||
    !completeTrace(saved.baseline)
  ) {
    throw new Error("Incomplete save confirmation");
  }
  remember(slot(target));
  return saved;
}
