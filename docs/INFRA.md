# University EmDash: infrastructure

Source of truth for the Cloudflare side of eTop University on EmDash. `docs/BUILD.md` (owned by
the QA/docs lane) pulls its "Where it runs", "Deploy", "Rebuild from zero" and "Access" sections from here.

## Where it runs

EmDash 1.x deploys as a **Cloudflare Worker** (Astro `output: "server"` + `@astrojs/cloudflare`), not
Pages. Config: `wrangler.jsonc` at the repo root. Account: **eTop Technology** `44c7bfb7295ae9cd6050e09af901a4de`.

| | Production | Preview |
|---|---|---|
| Worker | `university-emdash` | `university-emdash-preview` (`--env preview`) |
| URL | `university-emdash.williampote.workers.dev`; `university.etop.tech` after cutover | `https://university-emdash-preview.williampote.workers.dev` |
| D1 (`DB`) | `university-emdash-db` `627de272-335b-45c0-b8a8-92b7063c6fe3` | `university-emdash-db-preview` `a0c481d0-42ef-4ddb-92eb-9aaa97b3aabd` |
| R2 (`MEDIA`) | `university-emdash-media` | `university-emdash-media-preview` |
| KV (`SESSION`, Astro sessions) | `university-emdash-session` `1b71a62ab53a43a0b55248bca303c933` | `university-emdash-session-preview` `7f9b5ba93b574bac9c318cb2c357a5a5` |
| `EMDASH_SITE_URL` (var) | `https://university.etop.tech` (the prod Worker is first deployed at cutover, so it never runs on another origin) | the preview URL |
| Cron | `* * * * *` (scheduled publishing) | same |

All created 2026-10-02 (D1 location hint `wnam`). The old Pages project `etop-university` keeps serving
`university.etop.tech` until the lead's cutover; nothing here touches that DNS or custom domain.

