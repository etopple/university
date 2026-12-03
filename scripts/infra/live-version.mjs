// Read `wrangler deployments list --json` on stdin; print the version id that serves 100% of
// traffic in the NEWEST deployment (by created_on, so the list order does not matter), or
// nothing when it cannot tell (bad JSON, empty list, split traffic). Always exits 0 (#57).
export function liveVersion(text) {
  try {
    const deps = JSON.parse(text);
    if (!Array.isArray(deps) || deps.length === 0) return "";
    const newest = deps.reduce((a, b) => (Date.parse(b.created_on) > Date.parse(a.created_on) ? b : a));
    const v = newest.versions ?? [];
    return v.length === 1 && v[0].percentage === 100 && typeof v[0].version_id === "string" ? v[0].version_id : "";
  } catch {
    return "";
  }
}

if (import.meta.url === `file://${process.argv[1]}` || process.argv[1]?.endsWith("live-version.mjs")) {
  let s = "";
  process.stdin.on("data", (d) => (s += d)).on("end", () => process.stdout.write(liveVersion(s)));
}
