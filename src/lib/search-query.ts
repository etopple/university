// What the public search box sends to EmDash's search().
//
// EmDash escapes the query itself (escapeQuery in emdash/dist/search-*.mjs, 1.1.0):
// - when the text holds no operator word, each whitespace-separated word becomes a
//   quoted prefix term: "word"*
// - when the text holds AND, OR, NOT or NEAR as a word (any case; its \b knows only
//   ASCII letters, so also inside "rock-and-roll" and "señor"), it passes the text to
//   FTS5 MATCH as raw syntax, with every " doubled.
// So "sign-in and common" reached FTS5 as raw text, the hyphen became a column
// filter, and search failed ("no such column: in").
//
// searchQuery never sends text that FTS5 can read as an error:
// - Normal text: letters, numbers, and a hyphen or apostrophe inside a word, exactly
//   as before. EmDash quotes each word. "sign-in" is the phrase "sign in".
// - Text where EmDash would see an operator: the site builds the raw expression itself,
//   from barewords only (letters and numbers), so EmDash passes it on unchanged.
//   Operator words are dropped. "sign-in" becomes "sign + in*", the same phrase;
//   "señor" becomes "señor*", the same prefix as before.

const EMDASH_OPERATOR = /\b(?:and|or|not|near)\b/i; // the test EmDash makes
const OPERATOR_WORD = /^(?:and|or|not|near)$/i;
const HAS_WORD_CHAR = /[\p{L}\p{N}]/u;

export function searchQuery(input: string): string {
  const words = input
    .replace(/[^\p{L}\p{N}\s'-]/gu, " ")
    .split(/\s+/)
    .map((w) => w.replace(/^['-]+|['-]+$/g, ""))
    .filter((w) => HAS_WORD_CHAR.test(w) && !OPERATOR_WORD.test(w));
  const plain = words.join(" ");
  if (!EMDASH_OPERATOR.test(plain)) return plain;

  // Raw FTS5 from barewords. A word's parts ("sign", "in") make one phrase with a prefix
  // on the last part. A word that held an operator part ("rock-and-roll") gives its
  // other parts as separate words.
  const terms = words.flatMap((w) => {
    const parts = w.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
    const kept = parts.filter((p) => !OPERATOR_WORD.test(p));
    if (!kept.length) return [];
    return kept.length < parts.length ? kept.map((p) => `${p}*`) : [`${kept.join(" + ")}*`];
  });
  return terms.join(" ");
}
