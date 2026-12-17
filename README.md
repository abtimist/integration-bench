# Integration Bench

Reproduce a CRM sync failure, inspect the exact request and response, then compare the failed check with a passing run. Seven synthetic scenarios run entirely on one machine. No account, API key or live provider is required.

![Integration Bench showing a 429, its retry header, the request timeline and the expected 201](docs/sandbox.png)

[Compare two traces](docs/comparison.png) · [Inspect a webhook](docs/webhook.png) · [Phone layout](docs/mobile.png)

## Run locally

Use Docker with BuildKit and Docker Compose v2. The implementation lives on the work branch.

```sh
git clone --branch work/integration-bench https://github.com/abtimist/integration-bench.git
cd integration-bench
docker compose up --build -d --wait
```

Open [the sandbox](http://127.0.0.1:8000). The initial **Sample run** shows a failure without creating history. **Run scenario** saves your first trace. Use **Demo guide** in the header for a walkthrough.

Compose binds only to the loopback interface. One non-root container serves the browser assets and API on port 8000. The named volume `bench-data` holds `/data/bench.sqlite3`. Stop with `docker compose down` and start with `docker compose up -d --wait` to reuse history. Keep the same Compose project name to reuse the same volume.

Builds download dependencies. The running application uses same-origin assets, bundled fonts and local API calls. A build behind a corporate TLS proxy can optionally mount its public CA at build time with `docker build --secret id=build_ca,src=/path/to/ca.crt -t integration-bench-bench .`, then use `docker compose up --no-build -d --wait` from the default checkout directory.

## A two-minute interview demo

1. Run **Rate limited**. Select **Request sent** and **Response received**. The 84 ms response clears the timing check. HTTP status fails because the CRM returned 429. The retry header says to wait 30 seconds.
2. Choose **Compare baseline**. The identical contact produces 201 and a contact ID on the healthy path. Close with Escape. Run **Healthy sync** to see all three checks pass.
3. Run **Invalid schema**. HTTP now succeeds, yet the ID is a number. Point to the failed field path in **Checks**.
4. Run **Duplicate delivery** and select each receipt. The event ID repeats, the write count stays at one and both deliveries are acknowledged. **Delayed delivery** isolates a different issue. Processing succeeds after the delivery window.
5. Reload, open **Run history**, select the original failure and choose **Rerun**. The original stays intact. The new run records its parent and uses the saved input, fault and baseline.

On narrow screens the scenario list becomes a select menu. Use Tab to move between controls, Enter or Space to activate buttons, and Escape to close dialogs.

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

- **React, TypeScript and Vite** render the [sandbox](web/src/main.tsx), [timeline and comparison](web/src/Report.tsx), and [history](web/src/History.tsx). The client selects a scenario ID. The server owns the trace, diagnosis and verdict.
- **FastAPI** exposes [five operations](app/main.py). `GET /api/scenarios` supplies the catalog and sample. `POST /api/runs` accepts only a scenario selection such as `{"scenario":"rate-limit"}`. `GET /api/runs` lists saved runs newest first, with a `before` cursor. `GET /api/runs/{id}` retrieves one report. `POST /api/runs/{id}/rerun` re-executes a saved snapshot.
- **The local CRM** reads [owned fixtures](app/scenarios.json). [The runner](app/runner.py) compares fixed millisecond offsets to an inclusive deadline without sleeping. It checks HTTP status and the required top-level string fields of the saved success body. The healthy CRM response and single on-time webhook are the two baselines.
- **The webhook receiver** [deduplicates by event ID](app/webhooks.py) within one run. Each run and baseline has independent state. This models processing semantics without a live queue, shared deduplication store or transport timing.
- **SQLite** [stores](app/history.py) the versioned input snapshot, original report, UTC creation time and optional parent ID. Changing a catalog entry preserves earlier replay inputs. A rerun computes a fresh report with the supported runner version. Unknown snapshot versions are rejected. This favors reproducibility over storage size. History grows until the operator archives or replaces the volume.
- **Scope** is a single-user local demo. The paths shown in traces are in-process mock operations. There are no configurable targets, provider connections, login flows, background retries, real credentials or network time measurements. The 401 is a fixed synthetic response. Keep the unauthenticated service local.

To change a fixture, edit `app/scenarios.json`, keep its ID stable, and update the corresponding expected outcome in [the Python tests](tests/test_sandbox.py) and [browser tests](web/e2e/sandbox.spec.ts). Use ordered event offsets for webhooks. Rebuild the image or restart the local server to reload fixtures.

## Development and verification

Use Python 3.12, Node 24 and npm. The commands below assume a POSIX shell at the repository root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm --prefix web ci
npm --prefix web run build
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Stop Compose first if it is using port 8000. The default development database is `data/bench.sqlite3`. Set `BENCH_DB` to a different writable path to isolate it. For hot reload, run the API with `--reload` and use `npm --prefix web run dev` in another terminal. Vite proxies only `/api` to the local service.

With the virtual environment active, run the checks from the repository root.

```sh
ruff check app tests
ruff format --check app tests
python -m pytest -q
cd web
npx playwright install chromium
npm test
```

If Chromium is already installed, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` to its executable instead of downloading another browser. Playwright builds the UI through the npm test script and starts FastAPI on loopback port 8219 with a temporary database. The suite exercises all scenarios, comparisons, keyboard behavior, narrow layouts, recovery from a local service error and selected automated axe checks. Python tests include deadline boundaries, event deduplication, pagination and fixture changes across restarts.

To exercise the running Compose image directly, use `BENCH_DOCKER=1 npx playwright test` from `web/`. This adds synthetic runs to that volume. To verify persistence, record a run ID, recreate the service with `docker compose down` and `docker compose up -d --wait`, then open that ID in **Run history** and rerun it.
