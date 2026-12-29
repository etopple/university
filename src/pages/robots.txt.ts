// Replaces EmDash's injected robots.txt (issue #35). Rules: src/lib/robots.ts.
import type { APIRoute } from "astro";
import { robotsTxt } from "../lib/robots";

export const prerender = false;

export const GET: APIRoute = ({ url }) =>
  new Response(robotsTxt(url.origin), { headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "public, max-age=3600" } });
