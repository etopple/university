import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";
import { searchQuery } from "./search-query.ts";

// EmDash's own escapeQuery, loaded from the installed package (not a copy), so an EmDash
// upgrade that changes it is tested too.
const dist = new URL("../../node_modules/emdash/dist/", import.meta.url);
const file = readdirSync(dist).find((f) => /^search-.*\.mjs$/.test(f) && readFileSync(new URL(f, dist), "utf8").includes("function escapeQuery("));
assert.ok(file, "emdash dist has escapeQuery");
const src = readFileSync(new URL(file!, dist), "utf8");
const consts = ["WHITESPACE_SPLIT_PATTERN", "FTS_OPERATORS_PATTERN", "DOUBLE_QUOTE_PATTERN"].map((n) => {
  const m = src.match(new RegExp(`const ${n} = (.*);`));
  assert.ok(m, n);
  return `const ${n} = ${m![1]};`;
});
const body = src.slice(src.indexOf("function escapeQuery("), src.indexOf("\n}\n", src.indexOf("function escapeQuery(")) + 2);
const escapeQuery = new Function(`${consts.join("\n")}\n${body}\nreturn escapeQuery;`)() as (q: string) => string;

// A real FTS5 table with EmDash's tokenizer.
const { DatabaseSync } = createRequire(import.meta.url)("node:sqlite");
const db = new DatabaseSync(":memory:");
db.exec(`CREATE VIRTUAL TABLE f USING fts5(id, t, tokenize='porter unicode61')`);
const PAGES: Record<string, string> = {
  signin: "Sign-in problems are common after a password change",
  printer: "Troubleshooting common printer issues",
  outlook: "Outlook running slow or search not working",
  drive: "Mapped network drive does not connect",
  rock: "Rock and roll on the C:/ drive (a test page)",
  dont: "Don't click a suspicious link",
  senor: "Señor García can sign-in from Ελλάδα",
  senal: "Señal of the Wi-Fi network",
};
for (const [id, t] of Object.entries(PAGES)) db.prepare("INSERT INTO f VALUES (?, ?)").run(id, t);
const run = (match: string): string[] =>
  match ? (db.prepare("SELECT id FROM f WHERE f MATCH ? ORDER BY id").all(match) as { id: string }[]).map((r) => r.id) : [];
