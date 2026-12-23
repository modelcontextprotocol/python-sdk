// Turn text into terms: the normalised words that the index stores and that a query is matched against.

const CJK = "\\p{sc=Han}\\p{sc=Hiragana}\\p{sc=Katakana}\\p{sc=Hangul}ー";

export const WORD = new RegExp("[" + CJK + "]+|(?:(?![" + CJK + "])[\\p{L}\\p{M}\\p{N}_])+", "gu");

export const IS_CJK = new RegExp("^[" + CJK + "]", "u");

export const STOP = new Set(
  (
    "a an and are as at be by can could do does for from how i if in into is it its me my of on or s should so t " +
    "that the their there this to use using via want was we what when where which while why will with you your"
  ).split(" "),
);

export const words = (text) => text.match(WORD) ?? [];

/** Lower case, without accents. */
const fold = (text) =>
  text
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .normalize("NFC");

/** The words with a space on each side, so that includes() matches only whole words. */
export const phrase = (text) => " " + words(text).join(" ").toLowerCase() + " ";

/** The words in an identifier: "call_tool" and "CallTool" both have two. */
export const parts = (word) =>
  word
    .replace(/([a-z\d])([A-Z])/g, "$1_$2")
    .replace(/([A-Z]{2,})([A-Z][a-z]{2})/g, "$1_$2")
    .split("_")
    .filter(Boolean);

export const sum = (items, value) => items.reduce((total, item) => total + value(item), 0);

/** Remove common English, Russian and Ukrainian endings. */
export function stem(word) {
  word = fold(word);
  if (/^[а-яіїє]{5,}$/.test(word)) return word.replace(/(ами|ями|ого|ов|ів|ам|ах|ом|[аеиоуыьюяіє]{1,2})$/, "");
  // "cors" would otherwise have the same stem as "core".
  if (!/^[a-z]{4,}$/.test(word) || word === "cors") return word;
  return word
    .replace(/ies$/, "y")
    .replace(/([^su])s$/, "$1")
    .replace(/(.{4})is(e|ed|ing|ation)$/, "$1iz$2")
    .replace(/^(.{4,}?)(ation|ating|ated|ate|ment|ion|ing|ed)$/, "$1")
    .replace(/(.{3})e$/, "$1")
    .replace(/([glnpt])\1$/, "$1");
}

const termCache = new Map();

/** A word's terms: itself and, for an identifier, its parts. CJK has no spaces, so it uses pairs of characters. */
export function termsOf(word) {
  if (IS_CJK.test(word)) return Array.from({ length: Math.max(1, word.length - 1) }, (_, i) => word.slice(i, i + 2));
  if (!termCache.has(word)) termCache.set(word, [...new Set([word, ...parts(word)].map(stem))]);
  return termCache.get(word);
}

/** One term for each word, without the stop words. */
export const keyTerms = (text) =>
  words(text)
    .filter((w) => !STOP.has(w.toLowerCase()))
    .flatMap((w) => (IS_CJK.test(w) ? termsOf(w) : termsOf(w)[0]));

/** The number of insertions, deletions, substitutions and swaps of neighbours between two words. */
export function editDistance(a, b) {
  let before;
  let previous = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    for (let j = 1; j <= b.length; j++) {
      row[j] = Math.min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (a[i - 1] !== b[j - 1]));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1])
        row[j] = Math.min(row[j], before[j - 2] + 1);
    }
    [before, previous] = [previous, row];
  }
  return previous[b.length];
}
