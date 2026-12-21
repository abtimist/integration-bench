import { readFile } from "node:fs/promises";
import { test, expect, type Locator } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("healthy and rate-limited writes from the sandbox", async ({ page }) => {
  const external: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).hostname !== "127.0.0.1")
      external.push(request.url());
  });
  const violations: string[] = [];
  page.on("console", (msg) => {
    if (/content security policy/i.test(msg.text()))
      violations.push(msg.text());
  });
  const documentResponse = await page.goto("/");
  expect(documentResponse?.headers()["content-security-policy"]).toContain(
    "default-src 'self'",
  );

  const button = (name: string | RegExp) => page.getByRole("button", { name });
  await expect(page.getByText("Sample run")).toBeVisible();
  await button("Healthy sync").click();
  await button("Run scenario").press("Enter");
  await expect(
    page.getByRole("heading", { name: "Contact created" }),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Checks" }).getByText("3 of 3 passed"),
  ).toBeVisible();
  await button("Rate limited").click();
  await button("Run scenario").click();
  await expect(page.getByText(/^Run #/)).toBeVisible();
  await expect(
    page.getByRole("row", { name: /Failed HTTP status/ }),
  ).toContainText("429 Too Many Requests");
  await expect(page.getByText("Workflow failed")).toBeVisible();
  await expect(page.getByText(/expects 429 for this fixture/)).toBeVisible();
  await expect(page.locator("dd").last()).toHaveText("30");
  await button(/Request sent/).press("Enter");
  await expect(
    page.getByRole("region", { name: "Inspector" }).locator("pre"),
  ).toContainText("avery@example.test");
  await button(/Response received/).click();
  await expect(
    page.getByRole("region", { name: "Inspector" }).locator("pre"),
  ).toContainText("rate_limit_exceeded");
  await button("Compare baseline").press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("row", { name: /HTTP status/ })).toContainText(
    "201 Created",
  );
  await expect(dialog.locator("pre").first()).toContainText("ct_0142");
  await expect(
    dialog.getByRole("heading", { name: "Healthy baseline Passed" }),
  ).toBeVisible();
  await expect(
    dialog.getByRole("heading", { name: "Rate limited Failed" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(button("Compare baseline")).toBeFocused();
  expect(external).toEqual([]);
  expect(violations).toEqual([]);
});

for (const width of [1440, 390, 320]) {
  test("layout and accessibility at " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 950 });
    await page.goto("/");
    await expect(page.getByText("Sample run")).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    if (process.env.CAPTURE)
      await page.screenshot({
        path: "/tmp/bench-" + width + ".png",
        fullPage: true,
      });
    const fits = () =>
      page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      );
    expect(await fits()).toBe(true);
    const audit = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(
      audit.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
    ).toEqual([]);
    await page.getByRole("button", { name: "Compare baseline" }).click();
    expect(
      await page
        .getByRole("dialog")
        .evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBe(true);
    await page.keyboard.press("Escape");
    if (width < 740) {
      await page.getByRole("combobox").selectOption("healthy");
      await page.getByRole("button", { name: "Run scenario" }).click();
      await expect(
        page.getByRole("heading", { name: "Contact created" }),
      ).toBeVisible();
    }
  });
}

test("Request timeout stops at the deadline without a response", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Request timeout" }).click();
  await page.getByRole("button", { name: "Run scenario" }).click();
  await expect(
    page.getByRole("row", { name: /Failed Response time/ }),
  ).toContainText("No reply by 1000 ms");
  await expect(page.getByRole("region", { name: "Inspector" })).toContainText(
    "2400",
  );
  await page.getByRole("button", { name: "Compare baseline" }).click();
  await expect(
    page.getByRole("dialog").getByRole("row", { name: /Response time/ }),
  ).toContainText("126 ms");
});

