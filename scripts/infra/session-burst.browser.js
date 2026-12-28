// Issue #68 proof: 16 parallel READ requests in one signed-in admin session.
// Run it in the browser console of a signed-in tab on <site>/_emdash/admin. It sends GETs only.
// Pass: "5xx: 0". Before the fix, some of these came back 500 (KV PUT failed: 429).
(async () => {
  const paths = [
    "schema/collections", "collections", "menus", "taxonomies", "sections", "widget-areas", "settings",
    "content/docs/trash", "content/docs?status=draft", "content/pages", "content/posts", "redirects",
    "bylines", "search?q=vpn", "search?q=backup", "media",
  ];
  const started = new Date().toISOString();
  const statuses = await Promise.all(
    paths.map((p) => fetch("/_emdash/api/" + p, { credentials: "same-origin" }).then((r) => r.status, () => "network error")),
  );
  const rows = paths.map((p, i) => ({ path: p, status: statuses[i] }));
  console.table(rows);
  console.log(`${location.host} ${started} 5xx: ${statuses.filter((s) => typeof s !== "number" || s >= 500).length} of ${paths.length}`);
})();
