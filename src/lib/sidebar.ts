// EmDash menu "docs-sidebar" -> Starlight's sidebar config shape.
// Groups were seeded as custom items with url "#"; pages carry the URL from
// the docs collection's urlPattern ("/{slug}"), so the home page is "/index".
import type { MenuItem } from "emdash";

export type SidebarLink = { label: string; link: string; attrs?: Record<string, string> };
export type SidebarGroup = { label: string; items: SidebarEntry[]; collapsed?: boolean };
export type SidebarEntry = SidebarLink | SidebarGroup;

// EmDash encodes the "/" inside a nested slug as %2F when it fills urlPattern.
export function pageUrl(url: string): string {
  const u = url.replace(/%2f/gi, "/");
  return u === "/index" || u === "/index/" ? "/" : u;
}

/**
 * Every group starts closed (issue #42). Starlight still opens the groups that hold the
 * current page, so a visitor sees only the branch they are in.
 */
export function menuToSidebar(items: MenuItem[]): SidebarEntry[] {
  return items.map((it) =>
    it.children?.length
      ? { label: it.label, items: menuToSidebar(it.children), collapsed: true }
      : { label: it.label, link: pageUrl(it.url), ...(it.target === "_blank" ? { attrs: { target: "_blank" } } : {}) },
  );
}

type Entry = SidebarEntry;
const isGroup = (e: Entry): e is SidebarGroup => "items" in e;
const norm = (u: string) => (u.length > 1 ? u.replace(/\/+$/, "") : u);

/** First page link inside an entry (a group's own landing page). */
function firstLink(e: Entry): string | undefined {
  if (!isGroup(e)) return e.link;
  for (const c of e.items) {
    const l = firstLink(c);
    if (l) return l;
  }
}
function countLinks(e: Entry): number {
  return isGroup(e) ? e.items.reduce((n, c) => n + countLinks(c), 0) : 1;
}
const card = (e: Entry) => ({ label: e.label, href: firstLink(e) ?? "/", count: isGroup(e) ? countLinks(e) : undefined });

/**
 * The menu order in the CMS is the order the visitor sees (regroup, 2026-12). Groups are
 * not re-sorted or lifted here any more.
 *
 * A group has a landing page only when its first link is labelled "Overview". Otherwise
 * its first link is just its first guide: it shows no "In this section" cards and its
 * search trail is the group name.
 */
const isLanding = (e: SidebarGroup) => {
  const [first] = e.items;
  return !!first && !isGroup(first) && /^overview$/i.test(first.label.trim());
};

/** URL part of a top-level group's topic page: "Get help from eTop" -> "get-help-from-etop". */
export function topicSlug(label: string): string {
  return label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}
export const topicUrl = (label: string) => `/topics/${topicSlug(label)}/`;

/**
 * The topic page for `slug`: the top-level group with that topic slug and its entries as
 * cards. Undefined when no group matches (the page is then a 404).
 */
export function topicPage(sidebar: Entry[], slug: string) {
  const g = sidebar.filter(isGroup).find((e) => topicSlug(e.label) === slug);
  // A subgroup (old menu only) opens its own first page: only top-level groups have topic pages.
  return g && { label: g.label, items: g.items.map(card) };
}

/**
 * When `path` is a section's landing page (a first link labelled "Overview"),
 * the other entries of that group: shown as "In this section" cards.
 */
export function sectionChildren(sidebar: Entry[], path: string) {
  const want = norm(path);
  const walk = (entries: Entry[]): ReturnType<typeof card>[] | undefined => {
    for (const e of entries) {
      if (!isGroup(e)) continue;
      const [first, ...rest] = e.items;
      if (isLanding(e) && norm((first as SidebarLink).link) === want && rest.length) return rest.map(card);
      const deeper = walk(e.items);
      if (deeper) return deeper;
    }
  };
  return walk(sidebar) ?? [];
}

/** Top-level sections for the home page: each card opens the group's topic page. */
export function topSections(sidebar: Entry[]) {
  return sidebar.filter(isGroup).map((e) => ({ ...card(e), href: topicUrl(e.label) }));
}

/**
 * The guides the home page and the 404 page list first (issue #44): the problems clients
 * call about most. Each is looked up in the menu; a page that is no longer in the menu
 * is left out, so a page taken down in the CMS never shows here as a broken link.
 */
export const TOP_GUIDES = [
  "/education/self-help-guides/my-computer-is-running-slow",
  "/education/self-help-guides/troubleshooting-common-printer-issues",
  "/education/self-help-guides/office-365-guides/how-to-reset-your-microsoft-365-password",
  "/education/self-help-guides/office-365-guides/microsoft-authenticator/setting-up-mfa-on-a-new-phone",
  "/education/self-help-guides/office-365-guides/outlook/outlook-running-slow-or-search-not-working",
  "/education/self-help-guides/how-to-spot-a-phish",
  "/education/self-help-guides/what-to-do-if-you-clicked-a-suspicious-link",
];

export function topGuides(sidebar: Entry[], paths: string[] = TOP_GUIDES) {
  const byPath = new Map<string, string>();
  const walk = (entries: Entry[]) => {
    for (const e of entries) {
      if (isGroup(e)) walk(e.items);
      else if (!byPath.has(norm(e.link))) byPath.set(norm(e.link), e.label);
    }
  };
  walk(sidebar);
  return paths.flatMap((p) => {
    const label = byPath.get(norm(p));
    return label ? [{ label, href: `${norm(p)}/` }] : [];
  });
}

/**
 * Section names above each page, as the menu shows them: "Self Help Guides > Outlook".
 * A group's landing page (a first link labelled "Overview") belongs to its parent, not to itself.
 * Long trails keep the first and the last name. Used by the search results (issue #41).
 */
export function sectionTrails(sidebar: Entry[]): Map<string, string[]> {
  const out = new Map<string, string[]>();
  const walk = (entries: Entry[], trail: string[]) => {
    for (const e of entries) {
      if (!isGroup(e)) {
        if (!out.has(norm(e.link))) out.set(norm(e.link), trail);
        continue;
      }
      const first = e.items[0] as SidebarLink;
      if (isLanding(e) && !out.has(norm(first.link))) out.set(norm(first.link), trail);
      walk(e.items, [...trail, e.label]);
    }
  };
  walk(sidebar, []);
  // Keep the first and last names only: Education > Self Help Guides > Outlook becomes
  // Education > Outlook (sidebar.test.ts "search section trails"). The flat menu has one name.
  for (const [k, t] of out) if (t.length > 2) out.set(k, [t[0], t[t.length - 1]]);
  return out;
}
