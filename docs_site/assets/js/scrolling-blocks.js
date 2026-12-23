// A code block or table needs a tab stop only while it scrolls sideways.
import { $$ } from "./dom.js";

const BLOCKS = "pre:not(.mermaid), .table, .diagram";

const observer = new ResizeObserver((entries) => {
  const blocks = entries.map(({ target }) => target.closest(BLOCKS));
  const scrolling = new Set(blocks.filter((block) => block.scrollWidth > block.clientWidth));
  for (const block of blocks) {
    if (scrolling.has(block)) block.tabIndex = 0;
    else block.removeAttribute("tabindex");
  }
});

for (const block of $$(BLOCKS)) {
  for (const target of [block, ...block.children]) observer.observe(target);
}
