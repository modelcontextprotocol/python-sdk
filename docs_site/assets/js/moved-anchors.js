// Each class has its own page. A link to a class's anchor on its module's page is forwarded there.
import { $ } from "./dom.js";
import { urlOf } from "./urls.js";

const moved = new Map(Object.entries(JSON.parse($("#moved-anchors")?.textContent ?? "{}")));

function forward() {
  const path = moved.get(location.hash.slice(1));
  if (path) location.replace(urlOf(path));
}

forward();
addEventListener("hashchange", forward);
