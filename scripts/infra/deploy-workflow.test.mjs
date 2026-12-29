// node --test scripts/infra/deploy-workflow.test.mjs
// Issue #57: the preview deploy pipeline. Pin what it may do, so a later edit cannot quietly
// make it deploy production, run D1 migrations or load seed content.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Without \r: a Windows checkout has CRLF line ends.
const wf = readFileSync(new URL("../../.github/workflows/deploy-preview.yml", import.meta.url), "utf8").replace(/\r/g, "");
// Ignore comment lines: only what runs counts.
const code = wf.split("\n").filter((l) => !/^\s*#/.test(l)).join("\n");

test("runs only on pushes to starlight or by hand", () => {
  assert.match(code, /on:\s*\n\s*push:\s*\n\s*branches: \[starlight\]\s*\n\s*workflow_dispatch: \{\}/);
  assert.doesNotMatch(code, /pull_request|schedule:/);
  assert.match(code, /if: github\.ref == 'refs\/heads\/starlight'/);
});

test("the one deploy command is deploy.sh preview --code-only", () => {
  const calls = code.match(/deploy\.sh[^\n]*/g) ?? [];
  assert.deepEqual(calls, ["deploy.sh preview --code-only"]);
});

test("never production, migrations, content loads or a direct wrangler deploy", () => {
  assert.doesNotMatch(code, /production|--migrate|--load-content|FORCE_RELOAD|EMDASH_TARGET_FINGERPRINT/);
  // `wrangler deployments` (read only, in live-version.sh) is allowed; `wrangler deploy` is not.
  assert.doesNotMatch(code, /wrangler (deploy\b|d1|secret|versions)/);
});

test("the rollback targets only the preview Worker, and only after a failed deploy step", () => {
  const rollbacks = code.match(/wrangler rollback[^\n]*/g) ?? [];
  assert.equal(rollbacks.length, 1);
  assert.match(rollbacks[0], /--config wrangler\.jsonc --env preview /);
  assert.match(code, /if: failure\(\) && steps\.deploy\.outcome == 'failure'/);
  const live = readFileSync(new URL("./live-version.sh", import.meta.url), "utf8");
  assert.match(live, /wrangler deployments list --json --config wrangler\.jsonc --env preview /);
});

test("never cancels a running deploy, and reads the repo only", () => {
  assert.match(code, /cancel-in-progress: false/);
  assert.match(code, /permissions:\s*\n\s*contents: read\s*\n/);
});
