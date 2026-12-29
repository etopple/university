// What the public search box sends to EmDash's search().
//
// EmDash escapes the query itself (escapeQuery in emdash/dist/search-*.mjs, 1.1.0):
// - each whitespace-separated word becomes a quoted prefix term: "word"*
// - BUT when the text holds AND, OR, NOT or NEAR as a word (any case, also inside
//   "rock-and-roll"), it passes the text to FTS5 MATCH as raw syntax.
// So "sign-in and common" reached FTS5 as raw text, the hyphen became a column
// filter, and search failed ("no such column: in").
//
// This keeps only letters, numbers, and the hyphen or apostrophe inside a word, and
// never lets an operator word through. EmDash then quotes every word, so no character
// a person types can reach FTS5 as syntax. A word with a hyphen ("sign-in") stays one
// quoted term, which FTS5 reads as the phrase "sign in", as before.

// The same test EmDash makes. Its \b knows only ASCII letters, so "señor" holds "or"
// for EmDash (ñ is not a word letter for \b): split at every such match.
const HAS_OPERATOR = /\b(?:and|or|not|near)\b/i;
const OPERATORS = /\b(?:and|or|not|near)\b/gi;
const HAS_WORD_CHAR = /[\p{L}\p{N}]/u;

export function searchQuery(input: string): string {
  const words = input
    .replace(/[^\p{L}\p{N}\s'-]/gu, " ")
    .split(/\s+/)
    // Cut out every operator EmDash would see: "rock-and-roll" -> "rock-", "-roll";
    // "señor" -> "señ" (its prefix still finds "señor"); "and" -> nothing.
    .flatMap((w) => w.split(OPERATORS))
    // Trim joiners at the ends: "-in" or "'quoted'" are plain words.
    .map((w) => w.replace(/^['-]+|['-]+$/g, ""))
    .filter((w) => HAS_WORD_CHAR.test(w));
  const out = words.join(" ");
  // Cutting cannot make a new operator, but never send one: EmDash would pass the text raw.
  return HAS_OPERATOR.test(out) ? searchQuery(out) : out;
}
