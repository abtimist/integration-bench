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

## Follow-up · can the recipient check the file?

This automated lab used two fresh checkouts of [3054a70](https://github.com/abtimist/integration-bench/commit/3054a7018912d6654683ae7d11b2c200bfcca3f0). The only instructions for the initial exercise were the README and a browser export. No human participants took part. The sender followed the development setup using a clean SQLite database and loopback port 8635 because another demo occupied 8000. In one Chromium trial, navigation to the sample 201 versus 429 check took 516 ms. Clicking **Run scenario** to the saved diagnosis took 118 ms. The download completed 668 ms after navigation began.

The recipient received only `bench-run-1.json`. A cold Go build on the sender took 7.83 s. The recipient built with a warm Go cache and module downloads disabled. With the sender stopped, `./bin/bench replay < bench-run-1.json > reproduced.json` returned 0 in about 3 ms and reproduced all six engine fields. The recipient needed no database, web dependencies or account.

**Friction.** Changing the snapshot latency in a copy from 84 to 85 ms left the HTTP failure unchanged. Replay still exited 0 because it completed. The catalog check also exited 0 because the installed fixtures were unchanged. Determining whether this particular export still matched required a manual comparison.

[Verify an export](../README.md#share-a-failure-and-replay-it-offline) now performs that comparison with the same engine. These are the observed outcomes.

| Experiment | Result |
| --- | --- |
| Verify the original 429 or its saved rerun | Exit 0, workflow failed, baseline passed, report matched |
| Change the latency only in the file's snapshot | Exit 1 with differences in duration, checks and steps |
| Change only a recorded HTTP check or baseline duration | Exit 1 with the corresponding recorded and replayed values |
| Supply truncated JSON, an incomplete report, a bare snapshot or version 2 of either format | Exit 2 with an explanation on stderr |
| Rebuild a disposable copy with 85 ms in the catalog and keep the original export | Catalog check exited 1. The export verified at 84 ms and the full replay stayed byte-identical |

The original download retained its SHA-256 digest throughout. Reopening run 1 after rerunning it produced the same file. The new child pointed to run 1. Verification checks consistency between two parts of one file, so it cannot prove provenance.

### Reporting context

[Postman collection reports](https://learning.postman.com/docs/postman-cli/postman-cli-reporters) include responses, timings and test counts. [Bruno reports](https://docs.usebruno.com/bru-cli/run/reports) support JSON, JUnit and HTML. Bruno documents using collection paths for stable JUnit test identities in v4.

Two individual Bruno requests helped frame this audit. [Issue 6219](https://github.com/usebruno/bruno/issues/6219) describes difficulty distinguishing same-named requests without folder context. Here the verification output carries the scenario ID, workflow group and operation path. [Issue 9118](https://github.com/usebruno/bruno/issues/9118) asks to inspect an exact CLI execution in Desktop without sending the request again. This exercise covers the reverse direction. The browser export preserves the original report and the CLI separately computes a new one. These are historical user reports and a documentation review. Neither product was evaluated for current behavior.

## Keyboard focus when opening a saved run

At [ee5845a](https://github.com/abtimist/integration-bench/commit/ee5845add92935388d17e04501c41f98680f2c35), the original 320-pixel history test passed 12 isolated repeats. A keyboard-only trace in Chromium 156 reproduced the intermittent failure with CPU throttling set to 5×. In 9 of 60 opens the animation frame tried to focus **Run history** while React was still preparing **Rate limited**. Focus ended up on the document body. This happened with both normal responses (6 of 50) and responses held for 280 ms (3 of 10). The report heading also had its outline explicitly suppressed when it did receive focus.

The [report screen](../web/src/main.tsx) now focuses its own heading when React commits the view. While a saved run loads, the [history row](../web/src/History.tsx) keeps focus and ignores repeat activation. A scroll margin leaves room for its outline. The Go engine and exported file format are unchanged.

After the change, all 60 throttled opens and 70 unthrottled opens at 320 pixels focused the visible report heading with a solid 3-pixel outline. The viewports were 568 and 900 pixels tall. All 20 delayed reads kept the selected row focused while loading. In 26 comparison dialog cycles, focus moved to **Close** and returned to **Compare baseline**. An additional check opened the tenth row after scrolling, then simulated a failed local read. The row retained focus on error and Enter successfully retried it.

### Reproduce the keyboard checks

With the development dependencies and CLI built, run these commands from the checkout.

```sh
cd web
npm run build
npx playwright test -g 'Keyboard focus follows|Open and rerun a previous scenario at 320' --workers=1 --repeat-each=8
```

The [keyboard test](../web/e2e/sandbox.spec.ts) uses Tab, Shift+Tab, Enter and Escape at 320 × 568. It holds a real local read until the pending state has been checked. It tests the outline, viewport bounds and whether the focused element is reachable at its center. The original history test also runs at 320 × 900.

| Action | Expected focus |
| --- | --- |
| Open the guide and press Escape | Close, then Demo guide |
| Tab down ten history rows and press Enter twice during a pending read | Selected row with a visible outline, one read |
| Finish opening the saved run | Rate limited heading at the top of the report |
| Tab and rerun | Rerun button, still focused when the ID changes |
| Tab twice and compare | Export run, Compare baseline, then Close |
| Activate Close | Compare baseline |

[W3C Focus Visible](https://www.w3.org/WAI/WCAG22/Understanding/focus-visible.html) calls for a persistent visible focus indicator. [Focus Not Obscured (Minimum)](https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html) requires that author content leave at least part of the focused control visible. Checking the full row outline here is a stricter local test. [W3C dialog guidance](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) informed the trigger return checks.

[Chakra UI issue 7965](https://github.com/chakra-ui/chakra-ui/issues/7965) and [Material UI issue 40624](https://github.com/mui/material-ui/issues/40624) describe keyboard focus loss when loading controls become disabled. These historical reports provided context. The measurements above come from local browser automation with synthetic runs. No human participants or screen readers were involved.
