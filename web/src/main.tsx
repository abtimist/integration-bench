import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BookOpen,
  Moon,
  Sun,
  ChevronRight,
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
  History as HistoryIcon,
  RotateCcw,
  ShieldCheck,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "./style.css";
import History from "./History";
import { SaveLimit } from "./api";
import { remember, resume } from "./resume";
import { pendingSave, saveRun } from "./save";
import ReportView, { Modal } from "./Report";
import type { Report, Scenario } from "./types";

const icons: Record<string, LucideIcon> = {
  healthy: CheckCircle2,
  "rate-limit": Gauge,
  timeout: Timer,
  delayed: ClockAlert,
  duplicate: CopyCheck,
  "expired-auth": LockKeyhole,
  "invalid-schema": FileWarning,
};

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
      <div className="scenario-list">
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
                    {selected === s.id && <ChevronRight aria-hidden="true" />}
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
        Synthetic fixtures only. No requests leave the sandbox.
      </p>
    </aside>
  );
}

function ThemeSwitch() {
  const [dark, setDark] = useState(
    () => document.documentElement.dataset.theme === "dark",
  );
  const label = dark ? "Light theme" : "Dark theme";
  return (
    <button
      type="button"
      className="theme-switch"
      aria-label={label}
      title={label}
      onClick={() => {
        const next = dark ? "light" : "dark";
        document.documentElement.dataset.theme = next;
        setDark(!dark);
        try {
          localStorage.setItem("bench-theme", next);
        } catch {
          // The switch still works for this page when storage is unavailable.
        }
      }}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
}

type Initial = Awaited<ReturnType<typeof resume>>;
function Bench({ initial }: { initial: Initial }) {
  const { catalog } = initial;
  const [history, setHistory] = useState(initial.history);
  const [filtered, setFiltered] = useState(initial.filtered);
  const [selected, setSelected] = useState(initial.selected);
  const [report, setReport] = useState<Report | null>(initial.report);
  const [step, setStep] = useState(initial.step);
  const [missing, setMissing] = useState(initial.missing);
  const [difference, setDifference] = useState<string | null>(
    initial.difference,
  );
  useLayoutEffect(() => {
    if (!missing)
      remember({
        history,
        filtered,
        scenario: selected,
        id: report?.id,
        created: report?.created,
        step,
      });
  }, [history, filtered, selected, report, step, missing]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<boolean | SaveLimit>(() =>
    Boolean(pendingSave(report?.id ? report : selected)),
  );
  const scenario = catalog.scenarios.find((s) => s.id === selected);
  const reportHeading = useRef<HTMLHeadingElement>(null);
  const openingRun = useRef(false);
  useLayoutEffect(() => {
    // The next animation frame can still contain the old history heading.
    if (history || !openingRun.current) return;
    openingRun.current = false;
    window.scrollTo(0, 0);
    reportHeading.current?.focus();
  }, [history]);

  function open(run: Report, difference: string | null) {
    setMissing(false);
    setStep(undefined);
    openingRun.current = true;
    setHistory(false);
    setSelected(run.scenario);
    setReport(run);
    setDifference(difference);
    setError(Boolean(pendingSave(run)));
  }
  function choose(id: string) {
    if (id === selected) return;
    setMissing(false);
    setStep(undefined);
    setSelected(id);
    setReport(null);
    setDifference(null);
    setError(Boolean(pendingSave(id)));
  }
  async function run() {
    if (busy) return;
    setBusy(true);
    setError(false);
    try {
      setReport(await saveRun(report?.id ? report : selected));
      setMissing(false);
      setStep(undefined);
      setDifference(null);
    } catch (cause) {
      setError(cause instanceof SaveLimit ? cause : true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="bar">
        <div className="wrap">
          <div className="brand">
            <img src="/mark.svg" alt="" />
            Integration Bench
          </div>
          <nav>
            <button
              aria-current={!history ? "page" : undefined}
              disabled={busy}
              onClick={() => setHistory(false)}
            >
              <FlaskConical />
              Sandbox
            </button>
            <button
              aria-current={history ? "page" : undefined}
              disabled={busy}
              onClick={() => setHistory(true)}
            >
              <HistoryIcon />
              Run history
            </button>
          </nav>
          <div className="tools">
            <span className="local">Local only</span>
            <Modal
              button={
                <>
                  <BookOpen />
                  <span className="guide-label">Demo guide</span>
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
                <li>
                  Open <b>Run history</b>, select an earlier failure and choose{" "}
                  <b>Rerun</b> to verify the same diagnosis with the saved
                  inputs. Choose <b>Export run</b> to save its checks, baseline
                  and replay input as JSON.
                </li>
              </ol>
              <p>
                <b>Workflow vs. fixture.</b> A 429 fails the contact write.{" "}
                <code>bench check</code> expects this failure when it tests the
                built-in scenarios.
              </p>
              <p>
                <b>Verify an export.</b> From the project root, use the command
                on the saved report with your download path. A match means the
                simulator reproduced the report. It can return{" "}
                <code>matched: true</code> and{" "}
                <code>workflow_passed: false</code> together.
              </p>
              <p>
                All event times are simulated. No live provider or credentials
                are involved.
              </p>
            </Modal>
            <ThemeSwitch />
          </div>
        </div>
      </div>
      {history ? (
        <History
          onOpen={open}
          unexpectedOnly={filtered}
          setUnexpectedOnly={setFiltered}
        />
      ) : (
        <main className="layout">
          <Scenarios
            scenarios={catalog.scenarios}
            selected={selected}
            choose={choose}
            busy={busy}
          />
          <span role="status" className="sr">
            {busy
              ? report?.id
                ? "Rerunning #" + report.id
                : "Running scenario"
              : report?.id && !error
                ? "Run " +
                  report.id +
                  ". " +
                  report.result.title +
                  ". " +
                  report.result.diagnosis
                : ""}
          </span>
          <div className="workspace" aria-busy={busy}>
            <div className="hero">
              <h1 ref={reportHeading} tabIndex={-1}>
                {report?.name ?? scenario?.name}
              </h1>
              <div className="route">
                <Workflow />
                {report?.group ?? scenario?.group}
                <span>/</span>
                <code>
                  <b>POST</b> {report?.path ?? scenario?.path}
                </code>
              </div>
              <button className="primary" aria-disabled={busy} onClick={run}>
                {report?.id ? <RotateCcw /> : <Play fill="currentColor" />}
                {busy
                  ? report?.id
                    ? "Rerunning #" + report.id + "…"
                    : "Running…"
                  : report?.id
                    ? (error ? "Retry rerun #" : "Rerun #") + report.id
                    : "Run scenario"}
              </button>
            </div>
            {missing && (
              <p role="alert">
                Couldn’t reopen this run. Reload to retry or open Run history to
                select a saved report.
              </p>
            )}
            {error && (
              <p role="alert">
                {error instanceof SaveLimit
                  ? error.message
                  : report?.id
                    ? "Couldn’t confirm the rerun. Retry to get the result without saving it twice. The original is unchanged."
                    : "Couldn’t confirm the save. Choose Run scenario to try again without saving twice."}
              </p>
            )}
            {report ? (
              <ReportView
                key={report.id ?? "sample"}
                report={report}
                difference={difference}
                step={step}
                onStep={setStep}
              />
            ) : (
              <section className="empty card">
                <FlaskConical />
                <h2>Ready to run</h2>
                <p>{scenario?.description}</p>
                <p>Run this scenario to inspect its timeline and checks.</p>
              </section>
            )}
          </div>
        </main>
      )}
    </>
  );
}

function App() {
  const [initial, setInitial] = useState<Initial>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    resume()
      .then(setInitial)
      .catch(() => setFailed(true));
  }, []);
  return (
    <>
      {initial ? (
        <Bench initial={initial} />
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
