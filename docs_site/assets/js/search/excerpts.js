import { IS_CJK, WORD, parts, termsOf } from "./words.js";

const LENGTH = 200;

/** Where the terms appear in a text, as words or as parts of identifiers. */
export function findMatches(text, terms) {
  const matches = [];
  for (const { 0: word, index } of text.matchAll(WORD)) {
    const pieces = IS_CJK.test(word) ? termsOf(word) : terms.has(termsOf(word)[0]) ? [word] : parts(word);
    let offset = -1;
    for (const piece of pieces) {
      offset = word.indexOf(piece, offset + 1);
      const term = termsOf(piece)[0];
      if (terms.has(term)) matches.push({ start: index + offset, end: index + offset + piece.length, term });
    }
  }
  return matches;
}

/** The position that has the most different terms shortly after it. */
function bestPosition(text, terms) {
  const matches = findMatches(text, terms).slice(0, 80);
  const variety = (from) =>
    new Set(matches.filter(({ start, end }) => start >= from && end < from + 120).map(({ term }) => term)).size;
  return matches.reduce((best, { start }) => (variety(start) > variety(best) ? start : best), 0);
}

/** The part of a result's text to show. A page that matched by its title shows its opening. */
export function excerpt({ url, title, text }, terms) {
  const from = (start) => text.slice(start, start + LENGTH) + (text.length > start + LENGTH ? "…" : "");
  const matchedByTitle = !url.includes("#") && findMatches(title, terms).length > 0;
  const position = matchedByTitle ? 0 : bestPosition(text, terms);
  const earliest = position - 45;
  if (earliest <= 0) return from(0);

  const before = text.slice(earliest, position);
  const previousSentence = before.match(/^.*(?:[.!?:] |。)/)?.[0];
  return previousSentence ? from(earliest + previousSentence.length) : "…" + from(earliest + before.indexOf(" ") + 1);
}