test("Invalid schema is identified even on a successful HTTP status", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Invalid schema" }).click();
  await page.getByRole("button", { name: "Run scenario" }).click();
  await expect(
    page.getByRole("row", { name: /Passed HTTP status/ }),
  ).toContainText("201 Created");
  await expect(
    page.getByRole("row", { name: /Failed Response schema/ }),
  ).toContainText("$.id → number");
  await page.getByRole("button", { name: "Compare baseline" }).click();
  await expect(page.getByRole("dialog").locator("pre").last()).toContainText(
    '"id": 142',
  );
});

test("Expired auth shows a synthetic 401", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Expired auth" }).click();
  await page.getByRole("button", { name: "Run scenario" }).click();
  await expect(
    page.getByRole("row", { name: /Failed HTTP status/ }),
  ).toContainText("401 Unauthorized");
  await expect(page.getByRole("region", { name: "Inspector" })).toContainText(
    "session_expired",
  );
  await page.getByRole("button", { name: "Compare baseline" }).click();
  await expect(
    page.getByRole("dialog").getByRole("row", { name: /HTTP status/ }),
  ).toContainText("201 Created");
});

test("Duplicate delivery is acknowledged and applied once", async ({
  page,
}) => {
  await page.goto("/");
  const button = (name: string | RegExp) => page.getByRole("button", { name });
  await button("Duplicate delivery").click();
  await button("Run scenario").click();
  await expect(
    page.getByRole("row", { name: /Passed Contact writes/ }),
  ).toBeVisible();
  const trace = page.getByRole("region", { name: "Inspector" });
  await expect(page.getByText("Workflow passed")).toBeVisible();
  await expect(page.getByText("2 deliveries · 1 contact write")).toBeVisible();
  await expect(trace).toContainText("duplicate_ignored");
  await button(/Delivery 1/).click();
  await expect(trace).toContainText("applied");
  await button(/Event emitted/).click();
  await expect(trace).toContainText("evt_0081");
  await button("Compare baseline").click();
  const receipts = page.getByRole("dialog").locator("pre");
  await expect(receipts.first()).toContainText("applied");
  await expect(receipts.last()).toContainText("duplicate_ignored");
});

test("Delayed delivery misses the timing target but still writes once", async ({
  page,
}) => {
  await page.goto("/");
  const button = (name: string) => page.getByRole("button", { name });
  await button("Delayed delivery").click();
  await button("Run scenario").click();
  await expect(
    page.getByRole("row", { name: /Failed First delivery/ }),
  ).toContainText("1800 ms");
  await expect(
    page.getByRole("row", { name: /Passed Contact writes/ }),
  ).toBeVisible();
  await expect(page.getByText("1 delivery · 1 contact write")).toBeVisible();
  await expect(
    page.locator(".verdict").getByText(/1300 ms late/),
  ).toBeVisible();
  await button("Compare baseline").click();
  await expect(
    page.getByRole("dialog").getByRole("row", { name: /First delivery/ }),
  ).toContainText("42 ms");
});

for (const width of [1240, 320]) {
  test("Open and rerun a previous scenario at " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const button = (name: string | RegExp) =>
      page.getByRole("button", { name });
    await page.goto("/");
    const response = page.waitForResponse(
      (r) => r.url().endsWith("/api/runs") && r.request().method() === "POST",
    );
    await button("Run scenario").click();
    const first = await (await response).json();
    await expect(button("Rerun #" + first.id)).toBeVisible();
    await page.reload();
    await button("Run history").click();
    const item = button(new RegExp("#" + first.id + "\\b.*Rate limited"));
    await expect(item).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    await item.press("Enter");
    await expect(
      page.getByRole("heading", { name: "Rate limited" }),
    ).toBeFocused();
    const replay = page.waitForResponse((r) => r.url().endsWith("/rerun"));
    await button("Rerun #" + first.id).click();
    const second = await (await replay).json();
    expect(second.result).toEqual(first.result);
    expect(second.baseline).toEqual(first.baseline);
    expect(second.id).not.toEqual(first.id);
    await expect(
      page.getByText("Run #" + second.id + " · Rerun of #" + first.id),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    await button("Run history").click();
    await expect(button(/Rerun of/).first()).toBeVisible();
    await button("Sandbox").click();
    await expect(button("Rerun #" + second.id)).toBeVisible();
  });
}

