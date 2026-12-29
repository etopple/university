// The menu, home and search helpers (issues #41, #42, #44). Menu shaped like the live "docs-sidebar".
import { test } from "node:test";
import assert from "node:assert/strict";
import { menuToSidebar, sectionChildren, sectionTrails, topGuides, topicPage, topicSlug, topSections, type SidebarEntry } from "./sidebar.ts";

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

test("the CMS menu order is kept: no group is re-sorted or lifted (regroup)", () => {
  const s = menuToSidebar(MENU);
  assert.deepEqual(groups(s), ["About us", "Team", "Education", "Policies", "Something new"]);
});

test("home topic cards open /topics/<group>/ and count the pages", () => {
  const s = menuToSidebar(MENU);
  assert.deepEqual(topSections(s).find((c) => c.label === "Policies"), { label: "Policies", href: "/topics/policies/", count: 1 });
  assert.equal(topSections(s).find((c) => c.label === "Education")?.count, 5);
});

test("top guides come from the menu, in the given order, and skip pages that are gone (#44)", () => {
  const s = menuToSidebar(MENU);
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
  const t = sectionTrails(menuToSidebar(MENU));
  assert.deepEqual(t.get("/education/self-help-guides/office-365-guides/outlook/outlook-running-slow-or-search-not-working"), ["Education", "Outlook"]);
  assert.deepEqual(t.get("/education/self-help-guides/office-365-guides/outlook"), ["Education", "Self Help Guides"]);
  assert.deepEqual(t.get("/education/self-help-guides"), ["Education"]);
  assert.deepEqual(t.get("/"), []);
});

// The regrouped menu: groups, then guides. No group has an Overview.
const FLAT = [
  link("Welcome", "/index"),
  group("Get help from eTop", [link("Contact the eTop helpdesk", "/education%2Fwelcome-to-working-with-etop"), link("Client Portal", "/education%2Fwelcome-to-working-with-etop%2Fhow-to-use-the-etop-client-portal")]),
  group("Fix a problem", [link("Computer slow", "/education%2Fself-help-guides%2Fmy-computer-is-running-slow"), link("Mapped drive", "/ticket-fix-guides%2Fmapped-network-drive-does-not-connect")]),
];

test("flat menu: a first guide is not a landing page, so no cards and its trail is the group", () => {
  const s = menuToSidebar(FLAT);
  assert.deepEqual(sectionChildren(s, "/education/welcome-to-working-with-etop"), []);
  const t = sectionTrails(s);
  assert.deepEqual(t.get("/education/welcome-to-working-with-etop"), ["Get help from eTop"]);
  assert.deepEqual(t.get("/ticket-fix-guides/mapped-network-drive-does-not-connect"), ["Fix a problem"]);
});

test("an Overview first link is still a landing page with its section cards", () => {
  const s = menuToSidebar(MENU);
  const cards = sectionChildren(s, "/education/self-help-guides");
  assert.deepEqual(cards.map((c) => c.label), ["Slow computer", "Outlook"]);
});

test("topic pages: slug from the label, every guide of the group as a card, unknown slug is undefined", () => {
  assert.equal(topicSlug("Get help from eTop"), "get-help-from-etop");
  assert.equal(topicSlug("🆘 Self Help Guides"), "self-help-guides");
  assert.equal(topicSlug("Passwords and sign-in"), "passwords-and-sign-in");
  const s = menuToSidebar(FLAT);
  assert.deepEqual(topicPage(s, "fix-a-problem"), {
    label: "Fix a problem",
    items: [
      { label: "Computer slow", href: "/education/self-help-guides/my-computer-is-running-slow", count: undefined },
      { label: "Mapped drive", href: "/ticket-fix-guides/mapped-network-drive-does-not-connect", count: undefined },
    ],
  });
  assert.equal(topicPage(s, "no-such-topic"), undefined);
  assert.equal(topSections(s)[0].href, "/topics/get-help-from-etop/");
});

// The real live menu shape: read from the live site's menu on 2026-12-28 (labels and URLs only).
import { readFileSync } from "node:fs";
const LIVE: Array<{ label: string; url: string; children: unknown[] }> = JSON.parse(
  readFileSync(new URL("./fixtures/live-menu.json", import.meta.url), "utf8"),
);

test("live menu: kept in CMS order, every top-level group has a topic page", () => {
  const s = menuToSidebar(LIVE as never[]);
  assert.equal((s[0] as { link: string }).link, "/");
  for (const g of topSections(s)) {
    const page = topicPage(s, g.href.split("/")[2]);
    assert.ok(page, g.label);
    // Every card on a topic page opens a page, never another (missing) topic page.
    for (const c of page.items) assert.doesNotMatch(c.href, /^\/topics\//, `${g.label} > ${c.label}`);
  }
  const count = (es: SidebarEntry[]): number => es.reduce((n, e) => n + ("items" in e ? count(e.items) : 1), 0);
  assert.ok(count(s) > 100, "the live fixture holds the real menu");
});