/** What the site does now: the box text -> searchQuery -> EmDash escapeQuery -> MATCH. */
const site = (box: string) => run(escapeQuery(searchQuery(box)));
/** What the site did before this fix (src/pages/api/search.ts at 6806abf). */
const before = (box: string) =>
  run(escapeQuery(box.replace(/[^\p{L}\p{N}\s'-]/gu, " ").split(/\s+/).filter(Boolean).map((t) => `"${t.replace(/"/g, "")}"*`).join(" ")));

test("the reported bug: sign-in followed by another word was an FTS5 syntax error", () => {
  assert.throws(() => before("sign-in and common"), /no such column/);
  assert.deepEqual(site("sign-in and common"), ["signin"]);
  assert.deepEqual(site("sign-in common"), ["signin"]);
});

test("every special character a person may type gives results, never an error", () => {
  const boxes = [
    'sign-in "common"', "sign-in 'common'", "don't click", "C:/ drive", "drive:", "print*", "printer+issues",
    "(printer) issues", "printer AND issues", "printer OR outlook", "NOT printer", "printer NEAR issues",
    "rock-and-roll", "near", "and or not", "---", "'", '"', "*", "^printer", "printer^2", "a/b\\c", "100%", "#printer", "sign‑in",
    "printer; DROP TABLE f", "outlook {slow}", "outlook [slow]", "outlook <slow>", "t:printer", "-printer", "printer-", "émoji 😀 printer",
    "señor sign-in", "sign-in señor", "señor 1-2", "señor don't", "Ελλάδαor sign-in", "x١and sign-in", "ANDroid-or", "notnear-near",
  ];
  for (const b of boxes) assert.doesNotThrow(() => site(b), b);
  assert.deepEqual(site("printer AND issues"), ["printer"]);
  assert.deepEqual(site("(printer) issues"), ["printer"]);
  assert.deepEqual(site('"common" printer'), ["printer"]);
  assert.deepEqual(site("print*"), ["printer"]);
  assert.deepEqual(site("don't click"), ["dont"]);
  assert.deepEqual(site("rock-and-roll"), ["rock"]);
  assert.deepEqual(site("C:/ drive"), ["drive", "rock"]);
  assert.deepEqual(site("and or not"), []);
  assert.deepEqual(site("---"), []);
  for (const b of ["sign-in rock-and-roll", "sign-in not-working", "don't rock-and-roll", "wi-fi not-working"]) {
    assert.doesNotMatch(escapeQuery(searchQuery(b)), /"\+"/, `${b}: no + reaches EmDash's quoting`);
  }
  assert.deepEqual(site("señor sign-in"), ["senor"], "a word with an accent next to an operator letter pair");
  assert.deepEqual(site("Ελλάδα"), ["senor"]);
});

test("where EmDash sees an operator, the site sends barewords only", () => {
  const pattern = new RegExp(src.match(/const FTS_OPERATORS_PATTERN = \/(.*)\/(\w*);/)![1], "i");
  for (const b of ["señor sign-in", "Ελλάδαor x", "x١and y", "éandé", "don't ñor", "señor wi-fi", "señor-x sign-in"]) {
    const q = searchQuery(b);
    assert.match(q, pattern, `${b}: the built text still makes EmDash pass it raw`);
    assert.match(q, /^[\p{L}\p{N}*+ ]*$/u, b);
    assert.doesNotMatch(q, /(^|\s)(AND|OR|NOT|NEAR)(\s|\*|$)/, b);
  }
  assert.equal(searchQuery("señor sign-in"), "señor* sign + in*");
  assert.equal(searchQuery("rock-and-roll"), "rock roll");
  assert.equal(searchQuery("sign-in rock-and-roll"), "sign-in rock roll", "no operator left: EmDash quotes, no stray +");
  assert.equal(searchQuery("señor-x sign-in"), "señor + x* sign + in*");
  assert.equal(searchQuery("orange notebook android"), "orange notebook android", "no operator: plain words");
});

test("a normal query gives the same results as before", () => {
  for (const b of ["printer", "common", "outlook slow", "sign-in", "mapped network drive", "password change", "print", "don't", "connect", "señor", "señ", "Ελλάδα", "señor garcía", "wi-fi"]) {
    assert.deepEqual(site(b), before(b), b);
  }
  assert.deepEqual(site("sign-in"), ["senor", "signin"]);
  assert.deepEqual(site("señor"), ["senor"], "señor does not also find señal");
  assert.deepEqual(site("señor sign-in"), ["senor"]);
  assert.deepEqual(site("print"), ["printer"]);
});

test("searchQuery keeps words and drops operators and symbols", () => {
  assert.equal(searchQuery("sign-in and common"), "sign-in common");
  assert.equal(searchQuery('"quoted" (x) a*b c:d e/f g+h'), "quoted x a b c d e f g h");
  assert.equal(searchQuery("NEAR not Or AND"), "");
  assert.equal(searchQuery("señor"), "señor*");
  assert.equal(searchQuery("'-in-' don't"), "in don't");
});

test("5,000 mixed inputs: no FTS5 error, and no + is ever quoted as a word", () => {
  const bits = ["and", "or", "not", "near", "AND", "NEAR", "ñ", "é", "١", "Ω", '"', "'", "-", ":", "*", "(", ")", "^", "+", "/", "_", " ", "sign", "in", "x", "\u0301", "😀", "\\", "."];
  let seed = 42;
  const rnd = (n: number) => ((seed = (seed * 1103515245 + 12345) % 2 ** 31), seed % n);
  for (let k = 0; k < 5000; k++) {
    let box = "";
    for (let j = 0, n = 1 + rnd(8); j < n; j++) box += bits[rnd(bits.length)];
    const match = escapeQuery(searchQuery(box));
    assert.doesNotMatch(match, /"\+"/, box);
    assert.doesNotThrow(() => run(match), box);
  }
});