test("The failed check fits a short laptop viewport", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/");
  await expect(
    page.getByRole("row", { name: /Failed HTTP status/ }),
  ).toBeInViewport({ ratio: 1 });
});
test("Recover from a local run error without losing keyboard focus", async ({
  page,
}) => {
  await page.goto("/");
  await page.route("**/api/runs", (route) => route.fulfill({ status: 503 }), {
    times: 1,
  });
  await page.getByRole("button", { name: "Healthy sync" }).click();
  const start = page.getByRole("button", { name: "Run scenario" });
  await start.press("Enter");
  await expect(page.getByRole("alert")).toContainText("try again");
  await expect(start).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("heading", { name: "Contact created" }),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Rerun #/ })).toBeFocused();
});
test("Guide, comparison and history work on a narrow keyboard viewport", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await page.goto("/");
  const button = (name: string) => page.getByRole("button", { name });
  for (const name of ["Demo guide", "Compare baseline", "Run history"]) {
    await button(name).press("Enter");
    if (name !== "Run history") {
      await expect(page.getByRole("dialog")).toBeVisible();
    } else {
      await expect(page.getByRole("heading", { name })).toBeVisible();
    }
    const audit = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(
      audit.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
    ).toEqual([]);
    await page.keyboard.press("Escape");
    await expect(button(name)).toBeFocused();
  }
});

for (const width of [1280, 320]) {
  test(
    "Download the original failure and baseline at " + width,
    async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await page.goto("/");
      const link = page.getByRole("link", { name: "Export run" });
      await expect(page.getByText("Sample run")).toBeVisible();
      await expect(link).toHaveCount(0);
      const verify = page.getByRole("heading", { name: "Verify offline" });
      await expect(verify).toHaveCount(0);
      const pending = page.waitForResponse(
        (r) => r.url().endsWith("/api/runs") && r.request().method() === "POST",
      );
      await page.getByRole("button", { name: "Run scenario" }).click();
      const run = await (await pending).json();
      await expect(link).toBeVisible();
      await page.reload();
      await page.getByRole("button", { name: "Run history" }).click();
      await page
        .getByRole("button", {
          name: new RegExp("^#" + run.id + "\\b.*Rate limited"),
        })
        .click();
      await expect(link).toBeVisible();
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      ).toBe(true);
      const downloading = page.waitForEvent("download");
      await link.press("Enter");
      const file = await downloading;
      expect(file.suggestedFilename()).toBe("bench-run-" + run.id + ".json");
      await expect(verify).toBeVisible();
      await expect(
        page.getByText("./bin/bench verify < " + file.suggestedFilename()),
      ).toBeVisible();
      await expect(
        page.getByText(/A match means the replay reproduced this failure/),
      ).toBeVisible();
      await expect(page.getByText("Workflow failed")).toBeVisible();
      const saved = JSON.parse(await readFile(await file.path(), "utf8"));
      expect(saved.report).toEqual(run);
      expect(saved.snapshot.scenario.id).toBe("rate-limit");
      expect(saved.report.result.checks).toContainEqual({
        name: "HTTP status",
        expected: "201 Created",
        actual: "429 Too Many Requests",
        passed: false,
      });
      expect(saved.report.baseline.passed).toBe(true);
      await expect(
        page.getByRole("heading", { name: "Rate limited" }),
      ).toBeVisible();
      await expect(link).toBeFocused();
    },
  );
}

