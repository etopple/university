// How a search result shows (issue #41).
import { test } from "node:test";
import assert from "node:assert/strict";
import { resultView, safeSnippet } from "./search-view.ts";

test("title once: a snippet that only repeats the title becomes the marked title", () => {
  const v = resultView({ title: "🖨️ Troubleshooting Common Printer Issues", url: "/x/", snippet: "🖨️ Troubleshooting Common <mark>Printer</mark> Issues", section: "Self Help Guides" });
  assert.equal(v.titleHtml, "🖨️ Troubleshooting Common <mark>Printer</mark> Issues");
  assert.equal(v.snippetHtml, "");
  assert.equal(v.section, "Self Help Guides");
});

test("a snippet from the page body shows under the title", () => {
  const v = resultView({ title: "Resetting computers", url: "/x/", snippet: "…unplug the <mark>printer</mark> first…" });
  assert.equal(v.titleHtml, "Resetting computers");
  assert.equal(v.snippetHtml, "…unplug the <mark>printer</mark> first…");
});

test("only <mark> survives; titles are escaped", () => {
  assert.equal(safeSnippet('<img src=x onerror="alert(1)"><mark>a</mark>'), '&lt;img src=x onerror="alert(1)"&gt;<mark>a</mark>');
  assert.equal(safeSnippet("&lt;b&gt; & co"), "&lt;b&gt; &amp; co");
  const v = resultView({ title: "<b>A</b> & B", url: "/x/", snippet: "" });
  assert.equal(v.titleHtml, "&lt;b&gt;A&lt;/b&gt; &amp; B");
});
