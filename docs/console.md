# Reading the console

On **Rate limited**, start with **Workflow failed**. The contact write needed 201 and received 429. The time check passed, and the response includes a 30-second retry delay. Open **Compare baseline** to see the same contact and its healthy response. To run the saved input again, open **Run history**, choose the original and select **Rerun**.

The flask note describes the current [CLI expectation](../cmd/bench/check.go). The UI does not execute a second regression test. A matching 429 can pass `bench check` when the verdict, failed check, timing, final event and healthy baseline agree. Use [`bench verify`](../README.md#share-a-failure-and-replay-it-offline) for an individual export. For webhooks, the console counts processing receipts and reads the **Contact writes** check separately. [Two deliveries produced one write](webhook.png).

## What changed on screen

The old view separated the diagnosis from the checks with the timeline and JSON. The current view puts the failed rows directly under the diagnosis and retains the original order in the report, export and CLI. A single scenario column becomes a native select on phones. The timeline stays chronological. The report keeps the run ID, parent, replay action and export visible together.

These captures came from local production builds in Chromium. Each used a fresh database, the same rate-limited run reopened from history and the response selected. The phone links at 390 px show the full page. At 320 px they show only the first viewport.

| Browser viewport | [Previous console](https://github.com/abtimist/integration-bench/commit/39865f9871c221ef17c8cb9a733de4909588b983) | Light | Dark |
| --- | --- | --- | --- |
| 1440 × 900 | [Before](before/sandbox.png) | [After](sandbox.png) | [After](dark.png) |
| 390 × 844 | [Before](before/mobile.png) | [After](mobile.png) | [After](mobile-dark.png) |
| 320 × 568 | [Before](before/phone320.png) | [After](phone320.png) | Tested in Chromium |

At the top of the page the HTTP mismatch row moved from y=1095 to y=508 at 390 px wide and from y=1186 to y=498 at 320 px. The latter row ends at y=549, inside the 568 px viewport. These are rounded CSS coordinates for run 1. Longer labels or replay lineage can use more room.

## Design references and decisions

- The Pito Agency palette reference informed the blue action and mint accent. White text sits on `#106EBE`. The `#0FFCBE` focus outline, active navigation line and local indicator sit on navy. Pass and failure states pair labels with distinct icons. The JSON view uses a dark surface in both themes.
- [Impeccable](https://github.com/pbakaus/impeccable/blob/e27f603ee6259fd7a7bc1429b9006a1bb3f16bca/.agents/skills/impeccable/SKILL.md) (Apache 2.0) guided the Operate review of the existing app. The screenshot critique led to a stable scenario column, fewer panel boundaries and putting the first mismatch above the inspector.
- [shadcn/ui theming](https://ui.shadcn.com/docs/theming), [skills](https://ui.shadcn.com/docs/skills) and the [pinned guide](https://github.com/shadcn-ui/ui/blob/b19754fa65a9b47d361d1c4c3d4167505fdaf41c/skills/shadcn/SKILL.md) (MIT) informed foreground, surface, action and focus tokens. Native buttons, select and dialog fit the existing keyboard paths without a component migration.
- [React Bits Fade Content](https://reactbits.dev/animations/fade-content) and its [source](https://github.com/DavidHDev/react-bits/blob/b00cef80adb56762db207caf80dece9e4768de61/src/content/Animations/FadeContent/FadeContent.jsx) (MIT with Commons Clause) were reviewed for motion. Waiting for a scroll reveal or fade would delay reading a result. The console uses immediate state changes. No third-party template, launcher or animation runtime was added.

[Bruno reporting](https://docs.usebruno.com/bru-cli/run/reports) keeps request context with results. [Postman CLI reporting](https://learning.postman.com/docs/postman-cli/postman-cli-reporters) presents response codes, timing and failed tests. [WireMock verification](https://wiremock.org/docs/verifying/) pairs requests with nearby expected patterns. Together these informed the operation path next to the scenario, adjacent expected and actual columns, and a [same-input comparison](comparison.png). This was a documentation review. All measured behavior below is from Integration Bench.

## Browser checks

The [Playwright suite](../web/e2e/sandbox.spec.ts) runs against the production build. It exercises all seven scenarios, keyboard navigation through pending history reads, dialog focus return, the saved export and replay. Dark system preference, a keyboard theme override, persistence across reload, reduced motion and a fully visible 429 row are checked at 320, 390 and 1440 px. A local browser-only test inserts a 288-character unbroken value in a check, JSON and a header, then checks for clipping in the report and comparison at 320, 390, 741, 941 and 1440 px.

In addition to selected axe checks, a local probe sampled computed text colors against the nearest opaque background on the rate-limit run, comparison, duplicate run, history and guide in both themes, including phone layouts. The lowest sampled text contrast was 5.01 to 1 in light and 5.26 to 1 in dark. White on the blue run button measured 5.26 to 1. Sampled keyboard outlines against their surroundings were at least 4.85 to 1. No active page animations appeared at the tested reduced-motion checkpoints.

## Timing and layout

Each build ran six times per viewport, alternating which build ran first. A fresh headless Chromium 156 process loaded the light theme from a local production build with an empty SQLite history. Playwright opened the sample, ran it, opened and closed the comparison, selected request then response and reopened the run from history. The script waited for fonts and two animation frames at each checkpoint.

The table pools consecutive `requestAnimationFrame` timestamp gaps across six runs per row, rounded to 0.1 ms. The 95th percentile uses the nearest rank. The last column gives the largest per-run sum of `layout-shift` values, including shifts near user input. Every entry observed by `PerformanceObserver` had recent input, so the sum **excluding** those entries was zero in all 24 runs.

| Viewport and build | Intervals | p95 gap | Longest gap | Gaps over 33.4 ms | Max shift sum with input |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1440 × 900 before | 287 | 49.9 ms | 183.3 ms | 15 | 0.005447 |
| 1440 × 900 after | 285 | 66.6 ms | 266.6 ms | 22 | 0.000092 |
| 390 × 844 before | 287 | 33.4 ms | 133.3 ms | 12 | 0.000015 |
| 390 × 844 after | 284 | 49.9 ms | 166.7 ms | 15 | 0.000482 |

Frame gaps increased across the full flow. To locate them, the last three runs per build and viewport also marked when the sample and its fonts were ready. On the new desktop view, 12 of 13 gaps over 33.4 ms in that subset began before readiness. On the new phone view all 10 did. After readiness, the p95 gaps were 16.8 ms before and 16.7 ms after on desktop, and 16.7 ms before and 16.8 ms after on the phone viewport. The longest post-readiness gap in the new build was 66.6 ms.

These small samples include Chromium startup work within the page, local requests, font loading and automation on a shared Linux host. They cannot isolate the cause of the change or predict real device performance. The browser measurements are independent of the simulated 84 ms CRM response. The review used synthetic fixtures, with no human participants, physical phones, screen readers or full accessibility certification.
