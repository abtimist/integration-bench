# Read one run from click to verdict

Start with a single question. Why did a contact write fail in 84 ms when the client allows 1,000 ms?

## Run the smallest example

With Go 1.24 or newer, run these commands at the repository root.

```sh
go build -o bin/bench ./cmd/bench
./bin/bench run rate-limit
./bin/bench check
```

If you already started Compose, use `docker compose exec -T bench /srv/bin/bench run rate-limit`. Either way the fixture is inside the binary.

In the first JSON report find `result.checks`. The time check passes. The server returned **429 Too Many Requests** where the workflow expected **201 Created**. Look under `result.steps[1].headers` for the retry delay. Then compare `baseline.steps[1]`. The same contact was accepted there.

`bench check` asks a second question. Did each example behave as designed? The rate-limited write has `workflow_passed=false` and `matched=true`. That is a successful regression check. An unexpected success or a different failure would exit 1.

## Follow the code

1. **Start in [main.go](../cmd/bench/main.go).** Go calls `main`, which passes the arguments to `run`. The `run rate-limit` branch looks up a snapshot and calls `report`. A snapshot bundles a synthetic request, an injected fault, a healthy comparison and a deadline.
2. **Read [catalog.go](../internal/engine/catalog.go).** The Go compiler includes [scenarios.json](../internal/engine/scenarios.json) in the executable. `Catalog` combines those fixtures with the sample contact. Change a fixture and rebuild the binary to pick it up.
3. **Step into [Execute](../internal/engine/engine.go).** It validates the v1 snapshot and evaluates both profiles. [syncContact](../internal/engine/crm.go) compares elapsed time, status and, for successful writes, the response shape. [deliver](../internal/engine/webhook.go) keeps one write per event ID. Each invocation starts fresh.
4. **Follow the browser route.** The Run button in [main.tsx](../web/src/main.tsx) posts a scenario ID to [FastAPI](../app/main.py). Python obtains the saved input from the cached Go catalog. [History.record](../app/history.py) calls the [worker adapter](../app/runner.py), which sends the snapshot to `bin/bench replay` over stdin. This reaches the same `Execute` function as the CLI. Python validates the report, saves it in SQLite and returns it with a run ID. [Report.tsx](../web/src/Report.tsx) displays the failed check.
5. **Try a rerun.** Run history reads the original report. Rerun executes the stored snapshot again without reading current fixture values. The new row points to the original. The CLI itself has no database and writes no history.

### Take the failure with you

Choose **Export run** on that saved report. Run `./bin/bench verify < bench-run-1.json` with the downloaded filename. Expect `matched: true` and `workflow_passed: false` when the original 201 versus 429 failure repeats. To inspect the full recomputed timeline, use `./bin/bench replay < bench-run-1.json`. See the [first-run audit](first-run-audit.md) for the lab steps behind this feature.

## Pick a test

| If you change | Start here |
| --- | --- |
| A deadline or duplicate handling | [TestTimeBoundaries and TestReceiverKeysByID](../internal/engine/engine_test.go) |
| The CI pass criteria | [TestUnexpectedSuccessAndDifferentFailureFailCI](../cmd/bench/main_test.go) and the independent [expectations](../cmd/bench/check.go) |
| API or CLI output | [test_cli_and_browser_api_have_identical_reports](../tests/test_worker.py) |
| Exported evidence | [test_export_replays_archived_inputs](../tests/test_sandbox.py) and [TestVerifyRecordedFailure](../cmd/bench/evidence_test.go) |
| Replay behavior | [test_v1_history_before_go_migration](../tests/test_sandbox.py) |
| The timeline or a keyboard action | [Chromium sandbox tests](../web/e2e/sandbox.spec.ts) |

For a first exercise, run `go test ./internal/engine -run TestTimeBoundaries -v`. In that test a response at the exact deadline is accepted. Add a case one millisecond earlier and run it again. No timer or live CRM is involved.

Keep [the captured v1 cases](../internal/engine/testdata/v1.json) as historical evidence. They came from the Python implementation at [6d7e2e1](https://github.com/abtimist/integration-bench/commit/6d7e2e13f7c9354b5f85872c260f3960db7b4580). When intentionally evolving current fixtures, review the catalog parity assertion separately from the saved-report regression test.
