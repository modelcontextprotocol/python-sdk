import { defineConfig } from "@playwright/test";

const executablePath = process.env.CHROME_PATH;

export default defineConfig({
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  reporter: "list",
  use: {
    // Nothing listens here. site.spec.js answers every request from the built site.
    baseURL: "https://docs.test/v2/",
    channel: executablePath ? undefined : "chrome",
    launchOptions: { executablePath },
    permissions: ["clipboard-read", "clipboard-write"],
    viewport: { width: 1440, height: 900 },
  },
});
