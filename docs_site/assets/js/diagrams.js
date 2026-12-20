// Mermaid is large, so only a page with a diagram loads it. Until then, the page shows the diagram's source.
import { $, element } from "./dom.js";

const MERMAID = {
  src: "https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.min.js",
  integrity: "sha384-EOXBFmc3gx5mb+vn0vPvvGqACToJD24hhacX5Yx+8NUUQrHIle/Qi5Bg9o3zKwW2",
  crossorigin: "anonymous",
};

// CSS variables make a diagram follow the theme without being drawn again.
const THEME = `
  .node :is(rect, path, polygon, circle), .cluster rect { fill: var(--surface); stroke: var(--line-strong); }
  .flowchart-link, .marker { stroke: var(--line-strong); }
  .marker { fill: var(--line-strong); }
  .nodeLabel, .cluster .nodeLabel, .edgeLabel { color: var(--ink); }
  .edgeLabel, .edgeLabel p, .labelBkg { background: var(--bg); }
`;

if ($(".mermaid")) {
  const script = element("script", MERMAID);
  script.addEventListener("load", () => {
    mermaid.initialize({ startOnLoad: false, theme: "neutral", themeCSS: THEME, fontFamily: "var(--sans)" });
    mermaid.run();
  });
  document.head.append(script);
}
