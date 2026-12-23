// The search dialog in templates/partials/search.html.
import { $, $$, element } from "../dom.js";
import { downloadJson, once, urlOf } from "../urls.js";
import { excerpt, findMatches } from "./excerpts.js";
import { buildIndex } from "./index.js";
import { search, suggestions } from "./rank.js";

const dialog = $("#search-dialog");
const input = $("#search-input");
const list = $("#search-results");
const status = $(".search-status");
const filters = $$(".search-filters button");

const loadIndex = once(async () => {
  const language = dialog.dataset.language;
  const [guides, api] = await Promise.all([language, "api"].map((name) => downloadJson(`/assets/search-${name}.json`)));
  return buildIndex(guides, api, language);
});

let scope = "all";
let selected = 0;
let rendered;
// An id is never reused, because screen readers announce the selected option only when its id changes.
let nextId = 0;

function select(position) {
  selected = position;
  [...list.children].forEach((option, i) => option.setAttribute("aria-selected", i === position));
  if (list.children[position]) input.setAttribute("aria-activedescendant", list.children[position].id);
  else input.removeAttribute("aria-activedescendant");
}

function highlighted(className, text, terms) {
  const span = element("span", { class: className });
  let position = 0;
  for (const { start, end } of findMatches(text, terms)) {
    span.append(text.slice(position, start), element("mark", {}, text.slice(Math.max(start, position), end)));
    position = end;
  }
  span.append(text.slice(position));
  return span;
}

function createOption(result, position, terms) {
  const { url, title, path, text, kind } = result;
  const option = element(
    "a",
    { id: `search-result-${nextId++}`, role: "option", tabindex: -1, href: urlOf(url) },
    highlighted(kind ? "result-title result-symbol" : "result-title", title, terms),
    kind && element("span", { class: "result-kind" }, kind),
    path !== title && element("span", { class: "result-path" }, path),
    text && highlighted("result-text", excerpt(result, terms), terms),
  );
  if (kind) option.lang = "en";
  option.addEventListener("pointermove", () => select(position));
  option.addEventListener("click", (event) => {
    const opensElsewhere = event.metaKey || event.ctrlKey || event.shiftKey;
    if (!opensElsewhere) dialog.close();
  });
  return option;
}

async function render() {
  const messages = status.dataset;
  const index = await loadIndex().catch(console.error);
  if (!index) {
    status.textContent = messages.failed;
    return;
  }

  const query = input.value.trim();
  const { results, terms } = query ? search(index, query, scope) : suggestions(index, scope);
  list.replaceChildren(...results.map((result, position) => createOption(result, position, terms)));
  list.hidden = !results.length;
  list.scrollTop = 0;
  input.setAttribute("aria-expanded", !list.hidden);
  select(0);

  $(".search-empty").hidden = !list.hidden;
  $(".search-empty a").search = new URLSearchParams({ q: query });
  if (!query) status.textContent = messages.suggested;
  else status.textContent = results.length ? `${messages.results}: ${results.length}` : messages.none;
}

function setScope(value) {
  scope = value;
  for (const filter of filters) filter.setAttribute("aria-pressed", filter.value === scope);
  input.focus();
  rendered = render();
}

for (const filter of filters) filter.addEventListener("click", () => setScope(filter.value));
input.addEventListener("input", () => {
  rendered = render();
});
input.addEventListener("keydown", async (event) => {
  // An input method editor uses these keys too. Safari reports its last key press only as key code 229.
  if (event.isComposing || event.keyCode === 229) return;
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  const count = list.children.length;
  if (step && count) {
    event.preventDefault();
    select((selected + step + count) % count);
    list.children[selected].scrollIntoView({ block: "nearest" });
  } else if (event.key === "Enter") {
    event.preventDefault();
    await rendered;
    if (dialog.open) list.children[selected]?.click();
  }
});

/** Called each time the dialog opens. */
export function start() {
  setScope("all");
}
