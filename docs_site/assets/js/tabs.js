import { $$ } from "./dom.js";
import { preferences } from "./storage.js";

function show(tab) {
  for (const other of tab.parentElement.children) {
    other.setAttribute("aria-selected", other === tab);
    other.tabIndex = other === tab ? 0 : -1;
    document.getElementById(other.getAttribute("aria-controls")).hidden = other !== tab;
  }
  // Each tab on the home page highlights the lines of the server that handle its request.
  const lines = tab.dataset.lines?.split(" ").map(Number);
  if (lines) $$(".demo > .code .l").forEach((line, i) => line.classList.toggle("hl", lines.includes(i + 1)));
}

// Choosing "pip" in one group of tabs chooses it in every group, on every page.
const syncedTabs = $$("[data-sync] [role=tab]");
let chosenLabels = JSON.parse(preferences.get("tabs") ?? "[]");

function showChosen() {
  for (const label of chosenLabels) syncedTabs.filter((tab) => tab.textContent === label).forEach(show);
}

function choose(tab) {
  show(tab);
  if (!syncedTabs.includes(tab)) return;
  chosenLabels = [...chosenLabels.filter((label) => label !== tab.textContent), tab.textContent];
  preferences.set("tabs", JSON.stringify(chosenLabels));
  showChosen();
}

for (const list of $$("[role=tablist]")) {
  const tabs = [...list.children];
  tabs.forEach((tab, i) => {
    tab.addEventListener("click", () => choose(tab));
    tab.addEventListener("keydown", (event) => {
      const next = { ArrowRight: (i + 1) % tabs.length, ArrowLeft: i - 1, Home: 0, End: -1 }[event.key];
      if (next === undefined || event.altKey || event.metaKey) return;
      event.preventDefault();
      choose(tabs.at(next));
      tabs.at(next).focus();
    });
  });
}
showChosen();
