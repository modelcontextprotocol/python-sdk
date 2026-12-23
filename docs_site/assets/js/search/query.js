// Turn a query into clauses. A clause is one word: the terms that match it, and its share of the query's weight.
import { IS_CJK, STOP, editDistance, parts, stem, sum, termsOf, words } from "./words.js";

// Words that are common in queries but don't identify a topic.
const GENERIC = new Set(
  "add build change configure create enable example get make mcp need python sdk set up work write".split(" "),
);

// What readers type, and the words the docs use for it.
const SYNONYMS = {
  auth: "authorization oauth",
  authentication: "authorization oauth",
  authenticate: "authorization oauth",
  login: "oauth authorization",
  jwt: "bearer token",
  protect: "authorization",
  secure: "authorization",
  quickstart: "first started",
  tutorial: "first started",
  setup: "installation",
  upgrade: "migration",
  changelog: "new",
  production: "deploy",
  docker: "deploy",
  kubernetes: "deploy",
  otel: "opentelemetry",
  tracing: "opentelemetry",
  telemetry: "opentelemetry",
  observability: "opentelemetry",
  exception: "error",
  startup: "lifespan",
  shutdown: "lifespan",
  db: "database",
  env: "environment",
  param: "parameter argument",
  parameter: "argument",
  args: "argument",
  autocomplete: "completions",
  picture: "image",
  abort: "cancellation",
  ctx: "context",
  ask: "elicitation",
  confirm: "elicitation",
  pytest: "testing",
  plugin: "extension",
  ui: "apps",
  subscribe: "subscriptions",
  notify: "notification",
  old: "legacy",
  older: "legacy",
  vscode: "vs",
};

const synonyms = new Map(Object.entries(SYNONYMS).map(([word, others]) => [stem(word), others.split(" ").map(stem)]));

const frequency = (index, term) => index.frequency.get(term) ?? 0;

function completions(index, prefix) {
  const terms = new Set();
  for (const [spelling, term] of index.spellings) if (spelling.startsWith(prefix)) terms.add(term);
  return [...terms].sort((a, b) => frequency(index, b) - frequency(index, a)).slice(0, 12);
}

function corrections(index, word) {
  if (word.length <= 3 || /\d/.test(word)) return [];
  let limit = word.length > 7 ? 2 : 1;
  let closest = [];
  for (const [spelling, term] of index.spellings) {
    const startsAlike = spelling[0] === word[0] || spelling[1] === word[1];
    if (!startsAlike || Math.abs(spelling.length - word.length) > limit) continue;
    const distance = editDistance(word, spelling);
    if (distance < limit) [limit, closest] = [distance, []];
    if (distance === limit) closest.push(term);
  }
  return closest;
}

/** The terms that a word may mean, each with a confidence from 0 to 1. */
function meanings(index, word, mayBeUnfinished) {
  const exact = stem(word);
  const known = index.vocabulary.has(exact);
  const terms = new Map(known ? [[exact, 1]] : []);
  const add = (term, confidence) => terms.set(term, Math.max(confidence, terms.get(term) ?? 0));

  synonyms.get(exact)?.forEach((term, i) => add(term, (known ? 0.8 : 0.9) - 0.2 * i));
  if (mayBeUnfinished || (!known && word.length > 3)) {
    for (const term of completions(index, word)) add(term, frequency(index, exact) > 3 ? 0.35 : 0.9);
  }
  if (!terms.size) for (const term of corrections(index, word)) add(term, 0.9);
  return terms;
}

function clausesFor(index, word, isLast = false) {
  if (IS_CJK.test(word) && word.length > 2) return termsOf(word).flatMap((pair) => clausesFor(index, pair));
  const terms = meanings(index, word.toLowerCase(), isLast);
  if (!terms.size && parts(word).length > 1) return parts(word).flatMap((part) => clausesFor(index, part));

  // A word that appears in fewer sections has more weight.
  const sections = Math.max(3, ...[...terms].map(([term, confidence]) => frequency(index, term) * confidence ** 3));
  const rarity = terms.size ? Math.log(1 + index.sections.length / sections) : 1.5;
  return [{ terms, weight: GENERIC.has(word.toLowerCase()) ? rarity / 3 : rarity }];
}

export function parseQuery(index, query) {
  const all = words(query).slice(-40);
  const kept = all.filter((word) => !STOP.has(word.toLowerCase()));
  const clauses = (kept.length ? kept : all).flatMap((word) => clausesFor(index, word, word === all.at(-1)));
  const total = sum(clauses, (clause) => clause.weight);
  return clauses.map(({ terms, weight }) => ({ terms, weight: weight / total }));
}

/** BM25, scaled from 0 to 1. */
export function relevance(clauses, counts, saturation = 1.2) {
  return sum(clauses, ({ terms, weight }) => {
    let best = 0;
    for (const [term, confidence] of terms) {
      const count = counts.get(term);
      if (count) best = Math.max(best, (confidence * count) / (count + saturation));
    }
    return best * weight;
  });
}

/** The share of the query that appears at least once. */
export const coverage = (clauses, counts) => relevance(clauses, counts, 0);
