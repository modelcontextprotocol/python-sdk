// The buttons and shortcuts that open search. The rest of search is downloaded when it first opens.
import { $, $$ } from "../dom.js";
import { preferences } from "../storage.js";

const dialog = $("#search-dialog");

async function open() {
  // Open before the import, so that nothing the reader types is lost.
  if (!dialog.open) dialog.showModal();
  $("input", dialog).select();
  const { start } = await import("./dialog.js");
  start();
}

for (const button of $$("[data-search]")) button.addEventListener("click", open);
$(".search-close").addEventListener("click", () => dialog.close());
dialog.addEventListener("mousedown", (event) => {
  // The event's target is the dialog itself only when the reader clicks the backdrop.
  if (event.target !== dialog) return;
  event.preventDefault();
  dialog.close();
});

// WCAG 2.1.4 requires a way to turn off a single-key shortcut.
const slashOpens = $("#search-slash");
slashOpens.checked = preferences.get("slash-opens-search") !== "false";
slashOpens.addEventListener("change", () => preferences.set("slash-opens-search", slashOpens.checked));

document.addEventListener("keydown", (event) => {
  const modified = event.metaKey || event.ctrlKey;
  const isShortcut = modified ? event.key === "k" : event.key === "/" && slashOpens.checked && !dialog.open;
  if (!isShortcut) return;
  event.preventDefault();
  open();
});

if (/Mac|iPhone|iPad/.test(navigator.userAgent)) $(".search-button kbd").textContent = "⌘K";
