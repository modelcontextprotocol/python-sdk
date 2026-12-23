// Count the terms in the rows that search.py writes.
import { IS_CJK, keyTerms, phrase, sum, termsOf, words } from "./words.js";

const TYPICAL_PAGE_LENGTH = 7000;
const TYPICAL_SECTION_LENGTH = 700;

const increase = (counts, term, amount) => counts.set(term, (counts.get(term) ?? 0) + amount);

function count(index, counts, text, weight) {
  for (const word of words(text)) {
    const isCjk = IS_CJK.test(word);
    termsOf(word).forEach((term, i) => {
      const isPartOfIdentifier = i > 0 && !isCjk;
      increase(counts, term, isPartOfIdentifier ? weight / 2 : weight);
      if (!isPartOfIdentifier) index.spellings.set(isCjk ? term : word.toLowerCase(), term);
    });
  }
}

function addGuide(index, [url, title, group, sections, label]) {
  const slug = url.split("/").at(-2);
  const page = {
    url,
    title,
    group,
    slug,
    titleTerms: keyTerms(title),
    labelTerms: keyTerms(label),
    slugTerms: keyTerms(slug),
    counts: new Map(),
  };
  index.pages.push(page);
  count(index, page.counts, [...new Set([title, label]), slug].join(" "), 6);

  // A word counts for less in a long page or section.
  const pageWeight = 1 / (0.4 + (0.6 * sum(sections, ([, , text]) => text.length)) / TYPICAL_PAGE_LENGTH);
  for (const [anchor, heading, text, code] of sections) {
    const weight = 1 / (0.5 + (0.5 * text.length) / TYPICAL_SECTION_LENGTH);
    const counts = new Map();
    count(index, counts, text, weight);
    count(index, counts, code, weight * 0.6);
    count(index, counts, heading || title, 3);
    for (const [term, amount] of counts) {
      increase(index.frequency, term, 1);
      increase(page.counts, term, (amount / weight) * pageWeight);
    }
    // Anchors and slugs stay in English, so English queries work on translated pages too.
    count(index, counts, [title, slug, anchor].join(" "), 0.5);
    index.sections.push({
      page,
      anchor,
      heading,
      text,
      counts,
      headingTerms: keyTerms(heading),
      headingPhrase: phrase(heading),
      textPhrase: phrase(text),
    });
  }
}

function addSymbol(index, [name, kind, url, module, summary, uses]) {
  const counts = new Map();
  count(index, counts, name, 3);
  count(index, counts, summary, 0.5);
  const isMember = kind !== "module" && name.includes(".");
  index.symbols.push({ name, shortName: name.split(".").at(-1), kind, isMember, url, module, summary, uses, counts });
}

export async function buildIndex(guides, symbols, language) {
  const index = {
    language,
    pages: [],
    sections: [],
    symbols: [],
    frequency: new Map(), // For each term, the number of sections that have it.
    spellings: new Map(), // For each word as it is written, its term.
  };
  for (const [i, guide] of guides.entries()) {
    addGuide(index, guide);
    // Yield to the event loop, so that indexing doesn't block typing.
    if (i % 5 === 0) await new Promise((resolve) => setTimeout(resolve));
  }
  for (const symbol of symbols) addSymbol(index, symbol);
  index.vocabulary = new Set([...index.frequency.keys(), ...index.spellings.values()]);
  return index;
}
