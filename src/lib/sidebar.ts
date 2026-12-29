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
 * Top-level sections in the order clients need them, by each section's landing page (its
 * first link). Labels come from the CMS menu, so a renamed section keeps its place.
 * A section that is not listed keeps its menu order, after the listed ones.
 */
export const CLIENT_ORDER = [
  "/education/self-help-guides",
  "/education/welcome-to-working-with-etop",
  "/education/global-client-updates",
  "/security-insights",
  "/policies/policies",
  "/media-education",
  "/about-us/vision-mission-and-focus",
  "/team/meet-the-team",
  "/education/etop-process",
];

/** Label of the last group that keeps the pages placed directly in the container. */
export const MORE_GUIDES = "More guides";

/** Groups made by clientOrder that have no landing page: their first link is a guide. */
const noLanding = new WeakSet<SidebarGroup>();

/**
 * Put the sections in client order (issue #42): self-help guides first.
 * A top-level group that holds two or more listed sections (today "Education") is a
 * container. ALL of its sections move up one level, also a section that is not in
 * CLIENT_ORDER: it goes after the listed sections, in menu order. Pages placed directly in
 * the container go into one last group, "More guides". The container itself goes.
 * So one added page or section never changes the rest of the menu.
 * Top-level page links (the home page) stay first. Page URLs do not change; only the menu
 * order does.
 */
export function clientOrder(sidebar: Entry[], order: string[] = CLIENT_ORDER): Entry[] {
  const rank = (e: Entry) => {
    const l = firstLink(e);
    const i = l === undefined ? -1 : order.indexOf(norm(l));
    return i < 0 ? order.length : i;
  };
  const listed = (e: Entry) => isGroup(e) && rank(e) < order.length;
  const isContainer = (e: Entry): e is SidebarGroup => isGroup(e) && e.items.filter(listed).length >= 2;
  const lifted: Entry[] = [];
  const loose: SidebarLink[] = [];
  for (const e of sidebar) {
    if (!isContainer(e)) lifted.push(e);
    else for (const c of e.items) isGroup(c) ? lifted.push(c) : loose.push(c);
  }
  const links = lifted.filter((e) => !isGroup(e));
  const groups = lifted.filter(isGroup).map((e, i) => ({ e, i, r: rank(e) }));
  groups.sort((a, b) => a.r - b.r || a.i - b.i);
  const out: Entry[] = [...links, ...groups.map((g) => g.e)];
  if (loose.length) {
    const more: SidebarGroup = { label: MORE_GUIDES, items: loose, collapsed: true };
    noLanding.add(more);
    out.push(more);
  }
  return out;
}

/**
 * When `path` is a section's landing page (the first link in its sidebar group),
 * the other entries of that group: shown as "In this section" cards.
 */
export function sectionChildren(sidebar: Entry[], path: string) {
  const want = norm(path);
  const walk = (entries: Entry[]): ReturnType<typeof card>[] | undefined => {
    for (const e of entries) {
      if (!isGroup(e)) continue;
      const [first, ...rest] = e.items;
      if (first && !isGroup(first) && !noLanding.has(e) && norm(first.link) === want && rest.length) return rest.map(card);
      const deeper = walk(e.items);
      if (deeper) return deeper;
    }
  };
  return walk(sidebar) ?? [];
}

/** Top-level sections for the home page. */
export function topSections(sidebar: Entry[]) {
  return sidebar.filter(isGroup).map(card);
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
 * A group's landing page ("Overview") belongs to its parent, not to itself.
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
      const [first] = e.items;
      if (first && !isGroup(first) && !noLanding.has(e) && !out.has(norm(first.link))) out.set(norm(first.link), trail);
      walk(e.items, [...trail, e.label]);
    }
  };
  walk(sidebar, []);
  for (const [k, t] of out) if (t.length > 2) out.set(k, [t[0], t[t.length - 1]]);
  return out;
}
