# First-run audit · from a 429 to a reproducible report

**Finding.** The screen already explained the failed HTTP check and offered a passing baseline. History reproduced the failure on the same installation. The missing step was taking that evidence to another machine. **Copy JSON** yielded only `error`, `message` and `retry_after`. The saved report API included the checks but omitted the replay input. A teammate running the scenario by name could get a different fixture after a catalog change.

**Decision.** Add one **Export run** action on saved reports. Keep the check values, timeline, baseline, run metadata and original snapshot together in one readable file. The [existing Go CLI](../cmd/bench/main.go) accepts that file and computes a fresh report. There is no upload, hosted link or second simulation path.

## Baseline observations

One automated lab run used a [clean checkout at a2fc8e8](https://github.com/abtimist/integration-bench/commit/a2fc8e8edde46c96a249025e5804d3593b4d092f), a fresh SQLite file, local FastAPI serving a production build and headless Chromium 156 via Playwright. Go 1.26.12 used a warm build cache. Python 3.12 already had the dependencies installed. Node 24 ran a fresh `npm ci`. These are single wall-clock observations including automation overhead. No users participated. The 84 ms CRM latency is a fixture value independent of these measurements.

| Action | Observed result | Elapsed |
| --- | --- | ---: |
| Build the CLI, install web packages, build the UI | All completed | 0.70 s, 3.84 s, 4.59 s |
| Open the sandbox | Sample run visible | 474 ms |
| Choose **Run scenario** | HTTP status failed, expected 201 Created and received 429 Too Many Requests | 142 ms |
| Choose **Compare baseline** | Status comparison row visible | 61 ms |
| Reload, open history, reopen run 1 and rerun | Run 2 visible | 292 ms |

The [CI instructions](../README.md#run-in-ci-or-from-a-terminal) already distinguished a workflow failure from a regression. Running `bench run rate-limit` returned 0 with a failed workflow. Running `bench check > bench-check.json` returned 0 with seven matches. To test exit 1, a disposable archive of the same checkout changed only the rate-limit fixture's `latency_ms` from 84 to 85 and rebuilt the CLI. Exactly one row reported a mismatch, with both durations visible. `bench check extra` returned 2. No fixture change was retained.

## Reporting patterns reviewed

- [Postman run results](https://learning.postman.com/docs/tests-and-scripts/running-collections/intro-to-collection-runs/debug-run-results/) distinguish failed tests from runtime errors. Its [desktop export](https://learning.postman.com/docs/tests-and-scripts/running-collections/intro-to-collection-runs/export-collection-runs/) lets a teammate inspect saved results. Here the saved result travels with the input needed for a local replay.
- [WireMock verification](https://wiremock.org/docs/verifying/) pairs requests and nearby request patterns to explain differences. Here each workflow check already has an exact expectation, so the file preserves those expected and actual values alongside the healthy trace.

This comparison used first-party documentation. Neither product ran in the lab.

## Reproduction check after the change

Reopen run 1 from the original database. Tab from **Rerun #1** to **Export run** and press Enter. Saving the 3,962-byte JSON took 9 ms in one local trial. Running `./bin/bench replay < bench-run-1.json` and parsing the output took 4 ms. All six engine fields matched the archived report, including every check in the result and baseline.

The [API tests](../tests/test_sandbox.py) exported and replayed all seven scenarios after replacing the corresponding test catalog entries. The [Go tests](../cmd/bench/main_test.go) changed a recorded verdict and confirmed that the snapshot still determined the outcome. Chromium exercised keyboard downloads at 320 and 1,280 pixels locally and against a fresh non-root Docker container. A saved export remained byte-for-byte identical after a container restart.
