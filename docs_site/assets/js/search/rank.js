// Merge guide and API results. The scores were tuned by hand, and browser_tests/ has queries that must keep working.
import { parseQuery } from "./query.js";
import { scoreApi } from "./score-api.js";
import { scoreGuides } from "./score-guides.js";

const MAX_RESULTS = 25;
const MAX_RESULTS_PER_PAGE = 4;
const SUGGESTED_PAGES = [
  "/get-started/first-steps/",
  "/servers/tools/",
  "/client/",
  "/run/deploy/",
  "/troubleshooting/",
  "/migration/",
];

const byScore = (a, b) => b.score - a.score;

/** Lower the score of each result after the best, so that one page or one method name can't fill the list. */
const diversify = (results, decay) =>
  results.sort(byScore).map((result, i) => ({ ...result, score: result.score * decay ** i }));

/** The results in order, and the terms to highlight in them. The scope is "all", "guides" or "api". */
export function search(index, text, scope) {
  // In a pasted traceback, the error message is at the end.
  const query = text.slice(-400);
  const clauses = parseQuery(index, query);
  if (!clauses.length) return { results: [], terms: new Set() };

  const pages = scope === "api" ? [] : scoreGuides(index, query, clauses);
  const guides = pages.flatMap((sections) => diversify(sections, 0.8).slice(0, MAX_RESULTS_PER_PAGE)).sort(byScore);
  const api = scope === "guides" ? [] : diversify(scoreApi(index, query, clauses), 0.85);
  // The best guide is never lower than third.
  if (guides.length && api.length > 2) guides[0].score = Math.max(guides[0].score, api[2].score);

  const likelyTerms = clauses.flatMap(({ terms }) => [...terms.keys()].filter((term) => terms.get(term) > 0.5));
  return { results: [...guides, ...api].sort(byScore).slice(0, MAX_RESULTS), terms: new Set(likelyTerms) };
}

/** What to show before the reader has typed anything. */
export function suggestions(index, scope) {
  const classes = index.symbols.filter(({ kind }) => kind === "class").sort((a, b) => b.uses - a.uses);
  const pages = SUGGESTED_PAGES.flatMap((path) => index.pages.find(({ url }) => url.endsWith(path)) ?? []);
  const results =
    scope === "api"
      ? classes.slice(0, 6).map(({ url, name, module, kind }) => ({ url, title: name, path: module, kind }))
      : pages.map(({ url, title, group }) => ({ url, title, path: group }));
  return { results, terms: new Set() };
}
