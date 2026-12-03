// node --experimental-strip-types --test src/lib/error-detail.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { errorDetail, expandErrorArgs, installErrorDetail } from "./error-detail.ts";

test("keeps name, message, code and the cause chain ahead of the stack", () => {
  const root = Object.assign(new Error("Network connection lost."), { code: "ECONN" });
  const err = new Error("D1_ERROR: internal error", { cause: root });
  const line = errorDetail(err);
  const head = line.split("\n")[0];
  assert.equal(head, "Error: D1_ERROR: internal error | cause: Error: Network connection lost. code=ECONN");
  assert.match(line, /\n.*Error: D1_ERROR/);
});

test("names an empty message and a non-Error cause", () => {
  const err = new Error("", { cause: { status: 503 } });
  assert.equal(errorDetail(err).split("\n")[0], "Error: (empty message) | cause: {\"status\":503}");
});

test("stops on a cause loop", () => {
  const a = new Error("a");
  const b = new Error("b", { cause: a });
  (a as { cause?: unknown }).cause = b;
  assert.equal(errorDetail(a).split("\n")[0], "Error: a | cause: Error: b");
});

test("leaves non-Error args alone", () => {
  const out = expandErrorArgs(["[cron] Tick failed:", 3, new TypeError("x")]);
  assert.equal(out[0], "[cron] Tick failed:");
  assert.equal(out[1], 3);
  assert.match(String(out[2]), /^TypeError: x/);
});

test("install wraps console.error once and still calls through", () => {
  const seen: unknown[][] = [];
  const fake = { error: (...a: unknown[]) => { seen.push(a); } } as unknown as Console;
  installErrorDetail(fake);
  installErrorDetail(fake);
  fake.error("[backup] Scheduled backup failed:", new Error("boom"));
  assert.equal(seen.length, 1);
  assert.match(String(seen[0][1]), /^Error: boom\n/);
});
