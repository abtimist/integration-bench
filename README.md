# Integration Bench

Reproduce a synthetic CRM sync failure, compare it with a healthy run and send a teammate one file they can verify offline. The browser and standalone CLI share one Go engine and seven local scenarios. No account, API key or live provider is required.

![The failed write shows 201 expected and 429 actual, the fixture expectation and the offline command for run 1](docs/sandbox.png)

[One-minute demo](#one-minute-demo) · [Follow one run through the code](docs/first-run.md) · [Compare two traces](docs/comparison.png) · [Inspect a webhook](docs/webhook.png) · [Dark console](docs/dark.png) · [Phone layout](#on-a-phone)

## Run locally

Use Docker with BuildKit and Docker Compose v2. The implementation lives on the work branch.

```sh
git clone --branch work/integration-bench https://github.com/abtimist/integration-bench.git
cd integration-bench
docker compose up --build -d --wait
```

Open [the sandbox](http://127.0.0.1:8000). The initial **Sample run** shows a failure without creating history. **Run scenario** saves your first trace. Use **Demo guide** in the header for a walkthrough.

**Workflow failed** means the contact write missed its contract. The rate-limit fixture deliberately returns 429. If it behaves as expected, the CLI regression check passes. An unexpected 201 would signal drift. To find a saved failure that differs from its fixture, open **Run history** and select **Unexpected failures only**. The first result is the newest match.

Compose binds only to the loopback interface. One non-root container serves the browser assets and API on port 8000. The named volume `bench-data` holds `/data/bench.sqlite3`. Stop with `docker compose down` and start with `docker compose up -d --wait` to reuse history. Keep the same Compose project name to reuse the same volume.

Save and rerun from the same origin as the app. Both writes check `Origin` and `Sec-Fetch-Site` when present. Local API clients can omit both. The service remains unauthenticated. Keep it on a trusted machine with synthetic data only. See the [defensive review and handoff checklist](docs/defensive-review.md).

For `POST /api/runs`, send just the scenario selection, for example `{"scenario":"rate-limit"}`. The fixed body limit is **1,024 bytes** including JSON whitespace. Larger selections return [HTTP 413](docs/operations.md#when-a-save-returns-http-413) before JSON parsing. A saved rerun needs no body.

**Changing versions?** [Back up, upgrade and roll back](docs/operations.md) with a checked SQLite snapshot and the original image. Restoring a backup leaves later writes in the upgraded volume.

Builds download dependencies. The running application uses same-origin assets, bundled fonts and local API calls. A build behind a corporate TLS proxy can optionally mount its public CA at build time with `docker build --secret id=build_ca,src=/path/to/ca.crt -t integration-bench-bench .`, then use `docker compose up --no-build -d --wait` from the default checkout directory.

## Run in CI or from a terminal

The CLI uses the Go standard library and embeds all seven fixtures. With Go 1.24 or newer, run these commands from the checkout.

```sh
go build -o bin/bench ./cmd/bench
./bin/bench run rate-limit
./bin/bench check
```

`run` prints a JSON report with the workflow verdict and healthy baseline. A successfully executed simulation exits 0 even when the workflow fails. `catalog` prints the versioned inputs. `replay` reads a v1 snapshot or exported run from stdin. These commands work without FastAPI or SQLite. With Compose running, the equivalent CI command is `docker compose exec -T bench /srv/bin/bench check`.

Use **`bench check`** as the regression gate. It prints one JSON array. Each row compares the observed workflow verdict, failed check, duration and last event against [independent expectations](cmd/bench/check.go) and requires a passing baseline.

| Exit | Meaning |
| --- | --- |
| 0 | Every fixture matched, including the intentional failures |
| 1 | At least one case regressed, including an unexpected success |
| 2 | Command, input, catalog or engine error |

To keep evidence in CI, run this shell step with Go installed. Save `bench-check.json` as a job artifact even on failure. Direct redirection preserves the check's exit code.

```sh
set -e
go build -o bin/bench ./cmd/bench
./bin/bench check > bench-check.json
```

For a stricter comparison of every field in the original snapshots and reports, run `go test ./...`. A short [beginner guide](docs/first-run.md) traces the 429 example from the Go entry point to the browser and maps each change to a test.

## Find a saved regression

**Run history** compares failed workflows with the current `bench check` targets. For example, **Rate limited** normally fails the workflow’s 201 check with a 429 in 84 ms. That is an **Expected failure**. A saved 401 for this same scenario is an **Unexpected failure**. Its row shows the difference. Open the row to see the original workflow checks, compare with the healthy baseline or export the evidence.

**Unexpected failures only** searches the full history, including runs beyond the visible page. It excludes successful workflows, even unexpected successes. Use `bench check` to catch both directions of drift in the built-in scenarios. A stored run can differ from the current fixture and still reproduce exactly with `bench verify`.

## Share a failure and replay it offline

Choose **Run scenario** or open a saved report from **Run history**, then choose **Export run**. The sample has no saved input. **Verify offline** shows the command for that download. You run it in a terminal. In the file, read `report.result.checks` for the expected and actual values, `report.baseline` for the passing trace and `snapshot` for the exact input. **Copy** in the JSON inspector copies just the selected body.

Give a teammate the file. With Go 1.24 or newer they can verify it offline from a checkout, without FastAPI or the original database. Substitute the download path for the example filename.

```sh
go build -o bin/bench ./cmd/bench
./bin/bench verify < bench-run-1.json
```

With Compose running, use `docker compose exec -T bench /srv/bin/bench verify < bench-run-1.json`.

**Read the two verdicts separately.** For the original rate-limit export, `workflow_passed: false` means the CRM returned 429 instead of 201. The same failure reproduced, so `matched: true` and exit 0 are correct. The output includes the scenario, operation, workflow checks and baseline verdict.

| Command | What the exit code tells you |
| --- | --- |
| `bench verify < bench-run-1.json` | 0 if the recorded report matches a fresh replay, 1 if it differs, 2 for input or execution errors |
| `bench replay < bench-run-1.json > reproduced.json` | 0 if the simulation completed, 2 on error. Prints the full fresh report and also accepts a bare v1 snapshot |
| `bench check` | Tests the seven fixtures built into this binary independently of any export |

`verify` compares every v1 report field, including the passing trace, timeline, checks and diagnostic text. It ignores JSON key order and local history metadata (`id`, `created`, `parent`). A mismatch includes the recorded and replayed values under `differences`, for example `"result.duration": {"recorded": 84, "replayed": 85}`. This checks reproducibility. It cannot establish who created the file or whether someone edited both halves consistently.

For a short terminal diagnostic, run `./bin/bench verify < bench-run-1.json > verification.json`. The file gets the full JSON from stdout. A match leaves stderr empty. On exit 1, stderr names one difference, prioritizing a changed failing check over incidental timing changes. For example, a replay that unexpectedly creates the contact prints the following.

```text
bench: replay mismatch for rate-limit
  result.checks[1].actual (HTTP status)
  recorded "429 Too Many Requests", replayed "201 Created"
```

Follow the zero-based field path in the recorded and replayed values. Long text is abbreviated in the terminal. See `differences` in the JSON for all changes and complete values.

Both `verify` and `replay` use the saved snapshot, accept at most 32 KiB on stdin and leave history unchanged.

## One-minute demo

Start with the sandbox open and the [Go CLI built](#run-in-ci-or-from-a-terminal). The timings are a suggested presentation pace.

1. **0–15 seconds.** Choose **Rate limited → Run scenario**. The contact write needed **201 Created**. It received **429 Too Many Requests** in 84 simulated milliseconds, within the deadline.
2. **15–30 seconds.** Open **Compare baseline**. The same input produced a contact ID in the healthy response. Close with Escape and point to `Retry-After` in the selected response headers. The fixture expects this failure.
3. **30–45 seconds.** Choose **Export run**. On a machine with the compatible binary, run the command under **Verify offline**, substituting the download path. For example, `./bin/bench verify < ~/Downloads/bench-run-1.json`.
4. **45–60 seconds.** Read `matched: true` beside `workflow_passed: false`. The CLI reproduced the simulated failure without the history database. This comparison cannot authenticate the export or establish how a real connector or provider behaves.

### Explore other scenarios

1. Run **Healthy sync** to see all three checks pass.
2. Run **Invalid schema**. HTTP succeeds, yet the ID is a number. Find the failed field path in **Workflow checks**.
3. Run **Duplicate delivery** and select each receipt. The event ID repeats, the write count stays at one and both deliveries are acknowledged. **Delayed delivery** isolates a different issue. Processing succeeds after the delivery window.
4. Reload, open **Run history**, select the original failure and choose **Rerun**. The original stays intact. The new run records its parent and uses the saved input, fault and baseline.

### Recover an uncertain save

If the first **Run scenario** request loses its response, choose **Run scenario** again on the same scenario in that tab. The browser reuses the pending request ID. SQLite returns the first saved run or creates it if the request never arrived. A confirmed save clears that ID. A deliberately new run then gets a fresh ID.

If the local request fails or the browser waits eight active seconds without confirmation, choose **Retry rerun**. You’ll get the child already saved for that attempt, or a new child if nothing was saved. The original report and export stay unchanged. After confirmation, reopen the original and choose **Rerun** for a separate attempt.

The browser keeps a pending request ID in the current tab’s session storage. Reloading the same browser entry restores the scenario, saved report, timeline selection and history filter. Only a pointer is retained. The app rechecks the run’s creation time and scenario and refreshes its comparison with the current fixture. Reload never saves a run. If restore fails, retry the read by reloading or open **Run history**. If storage is blocked, retry before leaving the page. If you’ve closed the tab, check history for a saved child first.

For API clients, send a UUIDv4 in the optional `Idempotency-Key` header on either write. A first-save key is bound to one scenario. Reusing it for another returns 409. Rerun keys are scoped to a single parent. SQLite records the request ID in the same transaction as the run. Overlapping requests can compute the simulation twice but save one result. A new key or an omitted header starts a fresh operation.

### On a phone

Choose a scenario from the menu. Failed checks appear first, above the timeline. Tap a timeline event to inspect its JSON below. **Run history** opens saved results and **Rerun** uses the saved input. The theme button in the header remembers your choice in this browser when local storage is available.

<p>
  <img src="docs/mobile.png" width="260" alt="Light phone view of run 1 with the 429 diagnosis, checks, timeline and JSON">
  <img src="docs/mobile-dark.png" width="260" alt="The same saved rate-limit run in the dark phone view">
</p>

Use Tab to move between controls, Enter or Space to activate buttons and Escape to close dialogs. See the [320 px view](docs/phone320.png) and [console design and browser measurements](docs/console.md).

## What counts as a regression

The verdict measures the **workflow contract**. A regression test for the 429 scenario succeeds when the sandbox reports an HTTP status failure. Checks run only when applicable. A timeout has no HTTP status, and an error response has no success schema to check.

| Scenario ID | Fixed behavior | Expected verdict |
| --- | --- | --- |
| `healthy` | 201 in 126 ms with the required string fields | Pass |
| `rate-limit` | 429 in 84 ms with a 30-second retry delay | Fail HTTP status |
| `timeout` | 2,400 ms latency, client stops at 1,000 ms | Fail response time, write outcome unknown |
| `invalid-schema` | 201 in 118 ms with numeric `$.id` | Fail response schema |
| `expired-auth` | Fixed 401 in 52 ms | Fail HTTP status |
| `duplicate` | Same event delivered at 42 and 180 ms | Pass with one write |
| `delayed` | First delivery at 1,800 ms against a 500 ms target | Fail first delivery, pass write count |

## Architecture and tradeoffs

- **React, TypeScript and Vite** render the [sandbox](web/src/main.tsx), [timeline and comparison](web/src/Report.tsx), and [history](web/src/History.tsx). The client selects a scenario ID. Go produces the trace, diagnosis and verdict.
- **FastAPI** exposes [six operations](app/main.py). `GET /api/scenarios` supplies the catalog and sample. `POST /api/runs` accepts only a scenario selection such as `{"scenario":"rate-limit"}`. `GET /api/runs` lists 12 runs per page by descending save ID, so tied timestamps are stable. Set `unexpected_only=true` to filter before pagination. Send the last displayed ID as the exclusive `before` cursor and keep the same filter. `GET /api/runs/{id}` retrieves one report. `GET /api/runs/{id}/evidence` downloads its report and snapshot together. `POST /api/runs/{id}/rerun` re-executes a saved snapshot.
- **The Python adapter** [invokes a fixed local binary](app/runner.py) with `catalog`, `check` or `replay`. It caches the catalog and the independent expected values from `check` for the server process. Each replay receives one versioned JSON snapshot on stdin. Both sides cap input at 32 KiB and output at 128 KiB. FastAPI gives the worker three seconds of wall time. Missing, stalled or invalid workers return HTTP 503 and leave history unchanged. Starting a process per run keeps the interface small at the cost of process startup overhead.
- **The Go engine** embeds [owned fixtures](internal/engine/scenarios.json). [The local CRM](internal/engine/crm.go) compares fixed millisecond offsets to an inclusive deadline without sleeping. It checks HTTP status and the required top-level string fields of the saved success body. The healthy CRM response and single on-time webhook are the two baselines.
- **The webhook receiver** [deduplicates by event ID](internal/engine/webhook.go) within one run. Each run and baseline has independent state. This models processing semantics without a live queue, shared deduplication store or transport timing.
- **SQLite** [stores](app/history.py) the versioned input snapshot, original report, UTC creation time and optional parent ID. Changing a catalog entry preserves earlier replay inputs. A rerun computes a fresh report with the supported runner version. Unknown snapshot versions are rejected. This favors reproducibility over storage size. History grows until the operator archives or replaces the volume. An index of unexpected run IDs makes each normal page read at most 13 records and decode at most 12. An upgrade or a change to fixture targets can require a one-time rebuild in batches. It never reruns or edits saved traces.
- **Scope** is a single-user local demo. The paths shown in traces are synthetic operation names inside the Go process. There are no configurable targets, provider connections, login flows, background retries, real credentials or network time measurements. The 401 is a fixed synthetic response. Keep the unauthenticated service local.

**Design references.** [WireMock’s fixed delays](https://wiremock.org/docs/simulating-faults/) inspired the fault profiles. [Postman’s saved request and response examples](https://learning.postman.com/docs/use/send-requests/response-data/examples) inspired the baseline comparison. Integration Bench uses its own fixtures, advances a simulated clock and explains the failed contract check. Neither product is required.

To change a fixture, edit `internal/engine/scenarios.json`, keep its ID stable and review the [CI expectations](cmd/bench/check.go), [Go parity tests](internal/engine/engine_test.go), [API tests](tests/test_sandbox.py) and [browser tests](web/e2e/sandbox.spec.ts). Use ordered event offsets for webhooks. Keep the original v1 cases for replay tests. Rebuild the binary and restart the server, or rebuild the Compose image, to load changes.

## Development and verification

Use Go 1.24+, Python 3.12, Node 24 and npm. The commands below assume a POSIX shell at the repository root.

```sh
go build -o bin/bench ./cmd/bench
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm --prefix web ci
npm --prefix web run build
python -m uvicorn app.main:app --no-access-log --host 127.0.0.1 --port 8000
```

Stop Compose first if it is using port 8000. The default development database is `data/bench.sqlite3`. Set `BENCH_DB` to a different writable path to isolate it. For hot reload, run the API with `--reload` and use `npm --prefix web run dev` in another terminal. Vite proxies only `/api` to the local service.

To try [360 reproducible synthetic runs](tests/test_history.py) after building, use a disposable database from the repository root with the virtual environment active.

```sh
demo_db="$(mktemp -d)/history.db"
python -c 'from pathlib import Path; import sys; from tests.test_history import populate; populate(Path(sys.argv[1]))' "$demo_db"
BENCH_DB="$demo_db" python -m uvicorn app.main:app --no-access-log --host 127.0.0.1 --port 8001
```

Open [the history demo](http://127.0.0.1:8001) and choose **Run history** → **Unexpected failures only**. Look for **#180**, the first of 17 matches. It shares a timestamp with #179 and has 180 newer runs ahead of it in the full list. The rate-limit fixture expects 429 and the saved result is 401.

With the virtual environment active, run the checks from the repository root.

```sh
go test ./...
go vet ./...
./bin/bench check
ruff check app tests
ruff format --check app tests
python -m pytest -q
cd web
npx playwright install chromium
npm test
```

If Chromium is already installed, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` to its executable instead of downloading another browser. Playwright builds the UI through the npm test script and starts FastAPI on loopback port 8219 with a temporary database. The suite exercises all scenarios, comparisons, keyboard behavior, narrow layouts, recovery from a local service error and selected automated axe checks. Go tests cover deadline boundaries, event IDs and the original v1 reports. Python tests include API and CLI equivalence, worker failures, pagination and saved runs across catalog changes.

To exercise the running Compose image directly, use `BENCH_DOCKER=1 npx playwright test` from `web/`. This adds synthetic runs to that volume. To verify persistence, record a run ID, recreate the service with `docker compose down` and `docker compose up -d --wait`, then open that ID in **Run history** and rerun it.
