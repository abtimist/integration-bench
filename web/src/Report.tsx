import { useRef, useState, type ReactNode } from "react";
import {
  Activity,
  ArrowDownLeft,
  ArrowUpRight,
  Check,
  CircleCheck,
  CircleX,
  Clock3,
  Columns2,
  Copy,
  Download,
  FlaskConical,
  Layers,
  ListChecks,
  Terminal,
  X,
} from "lucide-react";
import type { Report, Result, Step } from "./types";

export function Modal({
  button,
  title,
  children,
}: {
  button: ReactNode;
  title: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button className="secondary" onClick={() => ref.current?.showModal()}>
        {button}
      </button>
      <dialog
        ref={ref}
        aria-label={title}
        onClick={(e) => {
          if (e.target === ref.current) ref.current?.close();
        }}
      >
        <div className="dialog-content">
          <header>
            <h2>{title}</h2>
            <button aria-label="Close" onClick={() => ref.current?.close()}>
              <X />
            </button>
          </header>
          {children}
        </div>
      </dialog>
    </>
  );
}

function Json({ body }: { body: Step["body"] }) {
  const json = JSON.stringify(body, null, 2);
  return (
    <pre>
      <code>
        {json.split("\n").map((line, index) => (
          <span className="line" key={index}>
            <span aria-hidden="true" className="number">
              {index + 1}
            </span>
            <span>
              {line
                .split(/("(?:[^"\\]|\\.)*":?|\b(?:\d+|true|false|null)\b)/g)
                .map((part, i) =>
                  i % 2 === 0 ? (
                    part
                  ) : (
                    <span
                      key={i}
                      className={
                        part.endsWith(":")
                          ? "key"
                          : part.startsWith('"')
                            ? "string"
                            : "scalar"
                      }
                    >
                      {part}
                    </span>
                  ),
                )}
            </span>
          </span>
        ))}
      </code>
    </pre>
  );
}

