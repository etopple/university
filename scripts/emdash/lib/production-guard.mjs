// Which sites are production, and what a content tool may do there (issue #31).
// The live site holds editors' work: the seed must never quietly republish, re-add or
// overwrite pages there.

export const PROD_HOSTS = /^(www\.)?university\.etop\.tech$|^university-emdash\.williampote\.workers\.dev$/;

/**
 * Throws when apply.mjs must not run against `url`.
 *   - Production needs --production (only with BJ's go-ahead), except a --dry-run, which writes nothing.
 *   - --overwrite is refused on production at all times: it replaces pages editors changed.
 */
export function checkApplyTarget({ url, production = false, overwrite = false, dryRun = false }) {
  let host;
  try {
    // A trailing dot ("university.etop.tech.") is the same host.
    host = new URL(url).hostname.toLowerCase().replace(/\.+$/, "");
  } catch {
    throw new Error(`--url is not a URL: ${url}`);
  }
  if (!PROD_HOSTS.test(host)) return;
  if (overwrite) throw new Error(`REFUSED: ${host} is production. --overwrite would replace pages editors changed; it is for a preview before cutover only.`);
  if (!production && !dryRun) throw new Error(`REFUSED: ${host} is production. Pass --production only with BJ's go-ahead, or use --dry-run to look without writing.`);
}
