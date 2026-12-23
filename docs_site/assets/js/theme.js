// base.html applies the saved theme, so that it is in place before the first paint.
import { $, $$ } from "./dom.js";
import { preferences } from "./storage.js";

const root = document.documentElement;
const buttons = $$("#themes button");

function markCurrent() {
  for (const button of buttons) button.setAttribute("aria-pressed", button.value === (root.dataset.theme ?? ""));
}

for (const button of buttons) {
  button.addEventListener("click", () => {
    root.dataset.theme = button.value;
    preferences.set("theme", button.value);
    markCurrent();
    $("#themes").togglePopover(false);
  });
}
markCurrent();
