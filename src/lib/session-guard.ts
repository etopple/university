// Issue #68: session saves must not break reads, and a read must not save an unchanged session.
//
// Why a read saves today: in Cloudflare Access mode, EmDash 1.1's auth middleware calls
// session.set("user", { id }) on EVERY /_emdash request. Astro marks the session dirty on any
// set(), so every request PUTs the same value to the same KV key. KV allows about one write per
// second per key, so a burst of requests in one session gets "KV PUT failed: 429", and Astro
// turns a failed save into an HTTP 500 (render, then again in renderDefaultError).
//
// This module has two parts:
//   guardDriver()      wraps the session storage driver. It skips a write when the value is
//                      byte-identical to what this request read from storage, and it records a
//                      failed write or delete instead of throwing it into Astro.
//   withSessionGuard() wraps the Worker's fetch. It decides what a recorded failure means:
//                      - a read (GET/HEAD outside the sign-in routes): log it and keep the response.
//                        Sign-in in Access mode is the Access JWT, checked on every request before
//                        any session write, so a lost save never lets anyone in.
//                      - a sign-in, sign-out or any other write, or any failed delete (sign-out):
//                        replace the response with a 503, so the person sees an error and the
//                        response's session cookie is not sent.
import { AsyncLocalStorage } from "node:async_hooks";

type Failure = { op: "set" | "remove"; error: unknown };
type Scope = { critical: boolean; reads: Map<string, unknown>; failures: Failure[] };

const scopes = new AsyncLocalStorage<Scope>();

const AUTH_PREFIXES = ["/_emdash/api/auth", "/_emdash/api/setup"];

/** True when a lost session save must fail the request: any write method, or a sign-in/setup route. */
export function isCriticalRequest(request: Request): boolean {
  const method = request.method.toUpperCase();
  if (method !== "GET" && method !== "HEAD") return true;
  const path = new URL(request.url).pathname;
  return AUTH_PREFIXES.some((p) => path === p || path.startsWith(p + "/"));
}

type Driver = {
  getItem?: (key: string, opts?: unknown) => unknown;
  setItem?: (key: string, value: string, opts?: unknown) => unknown;
  removeItem?: (key: string, opts?: unknown) => unknown;
  [k: string]: unknown;
};

export function guardDriver<D extends Driver>(base: D): D {
  return {
    ...base,
    async getItem(key: string, opts?: unknown) {
      const value = await base.getItem!(key, opts);
      scopes.getStore()?.reads.set(key, value ?? null);
      return value;
    },
    async setItem(key: string, value: string, opts?: unknown) {
      const scope = scopes.getStore();
      if (!scope) return base.setItem!(key, value, opts);
      // Unchanged: the session was loaded in this request and the new value is identical.
      if (scope.reads.has(key) && scope.reads.get(key) === value) return;
      try {
        await base.setItem!(key, value, opts);
        scope.reads.set(key, value);
      } catch (error) {
        scope.failures.push({ op: "set", error });
        console.error("[session] save failed:", error);
      }
    },
    async removeItem(key: string, opts?: unknown) {
      const scope = scopes.getStore();
      if (!scope) return base.removeItem!(key, opts);
      try {
        await base.removeItem!(key, opts);
        scope.reads.set(key, null);
      } catch (error) {
        scope.failures.push({ op: "remove", error });
        console.error("[session] delete failed:", error);
      }
    },
  };
}

export async function withSessionGuard(request: Request, run: () => Response | Promise<Response>): Promise<Response> {
  const scope: Scope = { critical: isCriticalRequest(request), reads: new Map(), failures: [] };
  const response = await scopes.run(scope, run);
  if (scope.failures.length === 0) return response;
  if (!scope.critical && scope.failures.every((f) => f.op === "set")) return response;
  await response.body?.cancel().catch(() => {});
  return new Response("Your session could not be saved. Try again in a moment.", {
    status: 503,
    headers: { "Content-Type": "text/plain", "Cache-Control": "private, no-store", "Retry-After": "2" },
  });
}
