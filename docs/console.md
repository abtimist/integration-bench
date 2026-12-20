# Reading the console

On **Rate limited**, start with **Workflow failed**. The contact write needed 201 and received 429. The time check passed, and the response includes a 30-second retry delay. Open **Compare baseline** to see the same contact and its healthy response. To run the saved input again, open **Run history**, choose the original and select **Rerun**.

The flask note describes the current [CLI expectation](../cmd/bench/check.go). The UI does not execute a second regression test. A matching 429 can pass `bench check` when the verdict, failed check, timing, final event and healthy baseline agree. Use [`bench verify`](../README.md#share-a-failure-and-replay-it-offline) for an individual export. For webhooks, the console counts processing receipts and reads the **Contact writes** check separately. [Two deliveries produced one write](webhook.png).

## Reading a saved report

The verdict and diagnosis share a single band. The first failed check sits just below them. Sorting affects only the displayed rows. The original order survives in the report, export and CLI. The timeline stays chronological.

**Fixture expectation** explains what the bundled test expects. **Verify offline** gives the command for the saved file. The command is a local instruction, so opening the view never implies verification. The unsaved sample has no download or file command. In a webhook report, **Webhook processing** shows the delivery and write counts separately.

[Compare baseline](comparison.png) pairs the same input with the healthy and selected traces. Each side labels its own outcome above the JSON. **Copy** applies only to that body. Use **Export run** to preserve the checks, both traces and replay input together.

## Screens from Chromium

These screenshots use a local production build, a fresh history and the rate-limited report reopened from history. The response is selected. The 390 px links show the full page. The 320 px links show the first viewport.

| Viewport | [Previous report](https://github.com/abtimist/integration-bench/commit/c064b67f197aca9fb847f5034eac8a50f70891fb) | Light | Dark |
| --- | --- | --- | --- |
| 1440 × 900 | [Before](https://github.com/abtimist/integration-bench/blob/c064b67f197aca9fb847f5034eac8a50f70891fb/docs/sandbox.png) | [Desktop](sandbox.png) | [Desktop](dark.png) |
| 390 × 844 | [Before](https://github.com/abtimist/integration-bench/blob/c064b67f197aca9fb847f5034eac8a50f70891fb/docs/mobile.png) | [Phone](mobile.png) | [Phone](mobile-dark.png) |
| 320 × 568 | [Before](https://github.com/abtimist/integration-bench/blob/c064b67f197aca9fb847f5034eac8a50f70891fb/docs/phone320.png) | [Narrow](phone320.png) | [Narrow](phone320-dark.png) |

For saved run 1, the HTTP mismatch row occupied y=499–552 at 320 px and y=510–567 at 390 px, rounded to CSS pixels. Both fit in the first viewport. Long identifiers, lineage or increased text size can require scrolling. In the narrow comparison dialog, using the available width keeps “Response” intact in the check name.

## Design references and decisions

- The PostHog design reference informed the use of stronger type weights, small radii, one filled primary action, tinted explanations and dark code surfaces. The console keeps the existing two-arrow mark, locally bundled Inter and JetBrains Mono, and native controls. The scenario rail becomes a labeled select on small screens.
- The Pito Agency palette reference informed the blue action and mint accent. White text sits on `#106EBE`. The `#0FFCBE` focus outline, active navigation line and local indicator sit on navy. Pass and failure states pair labels with distinct icons. The JSON view uses a dark surface in both themes.
- [Impeccable](https://github.com/pbakaus/impeccable/blob/e27f603ee6259fd7a7bc1429b9006a1bb3f16bca/.agents/skills/impeccable/SKILL.md) (Apache 2.0) guided the Operate review of the existing app. The screenshot critique led to a stable scenario column, fewer panel boundaries and putting the first mismatch above the inspector.
- [shadcn/ui theming](https://ui.shadcn.com/docs/theming), [skills](https://ui.shadcn.com/docs/skills) and the [pinned guide](https://github.com/shadcn-ui/ui/blob/b19754fa65a9b47d361d1c4c3d4167505fdaf41c/skills/shadcn/SKILL.md) (MIT) informed foreground, surface, action and focus tokens. Native buttons, select and dialog fit the existing keyboard paths without a component migration.
- [React Bits Fade Content](https://reactbits.dev/animations/fade-content) and its [source](https://github.com/DavidHDev/react-bits/blob/b00cef80adb56762db207caf80dece9e4768de61/src/content/Animations/FadeContent/FadeContent.jsx) (MIT with Commons Clause) were reviewed for motion. Waiting for a scroll reveal or fade would delay reading a result. The console uses immediate state changes. No third-party template, launcher or animation runtime was added.

[Bruno reporting](https://docs.usebruno.com/bru-cli/run/reports) keeps request context with results. [Postman CLI reporting](https://learning.postman.com/docs/postman-cli/postman-cli-reporters) presents response codes, timing and failed tests. [WireMock verification](https://wiremock.org/docs/verifying/) pairs requests with nearby expected patterns. Together these informed the operation path next to the scenario, adjacent expected and actual columns, and a [same-input comparison](comparison.png). This was a documentation review. All measured behavior below is from Integration Bench.

## What the checks establish

The [Playwright suite](../web/e2e/sandbox.spec.ts) covers the seven fixtures, a focused history row during a pending read, retry after an uncertain rerun, dialog focus return, theme switching, reduced motion and the browser download. It checks that the command matches the suggested filename and stays absent on the sample. A local browser fixture exercises 288-character values at 320, 390, 741, 941 and 1440 px.

In Chromium 156, a separate probe sampled rendered text against the nearest opaque background on the report, comparison, duplicate delivery, history and guide, including both phone sizes for the report and comparison. Minimum sampled text contrast was 5.01 to 1 in light mode and 5.26 to 1 in dark mode. Sampled keyboard outlines were at least 4.85 to 1. The default run button pairs white text with blue at 5.26 to 1. These samples and selected axe checks cover part of accessibility. Physical devices, human participants and screen readers were outside this lab.

### Offline rehearsal

A browser-generated 3,962-byte export contained **201 Created** expected and **429 Too Many Requests** actual. A separate read-only container held only the Go executable and received the file over stdin with networking disabled and no mounted history. Verification exited 0 with `matched: true`, `workflow_passed: false` and `baseline_passed: true`. The original and second download were byte-identical. An earlier export also survived reopening its original run from the second history page after the UI change.

Separately, `replay` reproduced all six report fields and `check` matched all seven built-in scenarios. This is evidence for a deterministic simulation. It cannot establish the origin of an export or how a live provider or customer connector behaves.

## Timing and layout

Three paired Chromium runs at each viewport compared the production build at `c064b67` with this change. Each trial used a new browser process and an empty SQLite database. The order alternated within each viewport. The browser loaded the sample, saved it, opened and closed the comparison, selected the request and response and reopened the saved run from history.

The table pools consecutive animation frame intervals across the three trials, in milliseconds. The full set includes startup. The last column starts after the sample and fonts were ready and two animation frames had elapsed.

| Viewport and report | Intervals | p95 | Longest | Over 33.4 ms | p95 after sample ready |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1440 px · Previous | 191 | 66.8 | 350.0 | 13 | 16.8 |
| 1440 px · Revised | 196 | 66.6 | 333.4 | 14 | 16.8 |
| 390 px · Previous | 214 | 66.7 | 400.0 | 21 | 33.4 |
| 390 px · Revised | 201 | 66.7 | 316.6 | 17 | 33.3 |

All 12 trials recorded zero layout shift after excluding changes associated with recent input. Including those changes, the maximum sum per run was below 0.0005. These short, automated trials include browser startup, local requests and shared host scheduling. The simulated 84 ms response has no bearing on frame timing. The data cannot establish a change in human diagnosis time or predict performance on a physical phone.

[Earlier measurements and screenshots](https://github.com/abtimist/integration-bench/blob/c064b67f197aca9fb847f5034eac8a50f70891fb/docs/console.md) cover the preceding console design.
