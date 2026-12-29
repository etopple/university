# eTop University (EmDash) - build guide
Last verified: 2026-10-02 by Claude (emdash-qa-docs lane), pre-cutover  
Change history: https://github.com/eTop-Technology/etop-changes/issues?q=label%3Atool%3Auniversity

> **Status: pre-cutover.** `university.etop.tech` is still served by the old static Pages project
> `etop-university` (Starlight built from markdown). Everything below describes the EmDash build on the
> `emdash/integration` branch. Lines marked **(pending)** were not yet true on the verified date.

## What it is

eTop University is eTop's public help and learning site: self-help guides for clients, eTop process
pages, policies and the team page. It runs **Astro + Starlight** for the look and navigation, with
**EmDash** (Cloudflare's open-source CMS, built on Astro) as the content store. eTop staff edit pages
in a browser at `/_emdash/admin` and publish without touching git.

It is **not** a client portal, it holds no client data, and nothing on it needs a login to read.
Only the editor (`/_emdash`) is behind a login.

## Where it runs

All on Cloudflare, account **eTop Technology** (`44c7bfb7295ae9cd6050e09af901a4de`). EmDash needs
server rendering, so it is a **Worker** (Astro `output: "server"` + `@astrojs/cloudflare`), not Pages.
Config: `wrangler.jsonc` at the repo root.

| | Production | Preview |
|---|---|---|
| Worker | `university-emdash` | `university-emdash-preview` (`--env preview`) |
| URL | `university.etop.tech` + `www.university.etop.tech` after cutover. The production Worker is first deployed **at cutover**; until then `university-emdash.williampote.workers.dev` returns 404. | `https://university-emdash-preview.williampote.workers.dev` |
| D1 database (binding `DB`) | `university-emdash-db` `627de272-335b-45c0-b8a8-92b7063c6fe3` | `university-emdash-db-preview` `a0c481d0-42ef-4ddb-92eb-9aaa97b3aabd` |
| R2 bucket (binding `MEDIA`) | `university-emdash-media` | `university-emdash-media-preview` |
| KV (binding `SESSION`, Astro sessions) | `university-emdash-session` `1b71a62ab53a43a0b55248bca303c933` | `university-emdash-session-preview` `7f9b5ba93b574bac9c318cb2c357a5a5` |
| `EMDASH_SITE_URL` (var) | `https://university.etop.tech` | the preview URL |
| Cron | `* * * * *` (runs scheduled publishing) | same |

Resources created 2026-10-02 (D1 location hint `wnam`). Not used in v1: KV object cache (`CACHE`),
the `LOADER` binding and sandboxed plugins, Hyperdrive, a public R2 domain, Workers Cache.

The legacy Pages project `etop-university` keeps serving `university.etop.tech` until the cutover.
Its setup is in `CLOUDFLARE_PAGES_SETUP.md`. Retire both after the cutover.

## How it is built

| Path | What it is | Owner lane |
|---|---|---|
| `astro.config.mjs` | Astro 7.5 + Starlight 0.43 + `emdash` 1.8 on `@astrojs/cloudflare` 14 (server output). `scopedStyleStrategy: "where"` keeps the CSS rules of Starlight 0.42; `sitemap({ filter: () => false })` stops a build-time sitemap from hiding the server-rendered one (#35). Access sign-in via EmDash's `access()` adapter; new users `defaultRole: 40` (Editor). | core |
| `src/pages/[...slug].astro` | Loads the EmDash `docs` entry whose slug is the URL path and renders it in `StarlightPage`. The sidebar comes from the EmDash menu `docs-sidebar`, the TOC from the page's headings. Existing pages get the trailing-slash 308; missing pages return a real 404. Sitemaps are built from EmDash. | core |
| `src/lib/pt.ts`, `src/components/pt/` | Portable Text back to Starlight markup: nested lists and list continuations, asides, tables, `<details>`, images (with their GitBook width/height), code. | core |
| `src/_generated/step-hints.json` | Where each migrated screenshot, code block or extra paragraph sat inside a numbered step, by block key. The editor drops the in-step hints on save but keeps keys, so the theme puts saved pages back exactly (issues #13, #14). Generated from the seed by `scripts/emdash/step-hints.mjs` (`--check` for drift). Blocks added later have new keys and use the theme's own rules. A hint is trusted only while the block is still where the migration put it: right after its step (the block before it is a list item or step content at that level or deeper), and, for text, still a normal paragraph. If an editor moves the block, puts other content in front of it, or turns it into a heading, the hint is ignored and the page shows what the editor made. | content / core |
| `src/lib/sidebar.ts`, `src/components/site/` | The menu from EmDash: every group starts closed, and Starlight opens only the branch with the current page (#42). `CLIENT_ORDER` puts the sections in client order, self-help guides first, by each section's landing page; all sections in the "Education" container are lifted out, also a new one. A section not in the list keeps its menu order, after the listed ones. Pages placed directly in Education go into one last group, "More guides". `TOP_GUIDES` is the "Fix it yourself" list on the home and 404 pages (#44, #47); labels come from the menu, and a page that leaves the menu leaves the list. Search results show the section names from the same menu (#41). | core |
| `src/pages/robots.txt.ts`, `sitemap.xml.ts`, `public/favicon.ico` | The site's own robots.txt and `/sitemap.xml` (EmDash adds its own only when the site has none, and its sitemap lists redirects, #35). `/favicon.ico` for browsers that ask for it (#38). | core |
| `src/plugins/university-boxes.mjs` | EmDash plugin (no server code): editor blocks *Note box: start/end* and *Collapsible section: start/end*. A box is stored flat (start marker, ordinary editable blocks, end marker) so editors can change the text inside it (issue #15). The theme rebuilds the box. | core |
| `src/stubs/satteri.mjs` | Stub for Starlight's native markdown engine, which cannot load in a Worker. Nothing compiles markdown at request time; any call throws loudly. | core |
| `/api/search` | Public search endpoint (EmDash full-text search, published pages only). The search box keeps Starlight's look. Pagefind can't index server-rendered pages, and `/_emdash/api/search` sits behind Access. | core |
| `src/worker.ts`, `wrangler.jsonc` | Worker entry (incl. the scheduled handler for timed publishing), bindings above | core / infra |
| `.emdash/seed.json` | Schema (collection `docs` and its fields), sidebar menu, all 119 pages (118 migrated + the editor how-to). Generated by `build-seed.mjs`, never hand-edited; `build-seed.mjs --check` fails on drift. | content |
| `scripts/emdash/` | Markdown to EmDash migration (`build-seed.mjs`), `d1-sql.mjs` (loads a **new** D1 from the seeded SQLite; idempotent; re-points menu links by slug, because `emdash seed` gives pages fresh IDs each run), `apply.mjs` (REST loader), `parity.mjs` (cutover gate). Own `package.json`. See `scripts/emdash/README.md`. | content / core |
| `wrangler.jsonc`, `scripts/infra/deploy.sh` | Worker config and bindings; build (env picked at build time), put the D1 schema in place, deploy, verify. From infra PR #6. | infra |
| `tests/e2e/` | Editor E2E (Playwright), the live-vs-preview visual diff, and `roundtrip.mjs` (real-editor save of every page on a LOCAL `astro dev`). Own `package.json`. See `tests/e2e/README.md`. | qa-docs |
| `public/.gitbook/assets/` | Images, still served as static files. Not moved into R2 in v1. | - |
| `src/content/docs/**/*.md` | The old markdown. After cutover it is the **migration source only**; edits made here no longer reach the site. The Meet the Team source and its two old photos were removed on 2026-12-28: that page lives only in the CMS now, so a rebuild from zero (`--load-content`) does not create it. | - |

**Content model** (collection `docs`): `title`, `description`, `body` (Portable Text), `sidebar_label`,
`template` (`doc` or `splash`), `frontmatter_extra`, `legacy_source`, `migration_hash`. The slug is the full
page path (`education/self-help-guides/backups`; home is `index`), so every URL kept its old address.

**Secrets** (names only; values are Worker secrets, never in git, `wrangler.jsonc` or `astro.config.mjs`):

| Name | Where | Source |
|---|---|---|
| `CF_ACCESS_AUDIENCE` | Worker secret, prod and preview (different values) | AUD tag of that env's Access app |
| `EMDASH_ENCRYPTION_KEY` | Worker secret, prod and preview | `npx emdash secrets generate`. Only protects plugin settings of type secret, and v1 has none. Once a plugin stores one, keep a recovery copy outside Cloudflare. |
| `CLOUDFLARE_API_TOKEN` | operator shell or CI only | Scoped: D1 Edit + Workers Scripts Edit on the eTop account |
| `UNIVERSITY_E2E_EMDASH_TOKEN` | GitHub Actions secret (etopple/university) | EmDash API token "university-e2e (editor E2E, GitHub Actions)" (scopes: Content Read, Content Write, Admin; expires 2027-10-03), created 2026-10-02 in the preview admin under BJ's account. Reaches the test as `EMDASH_TOKEN`. Revoke under *Settings > API Tokens*. |
| `UNIVERSITY_E2E_ACCESS_CLIENT_ID` / `UNIVERSITY_E2E_ACCESS_CLIENT_SECRET` | GitHub Actions secrets (etopple/university) | Access service token `university-e2e` (`b07a8b64-e2dc-4665-99e0-40b13f61d48e`), preview app only, expires 2027-10-03. Reaches the test as `E2E_CF_ACCESS_CLIENT_ID/SECRET`. |

## Deploy

```bash
bash scripts/infra/deploy.sh production                  # THE NORMAL WAY TO SHIP A CODE CHANGE (= --code-only); type 'production'
bash scripts/infra/deploy.sh preview                     # same, to the preview
bash scripts/infra/deploy.sh production --migrate        # only when an EmDash upgrade brings new core migrations; needs CLOUDFLARE_API_TOKEN (D1 Edit); 1.1.0 to 1.8.0: docs/INFRA.md > EmDash upgrade
bash scripts/infra/deploy.sh production --load-content   # ONCE, at cutover (production D1 is empty); lead only, under a Change issue
bash scripts/infra/deploy.sh preview --load-content      # EMPTY or throwaway preview D1 only: schema + migrations + all pages + menu + search; resets seed pages
```

- **Preview deploys itself.** A merge to `starlight` runs `.github/workflows/deploy-preview.yml` = `deploy.sh preview --code-only`
  in GitHub Actions (#57). Do not deploy preview by hand for a code change. Production is still the command above.
- **The env is picked at build time.** `@astrojs/cloudflare` writes a flattened `dist/server/wrangler.json` for
  `CLOUDFLARE_ENV`, and `wrangler deploy` follows it, so deploy takes no `--env`. The script sets `CLOUDFLARE_ENV` and checks the
  built Worker name. Commands that read `wrangler.jsonc` directly (`d1 execute`, `secret put`) need `--config wrangler.jsonc --env preview`.
- **Code-only is the default, and it refuses when it should not ship.** It compares the build's EmDash migration set
  (`.emdash/migrations.json`) with the `_emdash_migrations` rows in that D1, and the build's EmDash version with the
  `emdash=<version>` message on the currently deployed Worker version (every deploy writes one). Any difference prints
  `REFUSED` and points to `--migrate`. It touches no data, so editors' work is safe. Uses the wrangler login; no API token.
- **`wrangler deploy` never runs D1 migrations.** `--load-content` runs `scripts/emdash/out/d1-load.sql` (from `d1-sql.mjs`).
  It **overwrites pages with the seed**, so use it only on an empty D1: the preview before cutover, production once at cutover.
  Never again after editors start working. `--migrate` runs `emdash migrate`, which ignores the
  wrangler login and needs `CLOUDFLARE_API_TOKEN`. In CI, pass the reviewed fingerprint as `EMDASH_TARGET_FINGERPRINT`.
- Content-model changes (collections and fields) are a separate step. See EmDash's "Evolving a Deployed Site".
- Any binding added later (`CACHE`, `LOADER`) must be repeated under `env.preview`: bindings are not inherited. The adapter adds `IMAGES` and `ASSETS` itself.

**Confirm it worked:**

1. `GET <url>/` returns 200 with no login.
2. `GET <url>/_emdash/admin` with no login returns **302 to `etoptech.cloudflareaccess.com`**. A 200 here means Access is off: stop.
   `GET <url>/_emdash/api/content/docs` with no login is also a 302 to Access: Access covers the API too. A 401 from EmDash does not count.
   `deploy.sh` runs these checks and prints `VERIFY OK` or `VERIFY FAILED`. On production it checks workers.dev and both real
   hostnames, four guide pages and the media path on each (issues #32, #33). It runs `npm test` and `step-hints.mjs --check` before the build.
3. Every sidebar page link resolves (`deploy.sh` checks it); after `--migrate`, `npx emdash migrate --check …` exits 0.
4. `npx wrangler tail [--env preview]` shows the cron line `"* * * * *" … Ok` once a minute.
5. Preview only, before cutover, all from `tests/e2e/` and `scripts/emdash/`:
   - `node parity.mjs --candidate <preview>`: every URL, title and main text matches the live site. Accepted differences
     are listed in `parity.mjs` (`ACCEPTED`): `/404` (Pages answered 200, a soft 404; the Worker answers 404) and `/e2e-test-page`
     (the E2E's unlisted test page; `noindex`, not in the sitemap). The gate also decodes Cloudflare email obfuscation, treats
     `/a` and `/a/` as one page, and counts absolute links to university.etop.tech as same-site.
   - `node visual-diff.mjs --candidate <preview>` (in `tests/e2e/`): home plus 5 docs, light and dark. Fails over 0.5% of all pixels,
     2% in any 200px band, or an 8px height change.
   - GitHub Actions **editor-e2e** (`gh workflow run editor-e2e -R etopple/university`, manual only): edit, publish and render
     end to end on the preview, then the visual diff. The secrets exist only in GitHub, so this is where it runs. GitHub only
     offers a manual workflow only once the file is on the repo's **default branch, `website`** (the old GitBook branch; Pages builds `starlight`).
     Until the workflow reaches `website`, it can't be run.

## Rebuild from zero

Node 22.23.4+ or 24 (Astro 7.5 requirement; EmDash 1.8 wants 22.16+, wrangler 4.177 wants 22.19+).

```bash
export CLOUDFLARE_ACCOUNT_ID=44c7bfb7295ae9cd6050e09af901a4de
npx wrangler d1 create university-emdash-db --location wnam            # put the new UUID in wrangler.jsonc
npx wrangler d1 create university-emdash-db-preview --location wnam
npx wrangler r2 bucket create university-emdash-media
npx wrangler r2 bucket create university-emdash-media-preview
npx wrangler kv namespace create university-emdash-session             # put the new id in wrangler.jsonc
npx wrangler kv namespace create university-emdash-session-preview
# Access: create the two apps under "Access" below; copy each AUD tag
npm ci && (cd scripts/emdash && npm ci && node build-seed.mjs)
# --config wrangler.jsonc on every secret put: after a build, wrangler otherwise follows dist/ and can hit the wrong Worker
npx wrangler secret put CF_ACCESS_AUDIENCE --config wrangler.jsonc                  # prod AUD
npx wrangler secret put CF_ACCESS_AUDIENCE --config wrangler.jsonc --env preview    # preview AUD
npx emdash secrets generate        # copy the emdash_enc_v1_... line, paste it at the next prompt
npx wrangler secret put EMDASH_ENCRYPTION_KEY --config wrangler.jsonc
npx wrangler secret put EMDASH_ENCRYPTION_KEY --config wrangler.jsonc --env preview # a different generated key
npx emdash seed --on-conflict update && node scripts/emdash/d1-sql.mjs   # seeded SQLite -> scripts/emdash/out/d1-load.sql
bash scripts/infra/deploy.sh preview --load-content                      # NEW, empty D1 only: loads every page, menu and search index
# First admin: a named eTop person opens <preview>/_emdash/admin first; in the setup wizard choose "Empty site"
# The wizard re-applies the seed's menu and, with "Empty site", stores every sidebar page link with no page (#25). Re-point them:
#   npx wrangler d1 execute DB --config wrangler.jsonc [--env preview] --remote --json --command "SELECT * FROM _emdash_menu_items" > items.json
#   node scripts/emdash/relink-menu.mjs --items items.json   # review out/relink-menu-check.sql, then run out/relink-menu.sql with --remote --file
#   then deploy.sh's VERIFY sidebar check must pass
(cd scripts/emdash && node parity.mjs --candidate <preview>)             # must exit 0
```

**Content is the part you cannot rebuild from git** once editors start working in the CMS. The markdown in
`src/content/docs/` is frozen at the migration. After cutover, the D1 database is the only copy of
edited pages. Cloudflare D1 Time Travel restores any minute in the last 30 days on Workers Paid (7 on Free)
(`npx wrangler d1 time-travel restore university-emdash-db --timestamp <ISO>`). Anything older needs an
export (`npx wrangler d1 export university-emdash-db --remote --output university.sql`). Scheduling that
export is open (see Known traps).

## Access

- **Editors** sign in at `<site>/_emdash/admin` through **Cloudflare Access**:
  - Team `etoptech.cloudflareaccess.com`, Entra IdP `4d4216f7-e1e2-4a13-a848-5d94920ae2bc`.
  - Policy: allow `email_domain = etoptechnology.com`, require the Entra login method. Session 12h.
  - EmDash re-checks the Access JWT on every `/_emdash` request.
  - First login auto-creates the EmDash user as **Editor** (role 40: edit and publish any page). This is `defaultRole: 40` in `astro.config.mjs`.
  - An Admin can raise or lower a user's role under *Users* in the admin. BJ is Admin (first identity through Access on the preview).
- **Two Access apps, one per env**, so a preview credential cannot open production:
  - *University EmDash admin (staff)* `39ca3545-7a40-4047-85c2-ab42a4b817d9`: `university.etop.tech/_emdash[/*]` + `www.university.etop.tech/_emdash[/*]` + `university-emdash.williampote.workers.dev/_emdash[/*]`
  - *University EmDash admin PREVIEW (staff)* `ad705bef-5c98-49aa-80cc-e40fe3bd0d2b`: `university-emdash-preview.williampote.workers.dev/_emdash[/*]`
  - Each app lists both `/_emdash` and `/_emdash/*`. Covering only `/_emdash/admin` breaks the API.
  - Created 2026-10-02 (BJ approved). Checked live: `/_emdash`, `/_emdash/admin` and `/_emdash/api/...` all 302 to Access, and `/` stays 200.
  - Each app's AUD tag goes into that env's `CF_ACCESS_AUDIENCE` Worker secret. Read it from the app in Zero Trust.
- **Automation** (E2E, `apply.mjs`): Access service token `university-e2e` under the policy "E2E service token (preview only)"
  (Service Auth) on the **preview app only**, created 2026-10-02, expires 2027-10-03. Plus an admin-scope EmDash API token.
  EmDash checks the `Authorization: Bearer` header before Access, in every mode. First passing editor E2E on the preview: GitHub Actions run 37103172076 (2026-10-03). Its editor step passed; its visual-diff step failed on
  the pre-fix theme, so that run as a whole is red.
- **Cloudflare account**: eTop Technology account admins (BJ). Grant through Cloudflare *Manage Account > Members*.
- **GitHub** `etopple/university` is a **public** repo: never commit a secret, and CI artifacts are downloadable by anyone signed in to GitHub.
  Default branch `website` (old GitBook); Cloudflare Pages builds `starlight`. EmDash work merges into `emdash/integration`.
  Production cutover belongs to the lead and needs a Change issue.

## Known traps

- **2026-10-02** EmDash needs `output: "server"`, so it cannot run on the existing Pages project. It is a new
  Worker, and the cutover moves the custom domain from Pages to the Worker.
- **2026-10-02** `wrangler deploy` does not migrate D1. Use `scripts/infra/deploy.sh`, which does. A new table
  without its migration returns 500s.
- **2026-10-02** An Access path of `/_emdash` matches only that exact path. `/_emdash/admin` was reachable without a
  login until `/_emdash/*` was added. List both.
- **2026-10-02** The first identity through Access becomes EmDash **Admin**, and the setup wizard opens for it. On the preview that
  was BJ (via Entra SSO), and the wizard got **"Empty site"**: the content was already loaded by `deploy.sh --load-content`, and
  both wizard options seed with `onConflict: skip`, but "Empty site" writes no content at all. Do the same at production cutover.
- **2026-10-04** ...but the wizard ALSO re-applies the seed's menus: it deletes the `docs-sidebar` items and recreates them, resolving
  each page link only against content applied in that same run. With "Empty site" that is none, so all 119 page links were stored
  with `reference_id` NULL and rendered as `/#` (prod, 04:56:45Z, 13 s after the first admin was created; found at the #23 deploy,
  issue #25). Run `scripts/emdash/relink-menu.mjs` right after the wizard; `deploy.sh`'s VERIFY sidebar check catches it.
  Never let the E2E service token be the first identity.
- **2026-10-02** `preview_urls: false` in both envs. Cloudflare's per-version preview hostnames would sit outside
  the Access app and expose the admin.
- **2026-10-02** The Access policy that requires the Entra login method rejects service tokens. Automation needs
  its own *Service Auth* policy, on the preview app only.
- **2026-10-02** EmDash's `dev-bypass` sign-in exists only under `astro dev`. It returns 403 on any deployed Worker.
  That is why the E2E uses a service token + API token against the preview.
- **2026-10-02** Editing `src/content/docs/*.md` after cutover changes nothing on the site. Re-running
  `apply.mjs --overwrite` after cutover would **overwrite editors' work**. `apply.mjs` refuses production hosts unless `--production` (or `--dry-run`) is passed, and refuses `--overwrite` there at all times (issue #31). It also refuses to touch pages edited in
  the CMS unless you pass `--overwrite`.
- **2026-10-02** 34 internal links already 404 on the live site (old GitBook `.md` links). They are listed in
  `scripts/emdash/out/parity-report.md` and do not block cutover.
- **2026-10-02** Node: EmDash 1.1 wanted `^22.22.2 || ^24.15 || >=26`. Since 2026-12-28 (Astro 7.5) the minimum is 22.23.4.
- **2026-10-02** `emdash seed` gives pages **fresh IDs on every run**, so menu items loaded with old IDs point at nothing
  and the sidebar silently loses its page links. `d1-sql.mjs` re-points menu links by slug. Found by the visual diff, not by parity.
- **2026-10-02** Code blocks render as a plain `<pre>`, with no syntax colouring or copy button: Shiki needs runtime
  WebAssembly compilation, which Workers block. One block on the whole site is affected. This was accepted.
- **2026-10-02** Starlight's markdown engine (satteri) is stubbed in the Worker (`src/stubs/satteri.mjs`). Anything that tries to
  compile markdown at request time throws. Pages are Portable Text, so nothing should.
- **2026-10-02** "Last updated" shows the **migration date** until someone edits a page: git dates were not carried over.
- **2026-10-02** Search is `/api/search` (public, published pages only). Don't point it at `/_emdash/api/search`, which is behind Access.
- **2026-10-02** Body text wraps a few pixels differently from the old site (Starlight 0.30 to 0.42 font metrics). Accepted by the lead.
- **Open (blocks editor images)**: images uploaded in the editor are served from `/_emdash/api/media/file/*`, which Access
  covers, so visitors get a 302 to the login page instead of the picture. It needs an Access **Bypass (Everyone)** app for that path
  (designed in infra's notes, waiting on BJ). Check: anonymous `GET /_emdash/api/media/file/does-not-exist` returns EmDash's 404, not 302.
  Until then, the staff how-to tells editors to ask BJ before adding pictures.
- **2026-10-04** The EmDash editor writes its list's start number and a shared `listId` on **every** item of a numbered list it saves.
  The theme counts `listStart` only on a list's first item; reading it on every item split 23 saved pages (found by a real-editor round-trip, `tests/e2e/roundtrip.mjs`).
- **2026-10-04** Note boxes and collapsible sections loaded before 2026-10-04 are the old single locked block. They still render, but
  their text can only be changed after `scripts/emdash/flatten-boxes.mjs --apply` rewrites them as start/end markers (dry run by default; refuses production without `--production`).
- **2026-10-04** `astro dev` fails with "Tsconfig not found astro/tsconfigs/strict" in a git worktree under `.claude/worktrees/` of a checkout
  that has no `node_modules`: Vite picks up the outer checkout's `tsconfig.json`. Run the dev server from a copy outside the checkout.
- **2026-12-28** (issue #68) In Access mode EmDash 1.1 calls `session.set("user")` on **every** `/_emdash` request, and Astro saves
  the session after each one. Requests that share a session wrote the same KV key in parallel; KV allows about one write per second per key,
  so a burst of reads got `KV PUT failed: 429` and Astro answered 500. `src/lib/session-guard.ts` (session driver in `astro.config.mjs`,
  fetch wrapper in `src/worker.ts`) skips a save whose value did not change, and keeps a failed save from breaking a read. A failed save on a
  write method or on `/_emdash/api/auth*` / `/_emdash/api/setup*` (sign-in, sign-out) still answers 503. Since EmDash 1.4 (#4157, in 1.8 here)
  EmDash saves the session only when the signed-in user changes, so the burst no longer happens; Astro 7.5 still turns a failed save into a 500,
  so the guard stays for the saves that remain (first sign-in, a KV outage). Check: `scripts/infra/session-burst.browser.js` in a signed-in admin tab.
- **2026-12-28** EmDash 1.7+ adds the fixed admin path `/_emdash/visual-editing/comments`. Starlight's build-time sitemap lists it and writes static
  `sitemap-index.xml` and `sitemap-0.xml` into `dist/client`. The assets layer serves those before the Worker, so the sitemap named one admin URL
  and no page. `astro.config.mjs` now lists `@astrojs/sitemap` with a filter that keeps no URL, and `deploy.sh` refuses a build that ships a static
  sitemap or `robots.txt`. Check: `ls dist/client` after `npm run build` shows no `.xml` file.
- **2026-12-28** The EmDash 1.8 editor shows no *Saved* button and hides *Save* while a page has a draft (autosave; Ctrl+S saves). The editor E2E and
  `roundtrip.mjs` wait for the `PUT /_emdash/api/content/docs/<id>` request instead.
- **Open**: no scheduled D1 export beyond Time Travel's window.
