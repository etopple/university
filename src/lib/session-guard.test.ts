// node --experimental-strip-types --test src/lib/session-guard.test.ts
// Issue #68. Runs Astro's real AstroSession and unstorage's real Cloudflare KV driver over a fake
// KV namespace that, like Cloudflare KV, refuses a second write to one key within a second (429).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createStorage } from "unstorage";
import cloudflareKVBinding from "unstorage/drivers/cloudflare-kv-binding";
import { AstroSession, PERSIST_SYMBOL } from "../../node_modules/astro/dist/core/session/runtime.js";
import { AstroCookies } from "../../node_modules/astro/dist/core/cookies/cookies.js";
import { guardDriver, isCriticalRequest, withSessionGuard } from "./session-guard.ts";

const ORIGIN = "https://university.example";

function fakeKV({ failPut = false, failDelete = false } = {}) {
  const data = new Map<string, string>();
  const lastPut = new Map<string, number>();
  const kv = {
    puts: 0,
    deletes: 0,
    data,
    async get(key: string) {
      return data.get(key) ?? null;
    },
    async put(key: string, value: string) {
      kv.puts++;
      const now = Date.now();
      if (failPut || now - (lastPut.get(key) ?? -Infinity) < 1000) throw new Error("KV PUT failed: 429 Too Many Requests");
      lastPut.set(key, now);
      data.set(key, value);
    },
    async delete(key: string) {
      kv.deletes++;
      if (failDelete) throw new Error("KV DELETE failed: 500");
      data.delete(key);
    },
  };
  return kv;
}

type KV = ReturnType<typeof fakeKV>;

function storageFor(kv: KV, guarded: boolean) {
  const base = cloudflareKVBinding({ binding: kv as never });
  const driver = guarded ? guardDriver(base) : base;
  // Astro adds these two itself (core/session/runtime.js #ensureStorage).
  return createStorage({ driver: { ...driver, hasItem: () => false, getKeys: () => [] } as never });
}

// One request through the same steps Astro takes: the route touches the session, then Astro
// persists it (PERSIST_SYMBOL, called from FetchState.finalizeAll) before the response leaves.
async function request(
  storage: ReturnType<typeof createStorage>,
  opts: { method?: string; path: string; cookie?: string },
  route: (session: AstroSession) => Response | Promise<Response>,
) {
  const req = new Request(ORIGIN + opts.path, {
    method: opts.method ?? "GET",
    headers: opts.cookie ? { cookie: `astro-session=${opts.cookie}` } : {},
  });
  return withSessionGuard(req, async () => {
    const cookies = new AstroCookies(req);
    const session = new AstroSession({
      cookies,
      config: { driver: "cloudflare-kv-binding" },
      runtimeMode: "production",
      mockStorage: storage,
      logger: { error() {} },
    } as never);
    let res: Response;
    try {
      res = await route(session);
    } finally {
      await session[PERSIST_SYMBOL]();
    }
    const headers = new Headers(res.headers);
    for (const c of cookies.headers()) headers.append("set-cookie", c);
    return new Response(res.body, { status: res.status, headers });
  });
}

function sessionCookie(res: Response) {
  const m = /astro-session=([^;]+)/.exec(res.headers.get("set-cookie") ?? "");
  return m?.[1];
}

// EmDash 1.1 Access mode (handleExternalAuth): valid Access JWT, then session.set("user") every time.
const accessRead = (userId: string, body = "[]") => (session: AstroSession) => {
  session.set("user", { id: userId });
  return new Response(body, { status: 200 });
};

async function signedIn(kv: KV, guarded = true) {
  const storage = storageFor(kv, guarded);
  const first = await request(storage, { path: "/_emdash/api/collections" }, accessRead("u1"));
  assert.equal(first.status, 200);
  const cookie = sessionCookie(first);
  assert.ok(cookie);
  return { storage, cookie };
}

const BURST = [
  "schema/collections", "collections", "menus", "taxonomies", "sections", "widget-areas", "settings",
  "content/docs/trash", "content/docs?status=draft", "content/pages", "content/posts", "redirects",
  "bylines", "search?q=a", "search?q=b", "media",
];

test("BEFORE (unguarded driver): an unchanged session is written on every read and the burst hits 429", async () => {
  const kv = fakeKV();
  const { storage, cookie } = await signedIn(kv, false);
  const results = await Promise.allSettled(
    BURST.map((p) => request(storage, { path: "/_emdash/api/" + p, cookie }, accessRead("u1"))),
  );
  assert.equal(kv.puts, 1 + BURST.length, "every read PUTs the same value");
  assert.ok(results.some((r) => r.status === "rejected" && /429/.test(String(r.reason))), "Astro gets the 429 and renders a 500");
});

