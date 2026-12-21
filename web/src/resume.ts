import { api } from "./api";
import type { Catalog, Report } from "./types";

// Store only a pointer in this browser entry. Re-read the report and compare
// against today's expectations, even if the local database has been restored.
type Position = {
  scenario: string;
  id?: number;
  created?: string;
  step?: number;
  history: boolean;
  filtered: boolean;
};
export function remember(position: Position) {
  try {
    history.replaceState(position, "");
  } catch {
    // Reload recovery is optional when the browser restricts the History API.
  }
}

export async function resume() {
  const catalog = await api<Catalog>("scenarios");
  const pos: Position | null = history.state;
  const valid = pos && catalog.scenarios.some((s) => s.id === pos.scenario);
  const initial = {
    catalog,
    selected: valid ? pos.scenario : catalog.sample.scenario,
    history: pos?.history === true,
    filtered: pos?.filtered === true,
    report: valid ? null : catalog.sample,
    difference: null,
    missing: false,
    step: undefined as number | undefined,
  };
  if (!pos?.id || !Number.isSafeInteger(pos.id)) return initial;
  try {
    const { report, difference } = await api<{
      report: Report;
      difference: string | null;
    }>("runs/" + pos.id + "?with_context=true");
    if (
      report.id === pos.id &&
      report.created === pos.created &&
      report.scenario === pos.scenario
    ) {
      const step = pos.step;
      return {
        ...initial,
        selected: report.scenario,
        report,
        difference,
        step:
          step !== undefined &&
          Number.isInteger(step) &&
          report.result.steps[step]
            ? step
            : undefined,
      };
    }
  } catch {
    // A missing or temporarily unavailable run must not block other history.
  }
  return { ...initial, missing: true, report: null };
}
