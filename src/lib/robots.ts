// robots.txt for the public site (issue #35). With its own robots.txt route the site
// replaces the one EmDash adds, which pointed crawlers at EmDash's /sitemap.xml, where every
// URL is a redirect. Editor images live under /_emdash/api/media/file/ and stay crawlable.
export function robotsTxt(origin: string): string {
  return [
    "User-agent: *",
    "Allow: /",
    "Allow: /_emdash/api/media/file/",
    "Disallow: /_emdash/",
    "",
    `Sitemap: ${origin}/sitemap-index.xml`,
    "",
  ].join("\n");
}

/** The sitemap index: one file, /sitemap-0.xml, with every published page. */
export function sitemapIndex(origin: string): string {
  return `<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>${origin}/sitemap-0.xml</loc></sitemap></sitemapindex>`;
}
