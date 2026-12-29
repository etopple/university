// The menu, home and search helpers (issues #41, #42, #44). Menu shaped like the live "docs-sidebar".
import { test } from "node:test";
import assert from "node:assert/strict";
import { clientOrder, menuToSidebar, sectionTrails, topGuides, topSections, type SidebarEntry } from "./sidebar.ts";

const link = (label: string, url: string) => ({ label, url, children: [] }) as never;
const group = (label: string, children: unknown[]) => ({ label, url: "#", children }) as never;
const MENU = [
  link("Welcome", "/index"),
  group("About us", [group("Vision", [link("Overview", "/about-us%2Fvision-mission-and-focus")]), link("Values", "/about-us%2Fvalues")]),
  group("Team", [link("Meet the Team", "/team%2Fmeet-the-team")]),
  group("Education", [
    group("Self Help Guides", [
      link("Overview", "/education%2Fself-help-guides"),
      link("Slow computer", "/education%2Fself-help-guides%2Fmy-computer-is-running-slow"),
      group("Outlook", [
        link("Overview", "/education%2Fself-help-guides%2Foffice-365-guides%2Foutlook"),
        link("Outlook slow", "/education%2Fself-help-guides%2Foffice-365-guides%2Foutlook%2Foutlook-running-slow-or-search-not-working"),
      ]),
    ]),
    group("Working with eTop", [link("Overview", "/education%2Fwelcome-to-working-with-etop")]),
  ]),
  group("Policies", [group("Policies", [link("Overview", "/policies%2Fpolicies")])]),
  group("Something new", [link("Overview", "/something-new")]),
];
const groups = (s: SidebarEntry[]) => s.filter((e) => "items" in e).map((e) => e.label);

test("every group starts closed; page links keep their decoded URL (#42)", () => {
  const s = menuToSidebar(MENU);
  const walk = (es: SidebarEntry[]): void =>
    es.forEach((e) => ("items" in e ? (assert.equal(e.collapsed, true, e.label), walk(e.items)) : assert.doesNotMatch(e.link, /%2f/i)));
  walk(s);
  assert.equal((s[0] as { link: string }).link, "/");
});

test("client order: self-help guides first, Education container lifted, unknown sections last (#42)", () => {
  const s = clientOrder(menuToSidebar(MENU));
  assert.equal((s[0] as { link: string }).link, "/", "home link stays first");
  assert.deepEqual(groups(s), ["Self Help Guides", "Working with eTop", "Policies", "About us", "Team", "Something new"]);
});

test("a group with one listed child is not lifted: Policies keeps its own label", () => {
  const s = clientOrder(menuToSidebar(MENU));
  assert.ok(groups(s).includes("Policies"));
  assert.equal(topSections(s).find((c) => c.label === "Policies")?.href, "/policies/policies");
});

test("top guides come from the menu, in the given order, and skip pages that are gone (#44)", () => {
  const s = clientOrder(menuToSidebar(MENU));
  const g = topGuides(s, [
    "/education/self-help-guides/office-365-guides/outlook/outlook-running-slow-or-search-not-working",
    "/education/self-help-guides/taken-down-in-the-cms",
    "/education/self-help-guides/my-computer-is-running-slow",
  ]);
  assert.deepEqual(g, [
    { label: "Outlook slow", href: "/education/self-help-guides/office-365-guides/outlook/outlook-running-slow-or-search-not-working/" },
    { label: "Slow computer", href: "/education/self-help-guides/my-computer-is-running-slow/" },
  ]);
});

test("search section trails: first and last name, an Overview belongs to its parent (#41)", () => {
  const t = sectionTrails(clientOrder(menuToSidebar(MENU)));
  assert.deepEqual(t.get("/education/self-help-guides/office-365-guides/outlook/outlook-running-slow-or-search-not-working"), ["Self Help Guides", "Outlook"]);
  assert.deepEqual(t.get("/education/self-help-guides/office-365-guides/outlook"), ["Self Help Guides"]);
  assert.deepEqual(t.get("/education/self-help-guides"), []);
  assert.deepEqual(t.get("/"), []);
});

