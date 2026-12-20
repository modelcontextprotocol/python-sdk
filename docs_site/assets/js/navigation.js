import { $, $$ } from "./dom.js";
import { session } from "./storage.js";

/** Scroll a list until an item is visible. Unlike scrollIntoView(), this never scrolls the page. */
function reveal(list, item) {
  if (!item) return;
  const top = item.offsetTop - list.scrollTop;
  if (top < 0 || top + item.offsetHeight > list.clientHeight) list.scrollTop = item.offsetTop - list.clientHeight / 2;
}

function setUpSidebar(sidebar, sectionName) {
  const currentPage = $("[aria-current=page]", sidebar);
  const key = `sidebar ${sectionName}`;
  sidebar.scrollTop = Number(session.get(key));
  sidebar.addEventListener("scroll", () => session.set(key, sidebar.scrollTop));
  reveal(sidebar, currentPage);

  // In a narrow window the sidebar is a popover that covers the page.
  const close = () => sidebar.togglePopover?.(false);
  sidebar.addEventListener("toggle", () => reveal(sidebar, currentPage));
  document.addEventListener("focusin", ({ target }) => {
    if (!sidebar.contains(target)) close();
  });
  matchMedia("(max-width: 60rem)").addEventListener("change", () => {
    close();
    $(".here", sidebar)?.setAttribute("open", "");
  });
}

/** Mark the entry in "On this page" for the heading that the reader has scrolled to. */
function setUpContents(contents) {
  const root = document.documentElement;
  const links = $$("a", contents);
  const headingOf = (link) => document.getElementById(link.getAttribute("href").slice(1));
  let current;

  function update() {
    const atEnd = scrollY > 0 && scrollY + innerHeight >= root.scrollHeight - 2;
    const limit = atEnd ? innerHeight : parseFloat(getComputedStyle(root).scrollPaddingTop) + 50;
    const link = links.findLast((link) => headingOf(link).getBoundingClientRect().top < limit) ?? links[0];
    if (link === current) return;
    current?.removeAttribute("aria-current");
    current = link;
    current.setAttribute("aria-current", "location");
    reveal(contents, current);
  }

  update();
  addEventListener("scroll", update, { passive: true });
}

/** In a narrow window, "On this page" is a dropdown. */
function setUpContentsDropdown(dropdown) {
  const summary = $("summary", dropdown);
  document.addEventListener("click", ({ target }) => {
    if (!summary.contains(target)) dropdown.open = false;
  });
  document.addEventListener("focusin", ({ target }) => {
    // Safari doesn't focus a clicked link. It focuses <main>, before the click is dispatched.
    if (!dropdown.contains(target) && !target.contains(dropdown)) dropdown.open = false;
  });
  dropdown.addEventListener("keydown", ({ key }) => {
    if (key !== "Escape") return;
    dropdown.open = false;
    summary.focus();
  });
}

const section = $(".sections [aria-current]");
if (section) section.parentElement.scrollLeft = section.offsetLeft - innerWidth / 2;
setUpSidebar($(".sidebar"), section?.textContent);
$$(".toc").forEach(setUpContents);
$$(".toc-inline").forEach(setUpContentsDropdown);