function Inspector({ step }: { step: Step }) {
  const [feedback, setFeedback] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(JSON.stringify(step.body, null, 2));
      setFeedback("Copied");
    } catch {
      setFeedback("Select text to copy");
    }
  }
  return (
    <section className="inspector" aria-label="Inspector">
      <header>
        <h2>
          {step.kind}
          {step.kind.endsWith("details") ? "" : " body"}
        </h2>
        <span className="format">JSON</span>
        <button className="copy" aria-label="Copy JSON" onClick={copy}>
          {feedback === "Copied" ? <Check /> : <Copy />}
          <span role="status">{feedback || "Copy"}</span>
        </button>
      </header>
      <Json body={step.body} />
      {Object.keys(step.headers).length > 0 && (
        <dl>
          {Object.entries(step.headers).map(([key, value]) => (
            <div key={key}>
              <dt>{key}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}

type StepSelection = { step?: number; onStep: (index: number) => void };
function Trace({ result, step, onStep }: { result: Result } & StepSelection) {
  const index = step ?? result.focus;
  return (
    <div className="trace card">
      <section aria-label="Timeline" className="timeline">
        <header>
          <Activity />
          <h2>Timeline</h2>
        </header>
        <ol>
          {result.steps.map((step, i) => {
            const Icon = i === 0 ? ArrowUpRight : ArrowDownLeft;
            return (
              <li key={i}>
                <button aria-pressed={index === i} onClick={() => onStep(i)}>
                  <span className={"node " + (step.failed ? "bad" : "")}>
                    <Icon />
                  </span>
                  <span className="step">
                    {step.name}
                    <small className={step.failed ? "negative" : ""}>
                      {step.detail}
                    </small>
                  </span>
                  <span className="at">{step.at} ms</span>
                </button>
              </li>
            );
          })}
        </ol>
      </section>
      <Inspector key={index} step={result.steps[index]} />
    </div>
  );
}

function Checks({ result, baseline }: { result: Result; baseline?: Result }) {
  // Show the first difference above passing checks without changing the report.
  const checks = [...result.checks].sort(
    (a, b) => Number(a.passed) - Number(b.passed),
  );
  return (
    <section className="checks" aria-label="Checks">
      <header>
        <ListChecks />
        <h2>Workflow checks</h2>
        <span className="muted">
          {result.checks.filter((c) => c.passed).length} of{" "}
          {result.checks.length} passed
        </span>
      </header>
      <table>
        <thead>
          <tr>
            <th>Check</th>
            <th>{baseline ? "Healthy baseline" : "Expected"}</th>
            <th>{baseline ? "Selected run" : "Actual"}</th>
          </tr>
        </thead>
        <tbody>
          {checks.map((check) => {
            const Icon = check.passed ? CircleCheck : CircleX;
            const reference = baseline?.checks.find(
              (c) => c.name === check.name,
            );
            return (
              <tr key={check.name} className={check.passed ? "" : "mismatch"}>
                <th scope="row">
                  <div>
                    <Icon
                      className={check.passed ? "positive" : "negative"}
                      aria-hidden="true"
                    />
                    <span className="sr">
                      {check.passed ? "Passed" : "Failed"}{" "}
                    </span>
                    {check.name}
                  </div>
                </th>
                <td>{reference?.actual ?? check.expected}</td>
                <td className={check.passed ? "" : "negative"}>
                  {check.actual}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

function Comparison({ report }: { report: Report }) {
  return (
    <Modal
      title="Baseline comparison"
      button={
        <>
          <Columns2 />
          Compare baseline
        </>
      }
    >
      <p>
        Compare the same input against a healthy baseline and the selected run.
      </p>
      <Checks result={report.result} baseline={report.baseline} />
      <div className="responses">
        {[report.baseline, report.result].map((result, i) => (
          <div key={i}>
            <h3>
              {i === 0 ? "Healthy baseline" : report.name}
              <span className={result.passed ? "positive" : "negative"}>
                {result.passed ? <CircleCheck /> : <CircleX />}
                {result.passed ? "Passed" : "Failed"}
              </span>
            </h3>
            <Inspector step={result.steps[result.focus]} />
          </div>
        ))}
      </div>
    </Modal>
  );
}

// Explain what the CLI tests without computing a second verdict in the UI.
function FixtureNote({ report }: { report: Report }) {
  const { result } = report;
  const writes = result.checks.find((c) => c.name === "Contact writes");
  if (writes) {
    const deliveries = result.steps.filter(
      (s) => s.kind === "Processing details",
    ).length;
    return (
      <div>
        <h3>
          <Layers />
          Webhook processing
        </h3>
        <p>
          {deliveries} {deliveries === 1 ? "delivery" : "deliveries"} ·{" "}
          {writes.actual}{" "}
          {writes.actual === "1" ? "contact write" : "contact writes"}
        </p>
      </div>
    );
  }
  if (report.scenario !== "rate-limit") return null;
  return (
    <div>
      <h3>
        <FlaskConical />
        Fixture expectation
      </h3>
      <p>
        <code>bench check</code> expects 429 for this fixture. A 201 would
        signal drift.
      </p>
    </div>
  );
}

export default function ReportView({
  report,
  difference,
  step,
  onStep,
}: StepSelection & {
  report: Report;
  difference: string | null;
}) {
  const { result } = report;
  const Icon = result.passed ? CircleCheck : CircleX;
  return (
    <>
      <div className="summary">
        <div className="summary-status">
          <span>
            {report.id ? "Run #" + report.id : "Sample run"}
            {report.parent && " · Rerun of #" + report.parent}
          </span>
          <span>
            <Clock3 />
            {result.duration} ms simulated
          </span>
        </div>
        <div className="report-actions">
          {report.id && (
            <a
              className="export-run"
              href={`/api/runs/${report.id}/evidence`}
              download
              title="Download JSON with checks, baseline and replay input"
            >
              <Download aria-hidden="true" />
              Export run
            </a>
          )}
          <Comparison report={report} />
        </div>
      </div>
      <div className="assessment">
        <section className={"verdict " + (result.passed ? "pass" : "fail")}>
          <strong>
            <Icon />
            {result.passed ? "Workflow passed" : "Workflow failed"}
          </strong>
          <div>
            <h2>{result.title}</h2>
            <p>{result.diagnosis}</p>
          </div>
        </section>
        <Checks result={result} />
        <div className="report-notes">
          {difference && (
            <div>
              <h3>
                <FlaskConical />
                Unexpected failure against the current fixture.
              </h3>
              <p>{difference}</p>
            </div>
          )}
          {(!difference || report.scenario !== "rate-limit") && (
            <FixtureNote report={report} />
          )}
          {report.id && (
            <div>
              <h3>
                <Terminal />
                Verify offline
              </h3>
              <p>
                <code className="verify-command">
                  ./bin/bench verify &lt; bench-run-{report.id}.json
                </code>
                {result.passed
                  ? "A match means the replay reproduced this report."
                  : "A match means the replay reproduced this failure."}
              </p>
            </div>
          )}
        </div>
      </div>
      <Trace result={result} step={step} onStep={onStep} />
    </>
  );
}
