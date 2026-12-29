// Same shape and URL as the @astrojs/sitemap output of the old static site.
import type { APIRoute } from "astro";
import { sitemapIndex } from "../lib/robots";

export const prerender = false;

export const GET: APIRoute = ({ url }) =>
  new Response(sitemapIndex(url.origin), { headers: { "content-type": "application/xml", "cache-control": "public, max-age=300" } });
