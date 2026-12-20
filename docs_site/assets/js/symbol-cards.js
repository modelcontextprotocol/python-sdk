// Show an SDK name's summary and signature when it is hovered or focused.
import { $, element } from "./dom.js";
import { downloadJson, once, urlOf } from "./urls.js";

const HOVER_DELAY = 220;
const GAP = 7;

const loadSymbols = once(() => downloadJson("/assets/symbols.json"));
const card = element("div", { class: "symbol-card", id: "symbol-card", role: "tooltip", lang: "en" });
let currentLink;
let timer;

function hide() {
  clearTimeout(timer);
  card.remove();
  currentLink?.removeAttribute("aria-describedby");
  currentLink = undefined;
}

function position() {
  const link = currentLink.getBoundingClientRect();
  const roomBelow = innerHeight - link.bottom;
  const below = roomBelow > Math.min(card.scrollHeight + 2 * GAP, link.top);
  const rightmost = document.documentElement.clientWidth - card.offsetWidth - GAP;
  card.style.maxHeight = `${(below ? roomBelow : link.top) - 2 * GAP}px`;
  card.style.top = `${below ? link.bottom + GAP : link.top - card.offsetHeight - GAP}px`;
  card.style.left = `${Math.max(GAP, Math.min(link.left - 2 * GAP, rightmost))}px`;
}

async function show(link) {
  hide();
  currentLink = link;
  const symbol = (await loadSymbols())[link.dataset.symbol];
  if (!symbol || currentLink !== link) return;

  const name = element("a", { href: urlOf(symbol.url), tabindex: -1 }, symbol.name);
  card.replaceChildren(element("p", {}, name, element("small", {}, symbol.kind)));
  if (symbol.summary) card.append(element("p", { id: "symbol-summary" }, symbol.summary));
  if (symbol.html) card.appendChild(element("pre", {})).innerHTML = symbol.html;
  $("main").append(card);
  if (symbol.summary) link.setAttribute("aria-describedby", "symbol-summary");
  position();
}

document.addEventListener("pointerover", ({ target, pointerType }) => {
  if (pointerType === "touch") return;
  clearTimeout(timer);
  const link = target.closest("[data-symbol]");
  if (card.contains(target) || link === currentLink) return;
  if (!link && currentLink?.matches(":focus-visible")) return;
  timer = setTimeout(() => (link ? show(link) : hide()), HOVER_DELAY);
});
document.addEventListener("focusin", ({ target }) => {
  if (target.matches("[data-symbol]:focus-visible")) show(target);
  else if (!card.contains(target) && !target.contains(card)) hide();
});
document.addEventListener("keydown", ({ key }) => {
  if (key === "Escape") hide();
});
addEventListener("scroll", () => {
  if (currentLink === document.activeElement) position();
  else if (currentLink) hide();
});
