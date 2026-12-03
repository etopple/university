// node --test scripts/infra/live-version.test.mjs
// #57: the rollback must use the version that is live NOW, whatever order wrangler lists in.
import { test } from "node:test";
import assert from "node:assert/strict";
import { liveVersion } from "./live-version.mjs";

const dep = (created_on, ...versions) => ({ created_on, versions });
const old = dep("2026-10-02T01:00:00Z", { version_id: "old", percentage: 100 });
const mid = dep("2026-10-04T01:00:00Z", { version_id: "mid", percentage: 100 });
const now = dep("2026-10-05T04:26:42Z", { version_id: "live", percentage: 100 });

test("picks the newest deployment in either list order", () => {
  assert.equal(liveVersion(JSON.stringify([old, mid, now])), "live");
  assert.equal(liveVersion(JSON.stringify([now, mid, old])), "live");
});

test("prints nothing when it cannot tell", () => {
  assert.equal(liveVersion(""), "");
  assert.equal(liveVersion("not json"), "");
  assert.equal(liveVersion("[]"), "");
  const split = dep("2026-10-06T00:00:00Z", { version_id: "a", percentage: 60 }, { version_id: "b", percentage: 40 });
  assert.equal(liveVersion(JSON.stringify([old, split])), "");
});
