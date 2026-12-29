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