// The real live menu shape: read from the live site's menu on 2026-12-28 (labels and URLs only).
import { readFileSync } from "node:fs";
import { MORE_GUIDES, sectionChildren } from "./sidebar.ts";
const LIVE: Array<{ label: string; url: string; children: unknown[] }> = JSON.parse(
  readFileSync(new URL("./fixtures/live-menu.json", import.meta.url), "utf8"),
);
const withEducation = (edit: (children: unknown[]) => unknown[]) => {
  const copy = structuredClone(LIVE);
  const edu = copy.find((e) => e.label.includes("Education"))!;
  edu.children = edit(edu.children);
  return copy as never[];
};
/** Label of the top-level group that holds the page, as the visitor sees it in the menu. */
const groupOf = (s: SidebarEntry[], path: string): string[] => {
  const has = (e: SidebarEntry): boolean => ("items" in e ? e.items.some(has) : e.link === path);
  return s.filter((e) => "items" in e && has(e)).map((e) => e.label);
};
const LIVE_GROUPS = [
  "🆘 Self Help Guides",
  "⚙️ Welcome to Working with eTop",
  "🌐 Global Client Updates",
  "🔒 Security - Insights",
  "Policies",
  "📺 Media - Education!",
  "About us",
  "Team",
  "🆙 eTop- Process!",
  "🔧 Ticket Fix Guides",
];

test("live menu, no direct page: every Education section is lifted, the new one after the listed ones", () => {
  const s = clientOrder(menuToSidebar(LIVE as never[]));
  assert.equal((s[0] as { link: string }).link, "/");
  assert.deepEqual(groups(s), LIVE_GROUPS);
  assert.ok(!groups(s).includes(MORE_GUIDES));
  assert.deepEqual(groupOf(s, "/education/self-help-guides/my-computer-is-running-slow"), ["🆘 Self Help Guides"]);
  assert.deepEqual(groupOf(s, "/ticket-fix-guides/mapped-network-drive-does-not-connect"), ["🔧 Ticket Fix Guides"]);
  assert.deepEqual(groupOf(s, "/education/etop-process"), ["🆙 eTop- Process!"]);
});

test("live menu, one direct page in Education: only that page moves, into a last group More guides", () => {
  const s = clientOrder(
    menuToSidebar(withEducation((c) => [...c, { label: "Loose guide", url: "/education%2Floose-guide", children: [] }])),
  );
  assert.deepEqual(groups(s), [...LIVE_GROUPS, MORE_GUIDES], "the rest of the menu does not change");
  assert.deepEqual(groupOf(s, "/education/loose-guide"), [MORE_GUIDES]);
  assert.deepEqual(groupOf(s, "/education/self-help-guides/my-computer-is-running-slow"), ["🆘 Self Help Guides"]);
  const trails = sectionTrails(s);
  assert.deepEqual(trails.get("/education/loose-guide"), [MORE_GUIDES], "a loose page is not a landing page");
  assert.deepEqual(sectionChildren(s, "/education/loose-guide"), []);
  const more = s.at(-1) as { items: SidebarEntry[]; collapsed?: boolean };
  assert.equal(more.collapsed, true);
});

test("live menu, a direct page first in Education: More guides is still last", () => {
  const s = clientOrder(
    menuToSidebar(withEducation((c) => [{ label: "Loose guide", url: "/education%2Floose-guide", children: [] }, ...c])),
  );
  assert.deepEqual(groups(s), [...LIVE_GROUPS, MORE_GUIDES]);
  assert.deepEqual(groupOf(s, "/education/loose-guide"), [MORE_GUIDES]);
});

test("live menu, another unknown section in Education: it is lifted in menu order, nothing else moves", () => {
  const s = clientOrder(
    menuToSidebar(
      withEducation((c) => [{ label: "Brand new", url: "#", children: [{ label: "Overview", url: "/brand-new", children: [] }] }, ...c]),
    ),
  );
  assert.deepEqual(groups(s), [...LIVE_GROUPS.slice(0, -1), "Brand new", "🔧 Ticket Fix Guides"]);
  assert.deepEqual(groupOf(s, "/brand-new"), ["Brand new"]);
  assert.deepEqual(groupOf(s, "/ticket-fix-guides/mapped-network-drive-does-not-connect"), ["🔧 Ticket Fix Guides"]);
});

test("live menu: every page shows exactly once after the reorder", () => {
  const menu = withEducation((c) => [...c, { label: "Loose guide", url: "/education%2Floose-guide", children: [] }]);
  const count = (es: SidebarEntry[]): number => es.reduce((n, e) => n + ("items" in e ? count(e.items) : 1), 0);
  const before = count(menuToSidebar(menu));
  const s = clientOrder(menuToSidebar(menu));
  assert.equal(count(s), before);
  assert.ok(before > 100, `the live fixture holds the real menu (${before} links)`);
});
