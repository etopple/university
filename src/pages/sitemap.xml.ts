// Crawlers that guess /sitemap.xml get the site's own index, not EmDash's sitemap, where
// every URL is a redirect (issue #35). Having this route also stops EmDash from adding its own.
export { GET, prerender } from "./sitemap-index.xml";