Not used in v1: KV object cache (`CACHE`), the `LOADER` binding and sandboxed plugins, Hyperdrive, a public R2 domain
(media goes through EmDash's authenticated media route), Workers Cache.

## Secrets

Names only. Values live in Worker secrets, never in git, `wrangler.jsonc` or `astro.config.mjs`.

| Name | Envs | Source | Set with |
|---|---|---|---|
| `CF_ACCESS_AUDIENCE` | prod, preview (different values) | AUD tag of that env's Access app | `npx wrangler secret put CF_ACCESS_AUDIENCE [--env preview]` |
| `EMDASH_ENCRYPTION_KEY` | prod, preview | `npx emdash secrets generate` | `npx wrangler secret put EMDASH_ENCRYPTION_KEY [--env preview]` |
| `CLOUDFLARE_API_TOKEN` | operator shell / CI only | Scoped token: D1 Edit + Workers Scripts Edit on the eTop account | shell env, never a file; for the preview pipeline, the GitHub secret `CLOUDFLARE_API_TOKEN` in environment `preview` (starlight only) |

`EMDASH_ENCRYPTION_KEY` only protects plugin settings of type `secret`; v1 installs no such plugin, so a lost key
loses nothing today. Once a plugin stores a secret, keep a recovery copy of the key outside Cloudflare.

## Access (editor and admin)

EmDash runs in **Cloudflare Access mode** (`access()` from `@emdash-cms/cloudflare`): in production Access is the
only way in, and EmDash re-validates the Access JWT on every `/_emdash` request (issuer, signature, audience).

- Team domain: **`etoptech.cloudflareaccess.com`**
- IdP: existing **Azure AD** (Entra) IdP `4d4216f7-e1e2-4a13-a848-5d94920ae2bc`
- Protected paths: **`/_emdash` and `/_emdash/*`** on every hostname. Both entries are needed: a bare `/_emdash` entry
  matches only that exact path (verified 2026-10-02: `/_emdash/admin` returned 404 unprotected until `/*` was added).
  Covering the API too matters; protecting only `/_emdash/admin` breaks the API.
- Public pages stay public: no Access app covers `/`.
- Policy (same as eTop Portal Admin): allow `email_domain = etoptechnology.com`, require login method = the Entra IdP. Session 12h, auto-redirect to Entra.
- Apps, one per env so a preview token cannot open prod:
  - **University EmDash admin (staff)** `39ca3545-7a40-4047-85c2-ab42a4b817d9`: `university.etop.tech/_emdash[/*]`, `www.university.etop.tech/_emdash[/*]` (added before cutover so `www` is never open), `university-emdash.williampote.workers.dev/_emdash[/*]`
  - **University EmDash admin PREVIEW (staff)** `ad705bef-5c98-49aa-80cc-e40fe3bd0d2b`: `university-emdash-preview.williampote.workers.dev/_emdash[/*]`.
    Second policy on this app ONLY: **Service Auth**, include service token `university-e2e`, for the QA lane's
    editor E2E (sends `CF-Access-Client-Id/Secret` plus an EmDash admin API token as Bearer). The token secret goes
    in a GitHub Actions secret or Hudu, never in git. The prod app has no service-token policy.
- **Status 2026-10-02: both apps CREATED** (BJ approved). Checked on the live hostname: `/_emdash`, `/_emdash/admin` and
  `/_emdash/api/...` all 302 to `etoptech.cloudflareaccess.com`; `/` stays 200. The AUD tags are not secret but are set as the
  `CF_ACCESS_AUDIENCE` Worker secret per env (read them from the app in Zero Trust). E2E service token
  `university-e2e` (id `b07a8b64-e2dc-4665-99e0-40b13f61d48e`, expires 2027-10-03) is CREATED (BJ approved) with policy
  "E2E service token (preview only)" (Service Auth) on the preview app; the prod app has only the staff policy (checked via API).
  Credentials: GitHub Actions secrets `UNIVERSITY_E2E_ACCESS_CLIENT_ID` / `UNIVERSITY_E2E_ACCESS_CLIENT_SECRET` on etopple/university.
  Renew before 2027-10-03 (Zero Trust > Access > Service credentials > Refresh) and update both secrets.
- `preview_urls: false` in both envs: version-preview hostnames would be outside the Access app.
- New users are auto-provisioned on first Access login with EmDash's default role (Author, 30); the lead sets `roleMapping` in `astro.config.mjs`.

## Deploy

```bash
bash scripts/infra/deploy.sh production                  # everyday code deploy (= --code-only)
bash scripts/infra/deploy.sh preview                     # same, preview
bash scripts/infra/deploy.sh <env> --migrate             # EmDash upgrade with new core migrations (CLOUDFLARE_API_TOKEN, D1 Edit)
bash scripts/infra/deploy.sh <env> --load-content        # empty D1 only: schema + migrations + all seed pages
```
**Preview deploys itself (#57):** every push to `starlight` runs `.github/workflows/deploy-preview.yml`, which runs
`deploy.sh preview --code-only` with the GitHub secret `CLOUDFLARE_API_TOKEN` (environment `preview`). It never deploys
production, never migrates and never loads content (`scripts/infra/deploy-workflow.test.mjs` pins this). A refused or
failed run before the deploy leaves the deployed preview version as it was; when VERIFY fails after the deploy, the job runs
`wrangler rollback` to the version it found (`scripts/infra/live-version.sh`). `--migrate` and `--load-content` on preview, and every
production deploy, stay manual and gated.

`--code-only` refuses unless the build's migration set equals the D1's `_emdash_migrations` rows and the build's EmDash
version equals the `emdash=<version>` message on the deployed Worker version. Full detail: `docs/BUILD.md` > Deploy.

**The env is picked at build time.** `@astrojs/cloudflare` writes a flattened `dist/server/wrangler.json` for
`CLOUDFLARE_ENV` and `wrangler deploy` follows it, so deploy takes no `--env` (the script sets `CLOUDFLARE_ENV` and
checks the built Worker name). Commands that read `wrangler.jsonc` directly (`d1 execute`, `secret put`) need
`--config wrangler.jsonc --env preview`.

**The D1 trap:** `wrangler deploy` never runs migrations. The script puts the schema in place before deploying:
- `--load-content` runs the content lane's `scripts/emdash/out/d1-load.sql` (full migrated schema, all 90
  `_emdash_migrations` records, 118 pages, menu, FTS; idempotent). It overwrites pages with the seed, so use it pre-cutover only.
- The default runs `emdash migrate` (status, apply, check). EmDash's migrator ignores the wrangler login and needs
  `CLOUDFLARE_API_TOKEN` (D1 Edit). For CI, pass the reviewed fingerprint as `EMDASH_TARGET_FINGERPRINT`.
Content-model changes (collections and fields) are a separate step: see EmDash "Evolving a Deployed Site".

**First admin:** the first person through Access to open `/_emdash` becomes EmDash Admin. Make that a named eTop
person, not the E2E service token. Unauthenticated probes stop at Access and create no user.

**Preview deployed 2026-10-02** by this script (version `9caf3338`), from `emdash/infra` merged with `emdash/core`:
D1 holds 118 docs, 90 migrations, 0 users; `/` 200, `/about-us/values` 308 then 200, `/api/search?q=vpn` 200 with
results, `/_emdash/admin` and `/_emdash/api/...` 302 to Access. `VERIFY OK`. Secrets `CF_ACCESS_AUDIENCE` and
`EMDASH_ENCRYPTION_KEY` are set on the preview Worker; prod secrets get set at cutover.

Any binding added later (`CACHE`, `LOADER`) must be repeated under `env.preview`; bindings are not inherited.
The adapter adds `IMAGES` and `ASSETS` itself.

Node: 22.23.4 or later (Astro 7.5). EmDash 1.8 wants 22.16+, wrangler 4.177 wants 22.19+.

## EmDash upgrade 1.1.0 to 1.8.0 (2026-12-28)

EmDash 1.8.0 adds 11 core migrations. `--code-only` refuses this build until they are in the D1, so each env needs one
`--migrate` run. Tested on a LOCAL D1 loaded from the seed on 1.1.0 and then migrated with the 1.8.0 migrator (not on the
remote D1 driver).

| Migration | What it changes | `down` | On this site (local test) |
|---|---|---|---|
| `092_plugin_kv_options` | Copies plugin KV values (`_plugin_storage`, collection `__kv`) into `options`; keeps the old rows | none | no rows: no change |
| `093_menu_item_orphans` | Moves a menu item whose parent is missing to the top level | none | no orphans: no change |
| `094_media_usage_file_url_reindex` | Marks the media-usage index stale so it re-indexes | none | bookkeeping only |
| `095_plugin_storage_unique_scope` | Rebuilds plugin-storage unique indexes per collection | none | no plugin indexes: no change |
| `096_revision_kind_and_editors` | Adds `revisions.kind` and `revisions.edited_by` (nullable) | drops them | columns added |
| `097_room_storage` | Adds `_emdash_rooms`, `_emdash_room_updates` (co-editing, off) | drops them | tables added, empty |
| `098_user_last_login` | Adds `users.last_login_at` | drops it | column added |
| `099_editorial_comments` | Adds `_emdash_editorial_threads`, `_emdash_editorial_comments` and 5 indexes | drops them | tables added, empty |
| `100_options_prefix_index` | Adds index `idx_options_name_nocase` | drops it | index added |
| `101_verify_setup_owner_email` | Marks the first user verified if Admin, with a passkey and no provider account | none | no users locally. Not in the pre-check: Access users have no passkey, so expect no change; if it runs, it only sets `email_verified` on that one user |
| `102_comments_content_order_index` | Replaces `idx_comments_content` with `idx_comments_content_order` | restores it | index replaced |

Pages, menu items and users were byte-identical before and after. The migration lock was released (`is_locked` 0).

**Rollback: 1.1.0 runs on the migrated database.** Every change adds a table, a nullable column or an index. 1.1.0's
start-up check skips its migrator when the database has at least its 90 rows (it has 101). Tested locally: the 1.1.0
build on the migrated D1 served all 235 page paths byte-identical, and search, a redirect, scheduled publishing and the
backup worked. So:
- Roll back the code with `npx wrangler rollback <version id> --config wrangler.jsonc [--env preview]`. Keep the schema.
  Do not run the `down` steps.
- `deploy.sh` from a 1.1.0 commit refuses ("database has 11 migration(s) this build does not know"). That is by design. After
  a rollback, the next 1.8.0 deploy also refuses `--code-only` (the live version says `emdash=1.1.0`); use `--migrate`, which
  then applies nothing and deploys.
- What 1.1.0 does not show: autosave and recovery revisions written by 1.8.0 look like normal revisions; editorial comments;
  `last_login_at`.
- Last resort only: D1 Time Travel restore to the minute before the migration. It removes every edit made after that minute.

**Release steps.** Do preview first. Run every step from `starlight` after this PR merges. Never deploy from the PR branch.

Pre-check, read only, in each env. Expect `90, 0, 0, 0`. If a number is different, stop and report: plugin indexes need a
maintenance window for `095`, and orphans mean `093` moves menu items.
```bash
npx wrangler d1 execute DB --config wrangler.jsonc [--env preview] --remote --json --command "SELECT (SELECT count(*) FROM _emdash_migrations) AS migrations, (SELECT count(*) FROM _plugin_indexes) AS plugin_indexes, (SELECT count(*) FROM _plugin_storage WHERE collection='__kv') AS plugin_kv, (SELECT count(*) FROM _emdash_menu_items c WHERE c.parent_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM _emdash_menu_items p WHERE p.id = c.parent_id AND p.menu_id = c.menu_id)) AS menu_orphans"
```
Preview:
1. Merge the PR. The preview pipeline runs `deploy.sh preview --code-only` and prints `REFUSED: 11 pending migration(s)`.
   It deploys nothing. This is the expected result.
2. Do the pre-check on preview. Record the live version: `bash scripts/infra/live-version.sh`.
3. `CLOUDFLARE_API_TOKEN=<D1 Edit token> bash scripts/infra/deploy.sh preview --migrate`. At the prompt, confirm only if
   the target is `university-emdash-db-preview`. The run must end with `migrate --check` exit 0 and `VERIFY OK`.
4. Check: `curl -s <preview>/sitemap-0.xml | grep -o "<loc>" | wc -l` gives the page count (not 1);
   `gh workflow run editor-e2e -R etopple/university` passes; `scripts/infra/session-burst.browser.js` in a signed-in admin tab
   shows no 500; `npx wrangler tail --env preview` shows the cron line `Ok`.

Production, after one day on preview, with BJ's go under an etop-changes Change issue:
1. Do the pre-check on production. Write down the time (UTC) and the live version
   (`npx wrangler deployments list --config wrangler.jsonc`). Optional extra copy:
   `npx wrangler d1 export university-emdash-db --remote --output <file outside git>`.
2. `CLOUDFLARE_API_TOKEN=<D1 Edit token> bash scripts/infra/deploy.sh production --migrate`, type `production`, confirm
   only if the target is `university-emdash-db`. It must end `migrate --check` exit 0 and `VERIFY OK`.
3. `python scripts/infra/smoke.py` PASS on both hosts, the sitemap check above, the cron line `Ok`, and a new file under
   `backups/` the next day (the daily review checks it).

The person who runs these steps needs a `CLOUDFLARE_API_TOKEN` with D1 Edit. Using that token and the production run are
BJ's call. Between the migration and the deploy (about a minute) the old 1.1.0 Worker serves the migrated database; the
rollback test above covers that.

## Cutover record (2026-10-04)

- Pages builds of `etop-university` paused via API (deployments off); PR #12 and the visual pass PR #18 merged to `starlight`.
- `deploy.sh production --load-content` → prod Worker `university-emdash` version `1613a3d9`, VERIFY OK, 119/119 menu links.
- Secrets set: `CF_ACCESS_AUDIENCE` (prod app `39ca3545…`), `EMDASH_ENCRYPTION_KEY` (fresh; no plugin secrets exist yet, so it was not backed up: back it up before any plugin stores a secret).
- Parity vs the live site against the prod Worker: PASS, 270 pages, 214 assets, 0 differences.
- Pages custom domains removed; the CNAMEs to `etop-university.pages.dev` could not be deleted (etop-mcp refuses irreversible DNS writes; wrangler login has `zone:read` only), so **zone Worker routes** `university.etop.tech/*` and `www.university.etop.tech/*` → `university-emdash` serve the site. Downtime ~2 min (522 between domain removal and the route).
- `www` lost its Pages-issued certificate; `www.university.etop.tech` was re-added to the Pages project to restore TLS. The Worker route still serves it.
- Image-path Access **Bypass** apps exist for `/_emdash/api/media/file/*` on all four hosts (plus a bare-path app on the apex).
- **#20 plan (BJ's go 2026-10-05, ask e08088; window 2026-10-05 evening PT):** hosts move from zone routes on the Pages CNAMEs to Worker custom domains. Done through the Cloudflare API, not a redeploy, so the Worker code does not change. Zone `etop.tech` = `7249450dba03104707c4d7e70da64595`.
  1. Before: `python scripts/infra/smoke.py` PASS on both hosts; note the 404 count per host (GraphQL `httpRequestsAdaptiveGroups`, host + status).
  2. Apex: `DELETE /zones/<zone>/dns_records/8f79afe759cbb844e0fe329237315a35` (CNAME `university` to `etop-university.pages.dev`), then at once `PUT /accounts/<acct>/workers/domains` `{hostname: "university.etop.tech", service: "university-emdash", zone_id: <zone>}`. Outage is the gap between the two calls. The apex keeps the zone's universal certificate.
  3. Check the apex: 200 from the Worker, `smoke.py university.etop.tech` PASS.
  4. www: same, record `c4cc2f39313d08a7219810ddf95d4b8e`. If the attach is refused because Pages still holds the hostname, remove `www.university.etop.tech` from Pages project `etop-university` and retry. www needs its own certificate (two labels deep), so expect TLS errors on www for a few minutes while it issues.
  5. After: `smoke.py` PASS on both hosts, 404 count per host in line with the baseline, then delete the two zone routes (`8190e39a…` apex, `70e8931a…` www) and remove www from Pages if still there. `wrangler.jsonc` already lists both hosts as `custom_domain`, so the next deploy keeps them.
  - **Rollback (any step):** `DELETE /accounts/<acct>/workers/domains/<id>` for the host (this also removes its DNS record), then recreate the CNAME `etop-university.pages.dev`, proxied. While the zone routes still exist the Worker keeps serving the host; after they are deleted, re-add them (`university.etop.tech/*`, `www.university.etop.tech/*` to `university-emdash`) or follow the pre-#20 rollback below to go back to Pages.
- **#20 done 2026-10-05 18:30-18:43 PT** (etop-changes#21): apex CNAME deleted and custom domain attached in 0.7 s, www in 0.6 s; no TLS gap (www kept the Pages certificate until the Worker's own Google certificates went active about 10 minutes later). Then www removed from Pages and both zone routes deleted. Now: Worker custom domains `university.etop.tech` (`5781a07b…`) and `www.university.etop.tech` (`98f6f170…`), no zone routes, no Pages custom domains, no CNAMEs. `smoke.py` PASS on both hosts before, between and after (118 pages, 222 images; only #21/#22 known broken); no visitor 4xx/5xx after the change. Pages project `etop-university` keeps its last deployment at `etop-university.pages.dev` as the rollback target until #17 (about 2026-10-18).
- **2026-12-28: the zone routes came back.** A production deploy from `starlight` ran while `wrangler.jsonc` still listed
  the two hosts as zone routes (`host/*`), so wrangler put both zone routes back next to the custom domains. Nothing broke:
  both point at `university-emdash`, and a custom domain takes the request before a route. `wrangler.jsonc` now lists the
  hosts as `custom_domain`, and `deploy.sh` refuses a production build that carries a zone route.
  - **Next deploy:** wrangler sends the custom domains (no change; they already exist for this Worker). With no zone routes in
    the config, wrangler does **not** call the routes API, so it neither adds nor deletes zone routes. The two routes added on
    2026-12-28 stay until someone removes them.
  - **Cleanup (route change, BJ's call):** Workers & Pages > `university-emdash` > Settings > Domains & Routes: delete the routes
    `university.etop.tech/*` and `www.university.etop.tech/*`; keep both custom domains. Then `python scripts/infra/smoke.py` must PASS.
- **Rollback (before #20):** delete the two zone routes (Workers & Pages > university-emdash > Settings > Domains & Routes) and re-add `university.etop.tech` to the Pages project; the old deployment still serves at `etop-university.pages.dev`.

## Cutover runbook (infra side; the lead runs the cutover)

Everything runs from the repo root on the branch being shipped, after `npm ci`, logged in with `npx wrangler login`.
`ACC=44c7bfb7295ae9cd6050e09af901a4de`. Expect 1 to 2 minutes when `university.etop.tech` is not served (step 5 to step 6).

**Required before editors upload images:** an Access **Bypass (Everyone)** app for `/_emdash/api/media/file/*` on
`university.etop.tech`, `university-emdash.williampote.workers.dev` and the preview host. EmDash serves uploaded media
from that path and treats it as public. Without the bypass, new images are broken for readers. **Status: waiting on BJ.**
Verify: anonymous `GET /_emdash/api/media/file/does-not-exist` gives EmDash's 404 (not 302), and `/_emdash/admin` still gives 302.

0. **Stop Cloudflare Pages building `starlight` BEFORE the code reaches it.** The Pages project `etop-university`
   builds the `starlight` branch on every push. This code is a Worker (server output): a Pages build of it publishes
   no HTML pages and the live site would 404. Dashboard: Workers & Pages > etop-university > Settings > Builds >
   pause automatic deployments (keep the current deployment serving). Only then merge PR #12 into `starlight` and
   run the steps below from `starlight`. The old Pages deployment keeps serving until step 5, and stays as the
   rollback until it is deleted.
1. **Load prod D1, then deploy the prod Worker (still on workers.dev only).** No request has hit prod yet, so the
   content goes in first:
   ```bash
   bash scripts/infra/deploy.sh production --load-content   # type 'production'; ends in VERIFY OK
   ```
2. **Prod secrets** (the prod Access AUD is `6bf410d5…027d`, from the app `University EmDash admin (staff)`):
   ```bash
   npx wrangler secret put CF_ACCESS_AUDIENCE --config wrangler.jsonc       # paste the prod AUD
   npx emdash secrets generate                                              # copy the emdash_enc_v1_… line
   npx wrangler secret put EMDASH_ENCRYPTION_KEY --config wrangler.jsonc    # paste it; NOT the preview key
   ```
3. **First admin:** a named eTop person (BJ) opens `https://university-emdash.williampote.workers.dev/_emdash/admin`
   through Entra and picks "Empty site" in the wizard, so the loaded content stays. They become Admin; others are Editors (40).
   The wizard rebuilds the sidebar menu with no page references (#25): re-point them right away with
   `scripts/emdash/relink-menu.mjs` (see BUILD.md), then re-run the VERIFY sidebar check.
4. **Parity gate against the prod Worker:** `node scripts/emdash/parity.mjs --candidate https://university-emdash.williampote.workers.dev` exits 0.
5. **Take the hostnames off the Pages project** (the old site stops serving here):
   ```bash
   # Cloudflare dashboard: Workers & Pages > etop-university > Custom domains > remove university.etop.tech and www.university.etop.tech
   # DNS > etop.tech: delete the CNAMEs university and www.university (both point at etop-university.pages.dev)
   ```
6. **Attach them to the Worker.** Add to the TOP level of `wrangler.jsonc` (not `env.preview`), commit, and deploy:
   ```jsonc
   "routes": [
     { "pattern": "university.etop.tech", "custom_domain": true },
     { "pattern": "www.university.etop.tech", "custom_domain": true }
   ],
   ```
   ```bash
   npm run build && npx wrangler deploy     # wrangler creates the DNS records + certs; it refuses if a CNAME still exists
   ```
   `www` is served by the same Worker, and the prod Access app already covers `www.university.etop.tech/_emdash[/*]`.
   Any NEW hostname must be added to that Access app BEFORE it is attached. Optionally add a Single Redirect `www.university.etop.tech/*` to `https://university.etop.tech/${1}`.
7. **Verify on the real domain:** `/` 200, `/about-us/values` 308 then 200, `/api/search?q=vpn` 200, `/_emdash/admin` 302 to
   `etoptech.cloudflareaccess.com`, then the parity gate with `--candidate https://university.etop.tech`.
8. **Leave the Pages project `etop-university` in place for a week** as the rollback, then delete it.

**Rollback** (any step after 5): remove `routes` from `wrangler.jsonc` and deploy (or delete the Worker's custom domains
in the dashboard), then re-add `university.etop.tech` and `www.university.etop.tech` under the Pages project's Custom
domains, which recreates the CNAMEs. The prod D1 and Worker can stay; nothing on the Pages side was changed.

## Health check

- `GET <url>/` returns 200 (public site, no login).
- `GET <url>/_emdash/admin` without a login returns 302 to `etoptech.cloudflareaccess.com`. A 200 here means Access is off: stop.
- `GET <url>/_emdash/api/content/docs` without a login: 302 to Access. A 401 from EmDash does not count: it means Access is not in front. This proves the Access path covers the API, not just the admin UI.
- `deploy.sh` runs these on every VERIFY host (preview: the preview URL; production: workers.dev, `university.etop.tech`
  and `www.university.etop.tech`, issue #32), plus four guide pages (steps with screenshots, a table, collapsible sections,
  a note box; issue #33) and the media path (a missing file must be EmDash's 404, not a 302 to Access). It prints
  `VERIFY OK` / `VERIFY FAILED`. Before it builds, it runs `npm test` and `step-hints.mjs --check` and stops on a failure.
- For a full read-only check of a live host (every sidebar page and image): `python scripts/infra/smoke.py [host ...]`.
- `npx emdash migrate --check --wrangler-config wrangler.jsonc [--wrangler-env preview]` exits 0.
- `npx wrangler tail [--env preview]` shows the cron line `"* * * * *" … Ok` each minute.

## Rebuild from zero

```bash
export CLOUDFLARE_ACCOUNT_ID=44c7bfb7295ae9cd6050e09af901a4de
npx wrangler d1 create university-emdash-db --location wnam            # put the new UUID in wrangler.jsonc
npx wrangler d1 create university-emdash-db-preview --location wnam
npx wrangler r2 bucket create university-emdash-media
npx wrangler r2 bucket create university-emdash-media-preview
npx wrangler kv namespace create university-emdash-session             # put the new id in wrangler.jsonc
npx wrangler kv namespace create university-emdash-session-preview
# Access: create the two apps above (Zero Trust > Access > Applications), copy each AUD tag
npx wrangler secret put CF_ACCESS_AUDIENCE                 # prod AUD
npx wrangler secret put CF_ACCESS_AUDIENCE --env preview   # preview AUD
npx emdash secrets generate        # copy the emdash_enc_v1_... line, then paste it at each prompt:
npx wrangler secret put EMDASH_ENCRYPTION_KEY
npx wrangler secret put EMDASH_ENCRYPTION_KEY --env preview   # use a different generated key
bash scripts/infra/deploy.sh preview --load-content   # a fresh D1 has no tables; load schema + content first
# content: scripts/emdash/apply.mjs (content lane), then scripts/emdash/parity.mjs
```

## Failure alerts

The cron (`* * * * *`) runs scheduled publishing, the daily D1 backup to R2 (`university-emdash-media`, `backups/`)
and maintenance with nobody watching. The Worker itself sends no alert. Failures reach a person through eTop's
**daily Workers Logs review**:

- **When:** once a day at 7:00 AM Pacific, over the last 24 hours. Checks for this Worker start 2026-12-29.
- **What it watches:** the production Worker `university-emdash`. Do not assume it watches the preview Worker.
- **Scheduled runs:** a failure is any run that did not end `ok`, any error line inside an `ok` run, or a large drop
  from the normal count (about 1,440 runs a day).
- **Backup:** a failure is a newest file under `backups/` that is more than 26 hours old, or more than 10% smaller
  than the file before it. The `backups/` prefix and the daily backup come from EmDash's scheduled handler
  (`createScheduledHandler()`, emdash 1.1 and 1.8: the backup module, prefix, file name and 7-file default did not change), not from this repo. If an EmDash upgrade changes them, update the review.
  EmDash writes the backup only while the backup setting in the admin is on (EmDash 1.1 ships it off). It is on in
  production: on 2026-12-28 `backups/` in `university-emdash-media` held 7 files, the newest from 2026-12-28T16:33:51Z
  (1,799,968 bytes). The backups stay in the same R2 bucket: no copy exists outside Cloudflare (issue #34).
- **Who is told:** the review reports its findings to the Chief of Staff, who brings them to BJ, and files a GitHub issue.

Limits. Know these before you trust it:

- It is a once-a-day check, not a live alert. A failure at 7:05 AM is reported the next morning.
- Workers Logs can be sampled, so one error line can be missed. A failure that repeats every minute is very unlikely to be missed.
- The backup check reads the file name, size and time only. It does not test a restore.
- If the review itself does not run, nobody is told.

To look yourself, open Workers Logs for `university-emdash` and filter
`$workers.eventType = "scheduled" AND $metadata.level = "error"`, or `$workers.outcome != "ok"` for runs that failed.
`src/lib/error-detail.ts` turns logged errors into text, so these lines may not carry `$metadata.error`. Filter by level, not by that field.

The ship-check entry for this is `ship-check.json` (`alerts`). If this review stops covering this Worker, change that entry in the same PR.
