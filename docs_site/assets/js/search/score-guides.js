import { coverage, relevance } from "./query.js";
import { STOP, phrase, sum } from "./words.js";

const ABOUT_V1 =
  /\bv[12]\b|migra|upgrad|renamed|removed|breaking|\bnew\b|cannot import|no module|no attribute|unexpected keyword/i;
const ERROR_MESSAGE =
  /\w(Error|Exception|Warning|Group)\b|\b[45]\d\d\b|-32\d{3}|\b(not|invalid|failed|unknown|cannot|trouble\w*)\b|n't/;
const SUMMARY_ANCHOR = /^(recap|where-to-go-next)/;

/** Weights by slug. These pages mention topics that another guide explains, so they rank lower for most queries. */
function pageWeights(query, language) {
  return new Map([
    ["", 0.6], // The English home page.
    [language, 0.6], // A translated home page.
    ["fastmcp", /fastmcp/i.test(query) ? 1 : 0.7],
    ["migration", ABOUT_V1.test(query) ? 1.1 : 0.62],
    ["whats-new", ABOUT_V1.test(query) ? 1 : 0.7],
    ["troubleshooting", ERROR_MESSAGE.test(query) ? 1.25 : 0.88],
    ["oauth-migration", 0.88],
    ["oauth-clients", 0.92],
  ]);
}

/** From 0 to 1, where 1 means that the query and the title have the same words. */
function titleMatch(clauses, title) {
  if (!title.length) return 0;
  const shareOfQuery = sum(
    clauses,
    ({ terms, weight }) => weight * Math.max(...title.map((term) => terms.get(term) ?? 0)),
  );
  const shareOfTitle = title.filter((term) => clauses.some(({ terms }) => terms.has(term))).length / title.length;
  return shareOfQuery * (0.35 + 0.65 * shareOfTitle);
}

/** A bonus for having the query's words in the same order, which is what finds a pasted error message. */
function orderBonus(queryPhrase, { headingPhrase, headingTerms, textPhrase }) {
  const words = queryPhrase.trim().split(" ");
  const pairs = words
    .slice(1)
    .map((word, i) => [words[i], word])
    .filter((pair) => !pair.every((word) => STOP.has(word)))
    .map((pair) => " " + pair.join(" "));
  const found = sum(pairs, (pair) => (headingPhrase.includes(pair) ? 1 : textPhrase.includes(pair) ? 0.6 : 0));
  const bonus = pairs.length ? (0.4 * found) / pairs.length : 0;

  if (words.length > 2 && headingPhrase.includes(queryPhrase)) return bonus + 0.6;
  if (headingTerms.length > 2 && queryPhrase.includes(headingPhrase)) return bonus + 0.9;
  if (words.length > 3 && textPhrase.includes(queryPhrase)) return bonus + 0.4;
  return bonus;
}

function wordScore(clauses, { page, anchor, counts, headingTerms }) {
  const title = Math.max(
    titleMatch(clauses, page.titleTerms),
    titleMatch(clauses, page.labelTerms),
    0.85 * titleMatch(clauses, page.slugTerms),
  );
  const heading = anchor ? 0.5 * titleMatch(clauses, headingTerms) : 0.85 * title;
  const sectionText = relevance(clauses, counts) + 0.3 * coverage(clauses, counts) ** 2;
  const pageText = 0.8 * relevance(clauses, page.counts, 5);
  return 0.3 * title + heading + sectionText + pageText;
}

/** The sections that match, as one list for each page. */
export function scoreGuides(index, query, clauses) {
  const weights = pageWeights(query, index.language);
  const queryPhrase = phrase(query);
  const byPage = new Map(index.pages.map((page) => [page, []]));
  for (const section of index.sections) {
    const { page, anchor, heading, text, counts } = section;
    if (coverage(clauses, counts) < 0.34) continue;
    const weight = (weights.get(page.slug) ?? 1) * (SUMMARY_ANCHOR.test(anchor) ? 0.7 : 1);
    byPage.get(page).push({
      score: weight * (wordScore(clauses, section) + orderBonus(queryPhrase, section)),
      url: anchor ? page.url + "#" + anchor : page.url,
      title: heading || page.title,
      path: anchor && page.title !== page.group ? page.group + " › " + page.title : page.group,
      text,
    });
  }
  return [...byPage.values()];
}
