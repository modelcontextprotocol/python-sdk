// Build the site with every language, then run `npm ci && npx playwright test` in this directory.
import { existsSync } from "node:fs";
import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { test as base, expect } from "@playwright/test";

const SITE = process.env.DOCS_SITE_DIR ?? join(import.meta.dirname, "../../site");
const DESKTOP = { width: 1440, height: 900 };
const PHONE = { width: 320, height: 700 };
const MCPSERVER = "api/mcp/server/mcpserver/server/MCPServer/";

// The site is served under /v2/, as it is when deployed. A script error or a request for anything else fails the test.
const test = base.extend({
  page: async ({ page, baseURL }, use) => {
    const problems = [];
    page.on("pageerror", (error) => problems.push(error.message));
    await page.route("**", (route) => {
      const [url] = route.request().url().split("?");
      const path = join(SITE, url.slice(baseURL.length), url.endsWith("/") ? "index.html" : "");
      if (url.startsWith(baseURL) && existsSync(path)) return route.fulfill({ path });
      problems.push(`Not part of the site: ${url}`);
      return route.abort();
    });
    await use(page);
    expect(problems).toEqual([]);
  },
});

async function accessibilityViolations(page) {
  await page.evaluate(() => document.fonts.ready.then(() => new Promise(requestAnimationFrame)));
  const wcag = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
  const { violations } = await new AxeBuilder({ page }).withTags(wcag).analyze();
  return violations.flatMap(({ help, nodes }) => nodes.map(({ html }) => `${help}: ${html}`));
}

async function search(page, query) {
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox").fill(query);
  await expect(page.getByRole("dialog").getByRole("status")).toHaveText(/: \d+$/);
}

for (const [name, options] of Object.entries({
  "light theme": { colorScheme: "light", viewport: DESKTOP },
  "dark theme": { colorScheme: "dark", viewport: DESKTOP },
  phone: { colorScheme: "light", viewport: PHONE },
})) {
  test.describe(name, () => {
    test.use(options);

    for (const path of ["./", "servers/tools/", "troubleshooting/", "api/mcp/", MCPSERVER]) {
      test(`${path} passes axe's WCAG 2.2 AA rules and fits the window`, async ({ page }) => {
        await page.goto(path);
        expect(await accessibilityViolations(page)).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
      });
    }

    test("search results pass axe's WCAG 2.2 AA rules", async ({ page }) => {
      await page.goto("./");
      await search(page, "call_tool");
      expect(await accessibilityViolations(page)).toEqual([]);
    });
  });
}

test("the first tab stop skips to the content", async ({ page }) => {
  await page.goto("servers/tools/");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
});

test("the phone menu takes focus when it opens and returns it on Escape", async ({ page }) => {
  await page.setViewportSize(PHONE);
  await page.goto("servers/tools/");
  const button = page.getByRole("button", { name: "Menu" });
  const menu = page.getByRole("navigation", { name: "Pages" });

  await button.press("Enter");
  await expect(menu.getByRole("button", { name: "Close" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(button).toBeFocused();
});

test("a tab chosen with the arrow keys is also chosen on the next page", async ({ page }) => {
  await page.goto("./");
  await page.getByRole("tab", { name: "uv" }).first().press("ArrowRight");
  await page.goto("get-started/installation/");
  await expect(page.getByRole("tabpanel", { name: "pip" }).first()).toBeVisible();
});

test("the chosen theme is kept after a reload", async ({ page }) => {
  await page.goto("./");
  await page.getByRole("button", { name: "Theme" }).click();
  await page.getByRole("button", { name: "Dark" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveCSS("color-scheme", "dark");
});

test("changing language keeps the page and the anchor", async ({ page }) => {
  await page.goto("servers/tools/#recap");
  await page.getByRole("button", { name: "Language" }).click();
  await page.getByRole("link", { name: "Deutsch" }).click();
  await expect(page).toHaveURL("de/servers/tools/#recap");
});

test("hovering an SDK name in an example shows its signature until Escape is pressed", async ({ page }) => {
  await page.goto("servers/tools/");
  await page.locator('pre [data-symbol$="MCPServer.tool"]').first().hover();
  await expect(page.getByRole("tooltip")).toContainText("def tool(");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("tooltip")).toBeHidden();
});

test("the signature of a focused SDK name stays open when the pointer moves", async ({ page }) => {
  await page.clock.install();
  await page.goto("servers/tools/");
  await page.locator('pre [data-symbol$="MCPServer.tool"]').first().focus();
  await expect(page.getByRole("tooltip")).toBeVisible();
  await page.mouse.move(1, 1);
  await page.clock.runFor(1000);
  await expect(page.getByRole("tooltip")).toBeVisible();
});

for (const [name, expected] of [
  ["Copy code", /^from mcp.*\n/],
  ["Copy as Markdown", /^# Tools\n/],
]) {
  test(`"${name}" writes to the clipboard and announces it`, async ({ page }) => {
    // The announcement is cleared by a timer.
    await page.clock.install({ time: 0 });
    await page.clock.pauseAt(60_000);
    await page.goto("servers/tools/");
    await page.getByRole("button", { name }).first().click();
    await expect(page.getByRole("status")).toHaveText("Copied");
    expect(await page.evaluate(() => navigator.clipboard.readText())).toMatch(expected);
  });
}

test("a link to a method on its module's page goes to the class's page", async ({ page }) => {
  const anchor = "#mcp.server.mcpserver.server.MCPServer.tool";
  await page.goto(`api/mcp/server/mcpserver/server/${anchor}`, { waitUntil: "commit" });
  await expect(page).toHaveURL(MCPSERVER + anchor);
  await expect(page.locator(":target")).toBeInViewport();
});

test("the / key opens search until the reader turns that off", async ({ page }) => {
  await page.goto("./");
  await page.keyboard.press("/");
  await page.getByRole("checkbox", { name: "Open search with the / key" }).uncheck();
  await page.reload();
  await page.keyboard.press("/");
  await expect(page.getByRole("dialog")).toBeHidden();
});

test("the arrow keys choose a search result and Enter opens it", async ({ page }) => {
  await page.goto("./");
  await search(page, "lifespan");
  const second = await page
    .getByRole("option")
    .nth(1)
    .evaluate((link) => link.href);
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(second);
});

// The first three results are checked, so that an ordinary edit to a page doesn't fail these.
for (const [kind, home, query, expected] of [
  ["a question", "./", "how do I test my server", "get-started/testing/"],
  ["a misspelled word", "./", "elicitaton", "handlers/elicitation/"],
  ["a synonym", "./", "autocomplete", "servers/completions/"],
  ["an error message", "./", "RuntimeError: Task group is not initialized", "troubleshooting/"],
  ["code", "./", "@mcp.tool()", MCPSERVER],
  ["Japanese", "ja/", "ツール", "ja/servers/tools/"],
]) {
  test(`a search for ${kind} finds its page`, async ({ page, baseURL }) => {
    await page.goto(home);
    await search(page, query);
    const pages = await page.getByRole("option").evaluateAll((links) => links.map(({ href }) => href.split("#")[0]));
    expect(pages.slice(0, 3)).toContain(baseURL + expected);
  });
}

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false, viewport: PHONE });

  test("the menu opens a page, which shows the content of every tab", async ({ page }) => {
    await page.goto("./");
    await page.getByRole("button", { name: "Menu" }).click();
    await page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name: "Installation" }).click();
    await expect(page).toHaveURL("get-started/installation/");
    await expect(page.locator('[role=tabpanel][data-label="pip"]').first()).toBeVisible();
  });
});
