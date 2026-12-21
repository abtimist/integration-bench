import { useEffect, useLayoutEffect, useState, useRef } from "react";
import {
  Clock3,
  ChevronRight,
  CircleCheck,
  CircleX,
  FlaskConical,
} from "lucide-react";
import { api } from "./api";
import type { Report } from "./types";

type Entry = {
  unavailable?: false;
  id: number;
  name: string;
  passed: boolean;
  title: string;
  created: string;
  parent: number | null;
  failure: "expected" | "unexpected" | null;
  difference: string | null;
};
type HistoryRow = Entry | { id: number; unavailable: true };
type Page = { items: HistoryRow[]; more: boolean };

export default function History({
  onOpen,
  unexpectedOnly,
  setUnexpectedOnly,
}: {
  onOpen: (run: Report, difference: string | null) => void;
  unexpectedOnly: boolean;
  setUnexpectedOnly: (value: boolean) => void;
}) {
  const [items, setItems] = useState<HistoryRow[]>([]);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(true);
  const [failed, setFailed] = useState<
    { before?: number } | { item: Entry } | null
  >(null);
  const retry = useRef<HTMLButtonElement>(null);
  const active = useRef<AbortController | null>(null);
  const older = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const focusIndex = useRef<number | null>(null);

  useLayoutEffect(() => {
    if (failed) retry.current?.focus();
  }, [failed]);

  useLayoutEffect(() => {
    const index = focusIndex.current;
    if (index === null) return;
    focusIndex.current = null;
    list.current?.querySelectorAll<HTMLElement>(".entry")[index]?.focus();
  }, [items]);

  async function fetchRuns(only: boolean, before?: number) {
    setBusy(true);
    if (!before) {
      setUnexpectedOnly(only);
      setItems([]);
      setMore(false);
    }
    const params = new URLSearchParams();
    if (only) params.set("unexpected_only", "true");
    if (before) params.set("before", String(before));
    try {
      active.current = new AbortController();
      const page = await api<Page>(params.size ? "runs?" + params : "runs", {
        signal: active.current.signal,
      });
      // Only follow a page request if the user hasn't moved elsewhere.
      if (
        (before && document.activeElement === older.current) ||
        document.activeElement === retry.current
      ) {
        focusIndex.current = before ? items.length : 0;
      }
      setFailed(null);
      setItems((old) => (before ? [...old, ...page.items] : page.items));
      setMore(page.more);
    } catch {
      setFailed({ before });
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void fetchRuns(unexpectedOnly);
    return () => active.current?.abort();
  }, []);
  async function open(item: Entry) {
    if (busy) return;
    setBusy(true);
    try {
      active.current = new AbortController();
      onOpen(
        await api<Report>("runs/" + item.id, { signal: active.current.signal }),
        item.difference,
      );
    } catch {
      setFailed({ item });
      setBusy(false);
    }
  }
  return (
    <main className="history layout">
      <h1>Run history</h1>
      <p>
        Newest saved runs first. Expected failures match the current fixture,
        including its timing.
      </p>
      <label className="history-filter">
        <input
          type="checkbox"
          checked={unexpectedOnly}
          aria-disabled={busy}
          onChange={() => !busy && fetchRuns(!unexpectedOnly)}
        />
        Unexpected failures only
      </label>
      {failed && (
        <div role="alert">
          {"item" in failed
            ? "Couldn’t open run #" + failed.item.id + "."
            : failed.before
              ? "Couldn’t load older runs."
              : "Couldn’t load run history."}
          <button
            ref={retry}
            aria-disabled={busy}
            onClick={() => {
              if (busy) return;
              if ("item" in failed) void open(failed.item);
              else void fetchRuns(unexpectedOnly, failed.before);
            }}
          >
            Try again
          </button>
        </div>
      )}
      <div className="card" aria-busy={busy} ref={list}>
        {items.map((item) => {
          if (item.unavailable)
            return (
              <div key={item.id} className="entry unavailable" tabIndex={-1}>
                <span className="run-id">#{item.id}</span>
                <strong>Saved run unreadable</strong>
                <p>
                  Keep the original volume. Restore a checked backup in a
                  separate volume to recover this run.
                </p>
              </div>
            );
          const expected = item.failure === "expected";
          const Icon = item.passed
            ? CircleCheck
            : expected
              ? FlaskConical
              : CircleX;
          const status = expected
            ? "Expected failure"
            : item.failure === "unexpected"
              ? "Unexpected failure"
              : "Workflow failed";
          return (
            <button
              aria-disabled={busy}
              className="entry"
              key={item.id}
              onClick={() => open(item)}
            >
              <span className="run-id">#{item.id}</span>
              <strong>
                {item.name}
                {!item.passed && <small>{item.title}</small>}
              </strong>
              <span
                className={
                  item.passed ? "positive" : expected ? "expected" : "negative"
                }
              >
                <Icon />
                <span>
                  {item.passed ? (
                    <>
                      <span className="sr">Passed </span>
                      {item.title}
                    </>
                  ) : (
                    status
                  )}
                  {item.difference && <small>{item.difference}</small>}
                </span>
              </span>
              <small>
                {item.parent && "Rerun of #" + item.parent + " · "}
                <time dateTime={item.created}>
                  {new Date(item.created).toLocaleString()}
                </time>
              </small>
              <ChevronRight />
            </button>
          );
        })}
        {!busy && !failed && items.length === 0 && (
          <section className="empty">
            <Clock3 />
            <h2>
              {unexpectedOnly ? "No unexpected failures" : "No saved runs yet"}
            </h2>
            <p>
              {unexpectedOnly
                ? "Clear the filter to see all saved runs."
                : "Run a scenario in the sandbox to start your history."}
            </p>
          </section>
        )}
        {busy && <p role="status">Loading…</p>}
      </div>
      {more && !failed && (
        <button
          ref={older}
          className="secondary"
          aria-disabled={busy}
          onClick={() => !busy && fetchRuns(unexpectedOnly, items.at(-1)?.id)}
        >
          Load older runs
        </button>
      )}
    </main>
  );
}
