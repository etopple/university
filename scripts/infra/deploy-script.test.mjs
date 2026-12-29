// node --test scripts/infra/deploy-script.test.mjs
// Pin what deploy.sh checks, so a later edit cannot quietly drop a gate (issues #20, #32, #33).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const sh = readFileSync(new URL("./deploy.sh", import.meta.url), "utf8").replace(/\r/g, "");
const code = sh.split("\n").filter((l) => !/^\s*#/.test(l)).join("\n");

test("tests and the step-hints drift check run before the build (#33)", () => {
  const t = code.indexOf("\nenv -u CLOUDFLARE_ENV npm test\n");
  const h = code.indexOf("node scripts/emdash/step-hints.mjs --check");
  const b = code.indexOf("npm run build");
  assert.ok(t > 0 && h > 0 && b > 0, "npm test, step-hints --check and npm run build must all be there");
  assert.ok(t < b && h < b, "both checks must come before the build");
  assert.match(code, /^set -euo pipefail$/m, "a failed check must stop the script");
  // The preview branch exports CLOUDFLARE_ENV=preview, which wrangler's config reader follows:
  // the production config test would then read the preview Worker and fail on every preview deploy.
  assert.doesNotMatch(code, /^\s*npm test\b/m, "npm test must run without CLOUDFLARE_ENV");
});

test("production VERIFY tests the real hostnames, not only workers.dev (#32)", () => {
  assert.match(code, /VERIFY_URLS=\("\$URL" "https:\/\/university\.etop\.tech" "https:\/\/www\.university\.etop\.tech"\)/);
  assert.match(code, /for base in "\$\{VERIFY_URLS\[@\]\}"/);
});

test("VERIFY loads guide pages and the media path on every host (#32, #33)", () => {
  const pages = /VERIFY_PAGES=\(\n([\s\S]*?)\n\)/.exec(code)?.[1].trim().split(/\s+/) ?? [];
  assert.ok(pages.length >= 3, "at least three guide pages");
  for (const p of pages) assert.match(p, /^\/[a-z0-9/-]+\/$/);
  assert.match(code, /\$base\/_emdash\/api\/media\/file\/[^"]+"\)"\n.*want 404/);
});

test("a build that ships a static sitemap or robots.txt is refused before deploy (#35)", () => {
  assert.match(code, /for f in sitemap-index\.xml sitemap-0\.xml sitemap\.xml robots\.txt; do/);
  assert.match(code, /\[\[ ! -e "dist\/client\/\$f" \]\] \|\| \{ echo "REFUSED:/);
  const check = code.indexOf('dist/client/$f');
  assert.ok(check < code.indexOf("npx emdash migrate --status"), "the check must come before the migration");
  assert.ok(check < code.indexOf("npx wrangler deploy --message"), "the check must come before the deploy");
});

test("production builds must carry the two hosts as custom domains, never zone routes (#20)", () => {
  assert.match(code, /university\.etop\.tech=cd,www\.university\.etop\.tech=cd/);
  assert.doesNotMatch(code, /university\.etop\.tech\/\*/);
});