test("Keyboard focus follows a saved run at 320, including a pending read", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 568 });
  const button = (name: string | RegExp) => page.getByRole("button", { name });
  const key = (name: string) => page.keyboard.press(name);
  const focused = async (target: Locator) => {
    await expect(target).toBeFocused();
    await expect(target).toBeInViewport({ ratio: 1 });
    await expect(target).toHaveCSS("outline-style", "solid");
    expect(
      await target.evaluate((el) => {
        const rect = el.getBoundingClientRect();
        const top = document.elementFromPoint(
          rect.left + rect.width / 2,
          rect.top + rect.height / 2,
        );
        return el.matches(":focus-visible") && el.contains(top);
      }),
    ).toBe(true);
  };

  await page.goto("/");
  await expect(button("Run scenario")).toBeVisible();
  await key("Tab");
  await focused(button("Sandbox"));
  await key("Tab");
  await focused(button("Run history"));
  await key("Tab");
  await focused(button("Demo guide"));
  await key("Enter");
  await focused(button("Close"));
  await key("Escape");
  await focused(button("Demo guide"));
  await key("Tab");
  await focused(button("Dark theme"));
  await key("Tab");
  await focused(page.getByRole("combobox"));
  await key("Tab");
  await focused(button("Run scenario"));
  await key("Enter");
  await focused(button(/^Rerun #/));

  // Put the original below the fold and reopen it using only the keyboard.
  const reruns = 9;
  for (let i = 0; i < reruns; i++) {
    const response = page.waitForResponse((r) => r.url().endsWith("/rerun"));
    await key("Enter");
    const run = await (await response).json();
    await expect(button("Rerun #" + run.id)).toBeFocused();
  }
  await key("Shift+Tab");
  await key("Shift+Tab");
  await key("Shift+Tab");
  await key("Shift+Tab");
  await focused(button("Run history"));
  await key("Enter");
  const entry = button(/^#\d+\b.*Rate limited/).nth(reruns);
  await expect(entry).toBeVisible();
  await expect(entry).not.toBeInViewport();
  await key("Tab"); // Demo guide
  await key("Tab"); // Theme switch
  await key("Tab");
  await focused(
    page.getByRole("checkbox", { name: "Unexpected failures only" }),
  );
  for (let i = 0; i <= reruns; i++) {
    await key("Tab");
    // Keep the whole outline (3px plus a 2px offset) inside the viewport.
    const space = await page.evaluate(() => {
      const r = document.activeElement!.getBoundingClientRect();
      return Math.min(r.top, window.innerHeight - r.bottom);
    });
    expect(space).toBeGreaterThanOrEqual(5);
  }
  await focused(entry);

  // Hold the real local response until the in-flight focus checks finish.
  let release!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  let reads = 0;
  await page.route(/\/api\/runs\/\d+$/, async (route) => {
    reads++;
    const response = await route.fetch();
    await pending;
    await route.fulfill({ response });
  });
  try {
    await key("Enter");
    await expect(page.getByText("Loading…")).toBeVisible();
    await focused(entry);
    await key("Enter");
    await focused(entry);
  } finally {
    release();
  }
  const heading = page.getByRole("heading", { name: "Rate limited" });
  await focused(heading);
  expect(reads).toBe(1);
  await key("Tab");
  await focused(button(/^Rerun #/));
  await key("Enter");
  await expect(page.getByText(/Rerun of #/)).toBeVisible();
  await focused(button(/^Rerun #/));
  await key("Tab");
  await focused(page.getByRole("link", { name: "Export run" }));
  await key("Tab");
  await focused(button("Compare baseline"));
  await key("Enter");
  await focused(button("Close"));
  await key("Enter");
  await focused(button("Compare baseline"));
});

for (const [width, height] of [
  [320, 568],
  [390, 844],
  [1440, 900],
]) {
  test(
    "Dark theme, reduced motion and keyboard controls at " + width,
    async ({ page }) => {
      await page.setViewportSize({ width, height });
      await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
      const button = (name: string | RegExp) =>
        page.getByRole("button", { name });
      await page.goto("/");
      await expect(button("Light theme")).toBeVisible();
      await button("Run scenario").press("Enter");
      await expect(button(/^Rerun #/)).toBeFocused();
      await page.evaluate(() => document.fonts.ready);
      await expect(page.locator(".verdict")).toBeInViewport({ ratio: 1 });
      await expect(
        page.getByRole("row", { name: /Failed HTTP status/ }),
      ).toBeInViewport({ ratio: 1 });

      const checkView = async () => {
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBe(true);
        expect(await page.evaluate(() => document.getAnimations().length)).toBe(
          0,
        );
        const audit = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
          .analyze();
        expect(
          audit.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
        ).toEqual([]);
      };
      await checkView();
      await button("Compare baseline").press("Enter");
      await expect(button("Close")).toBeFocused();
      await checkView();
      await page.keyboard.press("Escape");
      await expect(button("Compare baseline")).toBeFocused();
      await button("Light theme").press("Enter");
      await expect(button("Dark theme")).toBeFocused();
      await expect(page.locator("html")).toHaveCSS("color-scheme", "light");
      await page.reload();
      await expect(button("Dark theme")).toBeVisible();
      await expect(page.locator("html")).toHaveCSS("color-scheme", "light");
    },
  );
}

test("Long synthetic values wrap in workflow checks, JSON, headers and comparison", async ({
  page,
}) => {
  const value = "synthetic".repeat(32);
  await page.route("**/api/scenarios", async (route) => {
    const response = await route.fetch();
    const catalog = await response.json();
    const result = catalog.sample.result;
    result.steps[result.focus].body.message = value;
    result.steps[result.focus].headers["X-Example"] = value;
    result.checks[1].actual = value;
    await route.fulfill({ response, json: catalog });
  });
  await page.goto("/");
  await expect(page.locator(".trace pre")).toContainText(value);
  await page.evaluate(() => document.fonts.ready);
  for (const width of [320, 390, 741, 941, 1440]) {
    await page.setViewportSize({ width, height: 800 });
    const fits = () =>
      page
        .locator("html, dialog[open], .checks, td, pre, dl")
        .evaluateAll((nodes) =>
          nodes.every((el) => el.scrollWidth <= el.clientWidth + 1),
        );
    expect(await fits()).toBe(true);
    await page.getByRole("button", { name: "Compare baseline" }).click();
    await expect(page.getByRole("dialog").locator("pre").last()).toContainText(
      value,
    );
    expect(await fits()).toBe(true);
    await page.keyboard.press("Escape");
  }
});

test("History skips expected failures and focuses the first older run", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 568 });
  // Ensure at least two pages, even when this test runs on its own.
  let newest = 0;
  for (let i = 0; i < 13; i++) {
    const response = await page.request.post("/api/runs", {
      data: { scenario: "rate-limit" },
    });
    expect(response.status()).toBe(201);
    newest = (await response.json()).id;
  }
  await page.goto("/");
  await page.getByRole("button", { name: "Run history" }).click();
  const filter = page.getByRole("checkbox", {
    name: "Unexpected failures only",
  });
  const first = page.getByRole("button", {
    name: new RegExp("^#" + newest + "\\b.*Expected failure"),
  });
  await expect(first).toBeVisible();
  const filtered = page.waitForResponse((r) =>
    r.url().endsWith("/api/runs?unexpected_only=true"),
  );
  await filter.press("Space");
  await expect(filter).toBeChecked();
  await expect(filter).toBeFocused();
  // A persistent Compose volume can already contain older unexpected failures.
  const { items } = await (await filtered).json();
  if (items.length) {
    const target = page.getByRole("button", { name: /^#\d/ }).first();
    await expect(target).toHaveAccessibleName(
      new RegExp("^#" + items[0].id + "\\b.*Unexpected failure"),
    );
    await expect(target).toContainText(items[0].difference);
  } else {
    await expect(
      page.getByRole("heading", { name: "No unexpected failures" }),
    ).toBeVisible();
  }
  await expect(first).toHaveCount(0);

  await page.keyboard.press("Space");
  await expect(first).toBeVisible();
  await expect(filter).toBeFocused();
  for (let i = 0; i < 13; i++) await page.keyboard.press("Tab");
  const more = page.getByRole("button", { name: "Load older runs" });
  await expect(more).toBeFocused();
  await page.keyboard.press("Enter");
  const older = page.getByRole("button", {
    name: new RegExp("^#" + (newest - 12) + "\\b"),
  });
  await expect(older).toBeFocused();
  await expect(older).toBeInViewport({ ratio: 1 });
  await expect(older).toHaveCSS("outline-style", "solid");
});

for (const width of [1366, 320]) {
  test(
    "Retry a saved rerun after a lost response at " + width,
    async ({ page }) => {
      await page.setViewportSize({ width, height: width === 320 ? 568 : 768 });
      const button = (name: string | RegExp) =>
        page.getByRole("button", { name });
      await page.goto("/");
      const saving = page.waitForResponse(
        (r) => r.url().endsWith("/api/runs") && r.request().method() === "POST",
      );
      await button("Run scenario").click();
      const parent = await (await saving).json();
      const path = "/api/runs/" + parent.id;
      const original = await (
        await page.request.get(path + "/evidence")
      ).body();
      const reopen = async () => {
        await page.reload();
        await button("Run history").click();
        await button(new RegExp("^#" + parent.id + "\\b")).press("Enter");
        await expect(
          page.getByRole("heading", { name: "Rate limited" }),
        ).toBeFocused();
      };
      const children = async () => {
        const { items } = await (await page.request.get("/api/runs")).json();
        return items
          .filter((r: { parent: number }) => r.parent === parent.id)
          .map((r: { id: number }) => r.id);
      };
      await reopen();
      const again = button("Rerun #" + parent.id);
      const retry = button("Retry rerun #" + parent.id);
      const routePath = "**" + path + "/rerun";
      const keys: string[] = [];
      page.on("request", (r) => {
        if (r.url().endsWith(path + "/rerun"))
          keys.push(r.headers()["idempotency-key"]);
      });

      // Drop the request before FastAPI or return an explicit service error.
      await page.route(
        routePath,
        (r) => (width === 320 ? r.fulfill({ status: 503 }) : r.abort("failed")),
        { times: 1 },
      );
      await again.press("Enter");
      await expect(retry).toBeFocused();
      await expect(page.getByRole("alert")).toContainText("Retry");
      expect(await children()).toEqual([]);

      // Save the child first, then hide its response from the browser.
      let release!: () => void;
      const gate = new Promise<void>((resolve) => {
        release = resolve;
      });
      let saved!: number;
      await page.route(
        routePath,
        async (route) => {
          const response = await route.fetch();
          expect(response.status()).toBe(201);
          const child = await response.json();
          expect(child.parent).toBe(parent.id);
          saved = child.id;
          await gate;
          await route.abort("failed");
        },
        { times: 1 },
      );
      await page.keyboard.press("Enter");
      const busy = button("Rerunning #" + parent.id + "…");
      await expect(busy).toBeFocused();
      await expect(busy).toBeDisabled();
      await page.keyboard.press("Enter");
      await page.keyboard.press("Space");
      await expect.poll(children).toEqual([parent.id + 1]);
      expect(keys).toHaveLength(2);
      expect(keys[0]).toBeTruthy();
      expect(keys[1]).toBe(keys[0]);
      // Exercise the actual browser timeout on the narrow path.
      if (width !== 320) release();
      await expect(retry).toBeFocused({ timeout: 12000 });
      release();
      await expect(retry).toBeInViewport({ ratio: 1 });
      await expect(page.getByRole("alert")).toContainText(
        "without saving it twice",
      );
      if (width === 320) await reopen();
      await retry.press("Enter");
      await expect(button("Rerun #" + saved)).toBeFocused();
      await expect(
        page.getByText("Run #" + saved + " · Rerun of #" + parent.id),
      ).toBeVisible();
      await expect(page.getByRole("alert")).toHaveCount(0);
      expect(keys[2]).toBe(keys[0]);
      expect(await children()).toEqual([saved]);

      await reopen();
      await again.press("Enter");
      await expect(button("Rerun #" + (saved + 1))).toBeFocused();
      expect(keys[3]).toBeTruthy();
      expect(keys[3]).not.toBe(keys[0]);
      expect(await children()).toEqual([saved + 1, saved]);
      expect(await (await page.request.get(path + "/evidence")).body()).toEqual(
        original,
      );
      expect(await (await page.request.get(path)).json()).toEqual(parent);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth - innerWidth,
        ),
      ).toBe(0);
    },
  );
}

test("An unconfirmed first save can be recovered once after reload", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 568 });
  await page.goto("/");
  const button = (name: string | RegExp) => page.getByRole("button", { name });
  const keys: string[] = [];
  page.on("request", (req) => {
    if (req.url().endsWith("/api/runs") && req.method() === "POST")
      keys.push(req.headers()["idempotency-key"]);
  });
  let id!: number;
  await page.route(
    "**/api/runs",
    async (route) => {
      const result = await route.fetch();
      id = (await result.json()).id;
      await route.abort("failed");
    },
    { times: 1 },
  );
  await button("Run scenario").press("Enter");
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(button("Run scenario")).toBeFocused();
  const path = "/api/runs/" + id + "/evidence";
  const original = await (await page.request.get(path)).body();
  await page.reload();
  await button("Run scenario").press("Enter");
  await expect(button("Rerun #" + id)).toBeFocused();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.getByRole("combobox").selectOption("healthy");
  await page.getByRole("combobox").selectOption("rate-limit");
  await button("Run scenario").press("Enter");
  await expect(button("Rerun #" + (id + 1))).toBeFocused();
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
  expect(keys[2]).not.toBe(keys[0]);
  expect(await (await page.request.get(path)).body()).toEqual(original);
});

test("Reload resumes the selected fixture, saved run, step and history filter without a write", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 640 });
  let writes = 0;
  page.on("request", (request) => {
    if (request.method() === "POST") writes++;
  });
  await page.goto("/");
  const selector = page.getByRole("combobox");
  await selector.selectOption("duplicate");
  await expect(page.getByText("Ready to run")).toBeVisible();
  await page.reload();
  await expect(selector).toHaveValue("duplicate");
  await page.getByRole("button", { name: "Run scenario" }).press("Enter");
  const saved = page.getByRole("button", { name: /^Rerun #/ });
  const label = await saved.innerText();
  const step = page.locator(".timeline button").first();
  await step.press("Enter");
  await page.reload();
  await expect(saved).toHaveText(label);
  await expect(step).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Run history" }).click();
  const filter = page.getByRole("checkbox");
  await expect(page.locator(".entry").first()).toBeVisible();
  await filter.check();
  await expect(page.locator(".history .card")).toHaveAttribute(
    "aria-busy",
    "false",
  );
  await page.reload();
  await expect(filter).toBeChecked();
  await page.getByRole("button", { name: "Sandbox" }).click();
  await expect(saved).toHaveText(label);
  expect(writes).toBe(1);
});

test("Restore refuses a reused ID and lets the user retry a read", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Run scenario" }).click();
  const saved = page.getByRole("button", { name: /^Rerun #/ });
  const label = await saved.innerText();
  await page.route(
    "**/api/runs/*?with_context=true",
    async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      json.report.created = "2026-01-01T09:00:00+00:00";
      await route.fulfill({ response, json });
    },
    { times: 1 },
  );
  await page.reload();
  await expect(page.getByRole("alert")).toContainText("Couldn’t reopen");
  await expect(saved).toHaveCount(0);
  await page.reload();
  await expect(saved).toHaveText(label);
});

test("Retry opens the same run and keeps the cursor of a failed older page", async ({
  page,
}) => {
  let newest = 0;
  for (let i = 0; i < 13; i++)
    newest = (
      await (
        await page.request.post("/api/runs", { data: { scenario: "healthy" } })
      ).json()
    ).id;
  await page.goto("/");
  const button = (name: string | RegExp) => page.getByRole("button", { name });
  await button("Run history").press("Enter");
  await page.route(
    "**/api/runs?before=*",
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  await button("Load older runs").press("Enter");
  const retry = button("Try again");
  await expect(retry).toBeFocused();
  await retry.press("Enter");
  const id = newest - 12;
  const row = button(new RegExp("^#" + id + "\\b"));
  await expect(row).toBeFocused();
  await page.route(
    "**/api/runs/" + id,
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  await row.press("Enter");
  await expect(page.getByRole("alert")).toContainText("run #" + id);
  await expect(retry).toBeFocused();
  await retry.press("Enter");
  await expect(button("Rerun #" + id)).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Healthy sync" }),
  ).toBeFocused();
});

test("A local save limit offers a retry distinct from the simulated HTTP 429", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 568 });
  await page.goto("/");
  const run = page.getByRole("button", { name: "Run scenario" });
  await page.route(
    "**/api/runs",
    (r) => r.fulfill({ status: 429, headers: { "Retry-After": "1" } }),
    { times: 1 },
  );
  await run.press("Enter");
  await expect(page.getByRole("alert")).toContainText("Local save limit");
  await expect(page.getByRole("alert")).toContainText("1 second");
  await expect(run).toBeFocused();
  await run.press("Enter");
  await expect(page.getByRole("button", { name: /^Rerun #/ })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(
    page.getByRole("row", { name: /Failed HTTP status/ }),
  ).toContainText("429 Too Many Requests");
});

test("An incomplete save response retains its retry key and never clears the report", async ({
  page,
}) => {
  await page.goto("/");
  const keys: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith("/api/runs"))
      keys.push(request.headers()["idempotency-key"]);
  });
  let id = 0;
  await page.route(
    "**/api/runs",
    async (route) => {
      const response = await route.fetch();
      id = (await response.json()).id;
      await route.fulfill({ response, json: { id } });
    },
    { times: 1 },
  );
  const run = page.getByRole("button", { name: "Run scenario" });
  await run.press("Enter");
  await expect(page.getByRole("alert")).toContainText("confirm");
  await expect(page.getByText("Sample run")).toBeVisible();
  const evidence = "/api/runs/" + id + "/evidence";
  const before = await (await page.request.get(evidence)).body();
  const recent = async () => {
    const pageData = await (await page.request.get("/api/runs")).json();
    return pageData.items
      .map((row: { id: number }) => row.id)
      .filter((n: number) => n >= id);
  };
  expect(await recent()).toEqual([id]);
  await run.press("Enter");
  await expect(
    page.getByRole("button", { name: "Rerun #" + id }),
  ).toBeFocused();
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
  expect(await recent()).toEqual([id]);
  await page.getByRole("button", { name: "Healthy sync" }).click();
  await page.getByRole("button", { name: "Rate limited" }).click();
  await run.press("Enter");
  await expect(
    page.getByRole("button", { name: "Rerun #" + (id + 1) }),
  ).toBeVisible();
  expect(keys[2]).not.toBe(keys[0]);
  expect(await recent()).toEqual([id + 1, id]);
  expect(await (await page.request.get(evidence)).body()).toEqual(before);
});
