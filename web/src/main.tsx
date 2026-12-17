import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BookOpen,
  CheckCircle2,
  ChevronDown,
  FlaskConical,
  Gauge,
  ClockAlert,
  CopyCheck,
  LockKeyhole,
  FileWarning,
  Timer,
  Play,
  ShieldCheck,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "./style.css";
import ReportView, { Modal } from "./Report";
import type { Catalog, Report, Scenario } from "./types";

const icons: Record<string, LucideIcon> = {
  healthy: CheckCircle2,
  "rate-limit": Gauge,
  timeout: Timer,
  delayed: ClockAlert,
  duplicate: CopyCheck,
  "expired-auth": LockKeyhole,
  "invalid-schema": FileWarning,
};

async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api/" + path, options);
  if (!response.ok) throw new Error("Request failed");
  return response.json();
}

function Scenarios({
  scenarios,
  selected,
  choose,
  busy,
}: {
  scenarios: Scenario[];
  selected: string;
  choose: (id: string) => void;
  busy: boolean;
}) {
  return (
    <aside>
      <div className="scenario-list card">
        <header>
          <h2>Scenarios</h2>
          <span className="count">{scenarios.length}</span>
        </header>
        {["CRM sync", "Webhooks"].map((group) => (
          <div className="group" key={group}>
            <h3>{group}</h3>
            {scenarios
              .filter((s) => s.group === group)
              .map((s) => {
                const Icon = icons[s.id];
                return (
                  <button
                    key={s.id}
                    disabled={busy}
                    onClick={() => choose(s.id)}
                    aria-pressed={selected === s.id}
                  >
                    <Icon />
                    {s.name}
                  </button>
                );
              })}
          </div>
        ))}
      </div>
      <label className="picker">
        Scenario
        <select
          value={selected}
          disabled={busy}
          onChange={(event) => choose(event.target.value)}
        >
          {scenarios.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
        <ChevronDown />
      </label>
      <p className="note">
        <ShieldCheck />
        Synthetic data only. All requests stay inside this sandbox.
      </p>
    </aside>
  );
}

function Bench({ catalog }: { catalog: Catalog }) {
  const [selected, setSelected] = useState(catalog.sample.scenario);
  const [report, setReport] = useState<Report | null>(catalog.sample);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const scenario = catalog.scenarios.find((s) => s.id === selected)!;
  function choose(id: string) {
    if (id === selected) return;
    setSelected(id);
    setReport(null);
    setError(false);
  }
  async function run() {
    setBusy(true);
    setError(false);
    try {
      setReport(
        await api<Report>("runs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ scenario: selected }),
        }),
      );
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="layout">
      <Scenarios
        scenarios={catalog.scenarios}
        selected={selected}
        choose={choose}
        busy={busy}
      />
      <div className="workspace" aria-busy={busy}>
        <div className="hero">
          <div>
            <div className="route">
              <Workflow />
              {scenario.group}
              <span>/</span>
              <code>POST {scenario.path}</code>
            </div>
            <h1>{scenario.name}</h1>
          </div>
          <button className="primary" disabled={busy} onClick={run}>
            <Play fill="currentColor" />
            {busy ? "Running…" : "Run scenario"}
          </button>
        </div>
        {error && (
          <p role="alert">
            Couldn’t finish the run. Check the local service and try again.
          </p>
        )}
        {report ? (
          <ReportView key={report.id ?? "sample"} report={report} />
        ) : (
          <section className="empty card">
            <FlaskConical />
            <h2>Ready to run</h2>
            <p>{scenario.description}</p>
            <p>Run this scenario to inspect its timeline and checks.</p>
          </section>
        )}
      </div>
    </main>
  );
}

function App() {
  const [catalog, setCatalog] = useState<Catalog>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    api<Catalog>("scenarios")
      .then(setCatalog)
      .catch(() => setFailed(true));
  }, []);
  return (
    <>
      <div className="bar">
        <div className="wrap">
          <div className="brand">
            <img src="/mark.svg" alt="" />
            Integration Bench
          </div>
          <nav>
            <span aria-current="page">
              <FlaskConical />
              Sandbox
            </span>
          </nav>
          <div className="tools">
            <span className="local">Local only</span>
            <Modal
              button={
                <>
                  <BookOpen />
                  Demo guide
                </>
              }
              title="Explore the sandbox"
            >
              <ol className="guide">
                <li>
                  Select <b>Rate limited</b> and choose <b>Run scenario</b>. The
                  sample becomes a saved run.
                </li>
                <li>
                  Open each timeline event. The request stays the same, but the
                  CRM returns 429. Find the retry delay in the response headers.
                </li>
                <li>
                  Choose <b>Compare baseline</b> to see what a successful
                  contact write returns. Press Escape to close.
                </li>
                <li>
                  Run <b>Healthy sync</b> to verify the passing checks.
                </li>
              </ol>
              <p>
                All event times are simulated. No live provider or credentials
                are involved.
              </p>
            </Modal>
          </div>
        </div>
      </div>
      {catalog ? (
        <Bench catalog={catalog} />
      ) : failed ? (
        <p role="alert">
          Couldn’t load scenarios.{" "}
          <button onClick={() => location.reload()}>Try again</button>
        </p>
      ) : (
        <p role="status">Loading scenarios…</p>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
