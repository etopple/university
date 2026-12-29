// Issue #31: apply.mjs must not write to production by accident.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { checkApplyTarget } from "../lib/production-guard.mjs";

const PROD = ["https://university.etop.tech", "https://www.university.etop.tech", "https://University.etop.tech/", "https://university-emdash.williampote.workers.dev", "https://university.etop.tech./", "https://university-emdash.williampote.workers.dev./"];
const PREVIEW = "https://university-emdash-preview.williampote.workers.dev";

test("production is refused without --production", () => {
  for (const url of PROD) assert.throws(() => checkApplyTarget({ url }), /REFUSED: .* is production/);
});

test("--overwrite is refused on production even with --production", () => {
  for (const url of PROD) assert.throws(() => checkApplyTarget({ url, production: true, overwrite: true }), /--overwrite/);
});

test("--production or --dry-run lets a run reach production", () => {
  for (const url of PROD) {
    assert.doesNotThrow(() => checkApplyTarget({ url, production: true }));
    assert.doesNotThrow(() => checkApplyTarget({ url, dryRun: true }));
  }
});

test("the preview and local sites are not gated", () => {
  assert.doesNotThrow(() => checkApplyTarget({ url: PREVIEW, overwrite: true }));
  assert.doesNotThrow(() => checkApplyTarget({ url: "http://localhost:4321" }));
  // A look-alike host is not production.
  assert.doesNotThrow(() => checkApplyTarget({ url: "https://university.etop.tech.example.com" }));
});

test("apply.mjs stops before any request to production", () => {
  const apply = fileURLToPath(new URL("../apply.mjs", import.meta.url));
  // Port 9 (discard): if the guard ever breaks, the request fails locally instead of reaching the site.
  const r = spawnSync(process.execPath, [apply, "--url", "https://university.etop.tech:9", "--token", "x"], { encoding: "utf8" });
  assert.equal(r.status, 1);
  assert.match(r.stderr, /REFUSED: university\.etop\.tech is production/);
});
