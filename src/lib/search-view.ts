// How one /api/search result shows in the search box (issue #41). Pure, so it can be tested.

const escapeHtml = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/**
 * EmDash already escapes the indexed text. Escape again anyway, then allow back only the
 * <mark> tags around matches. Entities EmDash wrote stay as they are.
 */
export function safeSnippet(snippet: string): string {
  return String(snippet ?? "")
    .replace(/&(?!(amp|lt|gt|quot|#39);)/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/&lt;(\/?)mark&gt;/g, "<$1mark>");
}

const plain = (html: string) =>
  html
    .replace(/<[^>]*>/g, "")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();

export type SearchResult = { title: string; url: string; snippet?: string; section?: string };

/**
 * Title once, with the match marked when the snippet is only the title again.
 * A snippet from the page body shows under the title. The section names show above it.
 */
export function resultView(res: SearchResult): { titleHtml: string; snippetHtml: string; section: string } {
  const title = String(res.title ?? "");
  const snippet = safeSnippet(res.snippet ?? "");
  const sameAsTitle = plain(snippet) === title.replace(/\s+/g, " ").trim();
  return {
    titleHtml: sameAsTitle && snippet ? snippet : escapeHtml(title),
    snippetHtml: sameAsTitle ? "" : snippet,
    section: String(res.section ?? ""),
  };
}
