import { useEffect, useState, useRef } from "react";
import { Clock3, ChevronRight, CircleCheck, CircleX } from "lucide-react";
import { api } from "./api";
import type { Report } from "./types";

type Entry = {
  id: number;
  name: string;
  passed: boolean;
  title: string;
  created: string;
  parent: number | null;
};
type Page = { items: Entry[]; more: boolean };

export default function History({ onOpen }: { onOpen: (run: Report) => void }) {
  const [items, setItems] = useState<Entry[]>([]);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(true);
  const [failed, setFailed] = useState(false);
  async function fetchRuns(before?: number) {
    setBusy(true);
    setFailed(false);
    try {
      const page = await api<Page>(before ? "runs?before=" + before : "runs");
      setItems((old) => (before ? [...old, ...page.items] : page.items));
      setMore(page.more);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  const active = useRef<AbortController | null>(null);
  useEffect(() => {
    void fetchRuns();
    return () => active.current?.abort();
  }, []);
  async function open(id: number) {
    if (busy) return;
    setBusy(true);
    try {
      active.current = new AbortController();
      onOpen(
        await api<Report>("runs/" + id, { signal: active.current.signal }),
      );
    } catch {
      setFailed(true);
      setBusy(false);
    }
  }
  return (
    <main className="history layout">
      <h1>Run history</h1>
      <p>
        Open a run to inspect its saved trace or rerun it with the original
        fixtures.
      </p>
      {failed && (
        <div role="alert">
          Couldn’t load run history.
          <button onClick={() => fetchRuns()}>Try again</button>
        </div>
      )}
      <div className="card" aria-busy={busy}>
        {items.map((item) => {
          const Icon = item.passed ? CircleCheck : CircleX;
          return (
            <button
              aria-disabled={busy}
              className="entry"
              key={item.id}
              onClick={() => open(item.id)}
            >
              <span className="run-id">#{item.id}</span>
              <strong>{item.name}</strong>
              <span className={item.passed ? "positive" : "negative"}>
                <Icon />
                <span className="sr">{item.passed ? "Passed" : "Failed"} </span>
                {item.title}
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
            <h2>No saved runs yet</h2>
            <p>Run a scenario in the sandbox to start your history.</p>
          </section>
        )}
        {busy && <p role="status">Loading…</p>}
      </div>
      {more && !failed && (
        <button
          className="secondary"
          disabled={busy}
          onClick={() => fetchRuns(items.at(-1)?.id)}
        >
          Load older runs
        </button>
      )}
    </main>
  );
}
