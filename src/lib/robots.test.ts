// robots.txt, the sitemap index and the favicon (issues #35, #38).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { robotsTxt, sitemapIndex } from "./robots.ts";

test("robots.txt points at the site's own sitemap and lets editor images be crawled (#35)", () => {
  const r = robotsTxt("https://university.etop.tech");
  assert.match(r, /^Sitemap: https:\/\/university\.etop\.tech\/sitemap-index\.xml$/m);
  assert.doesNotMatch(r, /sitemap\.xml$/m);
  assert.match(r, /^Allow: \/_emdash\/api\/media\/file\/$/m);
  assert.match(r, /^Disallow: \/_emdash\/$/m);
});

test("sitemap index lists /sitemap-0.xml on the same origin", () => {
  assert.match(sitemapIndex("https://www.university.etop.tech"), /<loc>https:\/\/www\.university\.etop\.tech\/sitemap-0\.xml<\/loc>/);
});

test("the site's own routes replace EmDash's robots.txt and /sitemap.xml (EmDash skips a route the site defines)", () => {
  for (const f of ["robots.txt.ts", "sitemap.xml.ts", "sitemap-index.xml.ts"]) assert.ok(existsSync(new URL(`../pages/${f}`, import.meta.url)), f);
});

test("/favicon.ico is a real ICO file (#38)", () => {
  const b = readFileSync(new URL("../../public/favicon.ico", import.meta.url));
  assert.deepEqual([...b.subarray(0, 4)], [0, 0, 1, 0], "ICO header");
  assert.ok(b.readUInt16LE(4) >= 1, "at least one image");
});
