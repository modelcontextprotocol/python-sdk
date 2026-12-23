// The browser opens and closes the header's popovers. This positions them, and closes them when focus leaves.
import { $, $$ } from "./dom.js";

for (const menu of $$(".menu")) {
  const button = $(`[popovertarget="${menu.id}"]`);

  menu.addEventListener("beforetoggle", () => {
    const rightmost = document.documentElement.clientWidth - parseFloat(getComputedStyle(menu).width) - 8;
    menu.style.left = `${Math.min(button.getBoundingClientRect().left, rightmost)}px`;
  });
  document.addEventListener("focusin", ({ target }) => {
    if (target !== button && !menu.contains(target)) menu.togglePopover(false);
  });
}

// Translations have the same heading anchors as the English page.
$("#languages").addEventListener("beforetoggle", () => {
  for (const link of $$("#languages a")) link.hash = location.hash;
});

// For browsers without popovers. See 90-older-browsers.css.
if (!("popover" in document.body)) {
  for (const popover of $$("[popover]")) {
    popover.togglePopover = (open = !popover.classList.contains("open")) => {
      if (open) popover.dispatchEvent(new Event("beforetoggle"));
      popover.classList.toggle("open", open);
    };
  }
  document.addEventListener("click", ({ target }) => {
    const id = target.closest("[popovertarget]")?.getAttribute("popovertarget");
    for (const popover of $$("[popover]")) {
      if (popover.id === id) popover.togglePopover();
      else if (!popover.contains(target)) popover.togglePopover(false);
    }
  });
}
