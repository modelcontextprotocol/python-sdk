import { coverage, relevance } from "./query.js";
import { parts, stem } from "./words.js";

// The variable names that the guides use, so that "ctx.elicit" finds Context.elicit.
const VARIABLES = new Map([
  ["mcp", "mcpserver"],
  ["ctx", "context"],
  ["session", "clientsession"],
  ["result", "calltoolresult"],
]);
const MAIN_CLASSES = /^(MCPServer|Client|Context)\b/;

const normalise = (name) => name.toLowerCase().replace(/[_\s]/g, "");
const looksLikeCode = (text) =>
  /^\S+$/.test(text) && /[_.(@]|[a-z][A-Z]|[A-Z]{2}[a-z]/.test(text) && !/^oauth2?$/i.test(text);

/** Read a query such as "@mcp.tool()" or "from mcp import Client" as a name and its owner (a class or module). */
function parseName(index, query) {
  const text = query.replace(/^from (\S+) import /, "$1.").replace(/^(await|class|def) /, "");
  const segments = text.replace(/^@|\(.*$/g, "").split(".");
  const name = segments.at(-1);
  return {
    name,
    owner: normalise(segments.at(-2) ?? ""),
    isImportPath: segments[0] === "mcp" && segments.length > 2,
    isOneWord: /^[a-z]+$/i.test(text),
    isCode: looksLikeCode(text),
    isUnknownCode: looksLikeCode(text) && !index.vocabulary.has(stem(name)),
  };
}

/** A good match in a guide scores about 2, so a higher score puts the symbol first. */
function nameScore(wanted, symbol, clauses, ownerMatches) {
  const typed = normalise(wanted.name);
  const actual = normalise(symbol.shortName);
  const isCompound = parts(symbol.shortName).length > 1;

  if (symbol.shortName === wanted.name) return wanted.isCode ? 4 : /^[A-Z]/.test(wanted.name) ? 2.3 : 1.3;
  if (actual === typed) return isCompound && wanted.isOneWord && !symbol.isMember ? 3 : 1.4;
  if (actual.startsWith(typed) && (typed.length > 2 || ownerMatches)) {
    return (wanted.isUnknownCode ? 2.6 : 0.8) + (0.4 * typed.length) / actual.length;
  }
  const isMisspelling = wanted.isUnknownCode && isCompound && clauses.at(-1).terms.has(stem(symbol.shortName));
  return isMisspelling ? 3 : 0;
}

/** Order similar matches by how many guides use them. */
function popularity({ uses, kind, isMember, name }) {
  const isTopLevel = !isMember && kind !== "module";
  return Math.min(0.35, 0.12 * Math.log(1 + uses)) + (isTopLevel ? 0.08 : 0) + (MAIN_CLASSES.test(name) ? 0.05 : 0);
}

export function scoreApi(index, query, clauses) {
  const wanted = parseName(index, query);
  return index.symbols.flatMap((symbol) => {
    const { name, kind, url, module, summary, counts } = symbol;
    const owner = normalise([...module.split("."), ...name.split(".")].at(-2));
    const ownerMatches = Boolean(wanted.owner) && [wanted.owner, VARIABLES.get(wanted.owner)].includes(owner);

    let score = coverage(clauses, counts) > 0.7 ? relevance(clauses, counts) : 0;
    if (!wanted.owner || ownerMatches || wanted.isImportPath) {
      score = Math.max(score, nameScore(wanted, symbol, clauses, ownerMatches));
    }
    if (!score) return [];

    // A guide usually explains a bare module name or field name better than the reference does.
    if (!wanted.owner && kind === "module") score = Math.min(score, 1.2);
    if (!wanted.owner && symbol.isMember && !/method|function/.test(kind)) score = Math.min(score, 1.6);
    score += popularity(symbol) + (ownerMatches ? 0.4 : 0);
    return { score, url, title: name, path: module, text: summary, kind };
  });
}
