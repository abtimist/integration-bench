# Local defensive review

Reviewed [3b869e0](https://github.com/abtimist/integration-bench/commit/3b869e0182228dc8e1c7be3f0cfd3bc8a37b3aac) after the [backup and restore rehearsal](operations.md#what-the-local-rehearsal-verified). The boundary is one operator, one trusted machine and synthetic data. Keep the service on loopback. This review does not establish production readiness.

## Evidence before the change

The table records the starting revision. Severity ranks the remaining risk to this local workflow. A pass covers the named property only. The review used source inspection, existing tests, an ordinary Chromium run and read-only SQLite checks. No adversarial requests or live integrations were used.

| Area | Status | Severity | Evidence and limits |
| --- | --- | --- | --- |
| 1. Configuration and UTC | Pass | — | [Compose](../compose.yaml) publishes on 127.0.0.1. The [image](../Dockerfile) listens inside Docker as UID 10001 and sets `BENCH_DB` on the named volume. [History.record](../app/history.py) stores aware UTC. [History.tsx](../web/src/History.tsx) localizes for display. Both saved timestamps ended in `+00:00`. [History tests](../tests/test_history.py) check tied timestamps and ID order. |
| 2. Secrets and access | Pass | — | [Catalog](../internal/engine/catalog.go) generates synthetic data. No provider keys or credential flows. [.dockerignore](../.dockerignore) limits build inputs. The optional public CA is a build mount. The [401 test](../tests/test_sandbox.py) covers a fixed response. |
| 2. Browser writes | Gap | Medium | Both [original POST handlers](https://github.com/abtimist/integration-bench/blob/3b869e0182228dc8e1c7be3f0cfd3bc8a37b3aac/app/main.py) append history without checking browser origin. A rerun needs only a saved ID. Its optional request ID groups retries and cannot identify a caller. An unintended append could change which evidence appears newest. This finding is from source review. |
| 2. User accounts, roles and credential rotation | Not applicable | — | The [local scope](../README.md#architecture-and-tradeoffs) has no accounts. Anyone with local access to the API can read synthetic history and use the service. No shared-host access controls were assessed. |
| 2. Input, output and logs | Pass | — | [Selection and export](../app/main.py) restrict scenario IDs, validate numeric IDs and send JSON attachments with `no-store`. [Worker](../app/runner.py) uses fixed arguments, 32 KiB input, 128 KiB output, a three-second timeout and discarded stderr. [Report.tsx](../web/src/Report.tsx) renders JSON as text. Ordinary Uvicorn access logs included request paths and status, with no reports or request bodies observed. [Protocol tests](../tests/test_worker.py) cover errors. |
| 2. HTTP request size | Gap | Low | The [original selection route](https://github.com/abtimist/integration-bench/blob/3b869e0182228dc8e1c7be3f0cfd3bc8a37b3aac/app/main.py) validated parsed JSON. The worker limit did not cap bytes read by FastAPI before parsing. See the [follow-up](#selection-size-follow-up). |
| 3. Errors, constraints and persistence | Pass | — | [API](../app/main.py) distinguishes missing, unsupported and unavailable runs. [History](../app/history.py) binds SQL parameters, enables foreign keys on writes and commits the child and unique parent/request mapping together. [Rerun tests](../tests/test_rerun.py) cover overlap, restart and fresh attempts. [Worker failures](../tests/test_worker.py) leave no workflow row. First saves and unkeyed reruns are separate writes by design. |
| 3. Storage failures | Unverified | Low | [History.record](../app/history.py) uses transaction rollback. The [API](../app/main.py) has no SQLite-specific error response. Disk exhaustion, interrupted commits and power loss were not exercised. |
| 4. Query bounds, indexes and cleanup | Pass | — | [History.page](../app/history.py) returns at most 12 rows and closes the connection on early return. SQLite query plans used the integer primary key for paging and the composite index plus child primary key for retries. [360-run test](../tests/test_history.py) checks pagination and filtering. [Worker](../app/runner.py) cancels the timer and closes the process. |
| 4. Retention and scan cost | Gap | Low | [Filtered history](../app/history.py) can decode every remaining report when matches are sparse. The response is bounded but the scan and volume growth have no fixed limit. No large-scale latency claim. |
| 4. Schema changes | Pass | — | The [prior rehearsal](operations.md#what-the-local-rehearsal-verified) verified the additive rerun table and separate restore. Both snapshots used SQLite `user_version` 0. This covers that transition only. |
| 5. Browser, API and CLI parity | Pass | — | [Browser](../web/src/api.ts) → [FastAPI](../app/main.py) → [fixed CLI](../app/runner.py) → [Go engine](../internal/engine/engine.go). [Parity tests](../tests/test_worker.py) compare all seven reports. [History classification](../app/history.py) reads current [check targets](../cmd/bench/check.go) and filters failed workflows only. [Verify](../cmd/bench/evidence.go) runs the same engine on saved inputs and compares the new report with the recorded one. |
| 6. Hygiene, types and dependencies | Pass | — | [Strict TypeScript](../web/tsconfig.json), [npm lock](../web/package-lock.json), [pinned Python dependencies](../requirements.txt) and [standard-library Go](../go.mod). [Worker](../app/runner.py) validates typed reports at runtime. Some Python mappings are untyped and [browser JSON](../web/src/api.ts) relies on the API contract. |
| 6. Dependency assurance | Unverified | Low | [Image tags](../Dockerfile) can move. Python pins versions without artifact hashes. No package provenance, advisory sweep or independent full static type audit was performed. |

## One change to protect saved history

An engineer relies on run order and parent links to choose evidence to share. Both browser writes already carry their origin. [The API](../app/main.py) now checks each supplied `Origin` against the request scheme, host and port, and requires `same-origin` when `Sec-Fetch-Site` is present. A mismatch returns 403 before saving. [In-process tests](../tests/test_write_origin.py) cover both routes, including the unchanged original export. During verification, Vite's proxy shorthand rewrote the host and a normal development save returned 403. [The dev proxy](../web/vite.config.ts) now preserves the browser-facing host.

Local API clients can still omit both headers. The server trusts its request host. These checks cannot authenticate callers or isolate local processes. Keep the loopback binding.

### Verification after the change

- **Browser writes passed.** Seven in-process policy cases included local API clients with no browser headers and a development port different from the request port. Chromium saved and reran through the built app, Vite and Docker. In each fresh history, #2 linked to #1 and re-exporting #1 produced the same 3,962 bytes. SQLite integrity and foreign key checks passed on the local and Docker copies.
- **Offline handoff passed.** A separate container with networking disabled and no history volume ran `bench verify` on the browser download. Its stdout matched the host CLI byte for byte. `replay` reproduced the engine fields and `check` matched all seven fixtures, including five failed workflows. These commands exited zero.
- **Regression coverage.** 59 Python tests, 16 top-level Go tests (34 including subtests) and 24 [Chromium tests](../web/e2e/sandbox.spec.ts) each on the local server and Docker passed. Ruff, Go vet, Prettier and the TypeScript production build passed. The isolated Linux Compose project used loopback port 8669 and a separate volume. To fit local storage, the test build pinned the Dockerfile's base tags to cached digests and mounted the documented public build CA. Floating tags, other browsers and deployment configurations remain unverified.

## Selection size follow-up

**Pass for the selection route.** At [d885154](https://github.com/abtimist/integration-bench/blob/d88515433649b0c8166621aee8320c9153b90ed6/app/main.py), FastAPI's application and route limits both defaulted to `None`, leaving the body unbounded before JSON decoding. Chromium sent 22–29 bytes for the seven [scenario selections](../web/src/main.tsx). [Rerun](../web/src/rerun.ts) sent zero body bytes and carried its request ID in a header.

The [only route that parses JSON](../app/main.py) now uses FastAPI's built-in `max_body_size=1024`. The fixed ceiling allows room for formatting. It counts body bytes, including whitespace, for requests with or without a declared length. A larger selection returns [HTTP 413](operations.md#when-a-save-returns-http-413) without echoing input. This limit is independent of the 32 KiB CLI and worker input limit.

[Boundary tests](../tests/test_selection_size.py) use the same valid selection padded with spaces. At 1,024 bytes the run saves. At 1,025 bytes the request never reaches the JSON decoder, history stays unchanged and the original report and download still match. These checks cover ordinary fixed-length and streamed selections. They do not measure throughput or impose limits on other routes.

On loopback with both Uvicorn and Compose, fixed-length and chunked requests returned 201 at 1,023 and 1,024 bytes, then 413 at 1,025. Each browser session saved a rate-limited run and reran it. The child kept its parent link and the original 3,962-byte export stayed identical through all six requests. The host and container CLIs agreed on `verify`, `replay` and all seven fixture checks. FastAPI 0.168.1 was already pinned in both installations. The [version floor](../requirements.in) now reflects the tested version.

## Dec 23 support handoff checklist

An engineer has a failed synthetic contact write. A second engineer needs to identify the failed check and reproduce the finding without access to the original installation. Use a compatible CLI and the exported file. The current lab cannot establish whether a change to an actual connector fixes the problem.

1. **Verified scope.** A saved workflow can fail while replay matches and fixture checks pass. The [CLI guide](../README.md#share-a-failure-and-replay-it-offline) distinguishes the three commands. A match excludes local history metadata and cannot prove provenance, rule out coordinated changes to both halves of a file or establish actual Salesforce behavior.
2. **Next step.** Rehearse the one-minute walkthrough below with the server running, the CLI built and a terminal ready at the checkout root. The times are a presentation plan. No independent usability or speed measurement has been made.
3. **Proposed experiment only.** Before expanding the claim, compare an ordinary Go test, local fixtures, instructions and captured output with a bundle for the same owned synthetic adapter. Both routes must execute the adapter. The proposed contract is a bounded retry from 429 to 201 with one creation. Require detection of terminal handling, acceptance of a fix and rejection of inconsistent evidence. No adapter or participant study was part of this review.

| Time | Show | Explain |
| --- | --- | --- |
| 0–10 s | **Rate limited** → **Run scenario** | “A teammate needs to reproduce this failed synthetic write without my database.” |
| 10–25 s | **HTTP status** and **Compare baseline** | “The same request gets 201 on the healthy trace and 429 here. The 84 ms response meets the deadline. The status check fails.” |
| 25–45 s | Close the comparison, **Export run** and run `./bin/bench verify < ~/Downloads/bench-run-1.json` with the actual download path | “The CLI recomputed the report offline. The failure matches, so verification exits zero and the workflow still fails.” |
| 45–60 s | Point to `workflow_passed: false` and `matched: true` | “Replay runs the saved input. Verify compares the report. Check tests today's bundled fixtures, where this 429 is intentional. This establishes reproducibility of a simulation.” |

The research brief proposes a later screening threshold of three correct independent diagnoses and reproductions out of four, at least 30% improvement in median paired diagnosis time and packaging effort no greater than time saved. Those are proposed criteria only. A simulator-only comparison would not qualify. No adoption, comparative performance or Salesforce-specific demand has been established.