test("an unchanged session causes no write: 16 parallel reads in one session, 0 writes, all 200", async () => {
  const kv = fakeKV();
  const { storage, cookie } = await signedIn(kv);
  const putsAfterSignIn = kv.puts;
  const results = await Promise.all(
    BURST.map((p) => request(storage, { path: "/_emdash/api/" + p, cookie }, accessRead("u1"))),
  );
  assert.deepEqual(results.map((r) => r.status), BURST.map(() => 200));
  assert.equal(kv.puts, putsAfterSignIn);
});

test("a changed session is still saved", async () => {
  const kv = fakeKV();
  const { storage, cookie } = await signedIn(kv);
  await new Promise((r) => setTimeout(r, 1100)); // past the fake KV's one-write-a-second limit
  const before = kv.puts;
  const res = await request(storage, { path: "/_emdash/api/settings", cookie }, (s) => {
    s.set("user", { id: "u2" });
    return new Response("{}");
  });
  assert.equal(res.status, 200);
  assert.equal(kv.puts, before + 1);
  const check = await request(storage, { path: "/_emdash/api/settings", cookie }, async (s) =>
    new Response(JSON.stringify(await s.get("user"))),
  );
  assert.equal(await check.text(), '{"id":"u2"}');
});

test("a failed save on a read still answers, with its body", async () => {
  const kv = fakeKV({ failPut: true });
  const storage = storageFor(kv, true);
  const res = await request(storage, { path: "/_emdash/api/content/docs/trash" }, accessRead("u1", '{"items":[]}'));
  assert.equal(res.status, 200);
  assert.equal(await res.text(), '{"items":[]}');
});

test("a failed save with a missing or invalid sign-in does not let the person in", async () => {
  const kv = fakeKV({ failPut: true });
  const storage = storageFor(kv, true);
  // EmDash refuses before any session write when the Access JWT is missing or invalid.
  const denied = await request(storage, { path: "/_emdash/api/content/docs" }, () => new Response("Authentication failed", { status: 401 }));
  assert.equal(denied.status, 401);
  // A read whose save failed leaves no signed-in session behind: the next request with that
  // cookie and no Access JWT finds no user in the session.
  const read = await request(storage, { path: "/" }, accessRead("u1"));
  const cookie = sessionCookie(read);
  assert.ok(cookie);
  const later = await request(storage, { path: "/", cookie }, async (s) => new Response(JSON.stringify((await s.get("user")) ?? null)));
  assert.equal(await later.text(), "null");
  assert.equal(kv.data.size, 0);
});

test("a failed save at sign-in reports an error and sends no session cookie", async () => {
  for (const [method, path] of [
    ["POST", "/_emdash/api/auth/passkey/verify"],
    ["GET", "/_emdash/api/auth/oauth/github/callback?code=x"],
    ["GET", "/_emdash/api/auth/magic-link/verify?token=x"],
  ]) {
    const storage = storageFor(fakeKV({ failPut: true }), true);
    const res = await request(storage, { method, path }, accessRead("u1", '{"success":true}'));
    assert.equal(res.status, 503, path);
    assert.equal(res.headers.get("set-cookie"), null, path);
    assert.doesNotMatch(await res.text(), /success/);
  }
});

test("a failed save at sign-out reports an error", async () => {
  const kv = fakeKV();
  const { cookie } = await signedIn(kv);
  const failing = storageFor(Object.assign(kv, { delete: async () => { throw new Error("KV DELETE failed: 500"); } }), true);
  const res = await request(failing, { method: "POST", path: "/_emdash/api/auth/logout", cookie }, (s) => {
    s.destroy();
    return new Response('{"success":true}');
  });
  assert.equal(res.status, 503);
});

test("which requests must report a failed save", () => {
  const r = (method: string, path: string) => isCriticalRequest(new Request(ORIGIN + path, { method }));
  assert.equal(r("GET", "/_emdash/api/content/docs"), false);
  assert.equal(r("HEAD", "/"), false);
  assert.equal(r("GET", "/_emdash/api/authors"), false);
  assert.equal(r("GET", "/_emdash/api/auth/oauth/x/callback"), true);
  assert.equal(r("GET", "/_emdash/api/setup/status"), true);
  assert.equal(r("POST", "/_emdash/api/content/docs"), true);
  assert.equal(r("DELETE", "/_emdash/api/content/docs/1"), true);
});
