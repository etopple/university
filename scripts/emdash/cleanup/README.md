# University cleanup batch 2 tool

This tool applies a reviewed draft of page edits to the EmDash CMS. It writes only to the
preview site unless you give `--production`, and production support stays off until BJ
approves the live step.

## Safety
- `hostgate.py` refuses every write to a host other than preview. Production needs
  `--production`. Other hosts are always refused. `test_cleanup.py` tests this.
- All requests go one at a time through a signed-in admin tab in the fleet Chrome
  (`browser-harness -f`). The tool holds no token.
- Before it changes a text, the tool checks that the stored text is the expected old text.
  If the text does not match or matches in more than one place, the tool skips it and logs it.
- Additions (`Add callout`, `Add link` items in edits.json, and `menu-order.json`) are marked
  unchanged when the new content is already there. If the expected paragraph, link or menu entry
  is missing or found more than once, the item fails and the tool writes nothing to that page
  (or to the menu).
- The tool never deletes a page. Takedowns add a 301 redirect, then unpublish the page.
- Backups and logs go outside git. Do not commit them: they hold page content.

## Commands
Run from this folder. Add `--dry-run` to see the changes first.

```
browser-harness -f batch2.py export --site preview --out <DIR>
browser-harness -f batch2.py apply --site preview --draft <DRAFT_DIR> --log <LOG> --pages a,b,c --dry-run
browser-harness -f batch2.py apply --site preview --draft <DRAFT_DIR> --log <LOG> --all --skip-pages a,b,c
browser-harness -f batch2.py undo --site preview --from <EXPORT_DIR> --log <LOG> --dry-run
python batch2.py apply --draft <DRAFT_DIR> --log <LOG> --all --dry-run --offline <EXPORT_DIR>
```

`undo` (same as `restore`) makes the docs, menu and redirects equal an export. It does not
delete pages that exist only on the target. It lists them.

## Regroup (merge pages, retire section intros, new menu)
`regroup.py` works offline. It reads an export and a draft (`regroup.json`) and writes a
TARGET folder in the export format. The target holds the merged page bodies, the new
titles, the pages that go (unpublished, never deleted), one 301 for each page that goes,
the re-pointed old redirects and the new menu. Nothing goes to a site until you run
restore with the target.

```
python regroup.py build --from <EXPORT_DIR> --draft <regroup.json> --out <TARGET_DIR> --report <REPORT.json>
browser-harness -f batch2.py restore --site preview --from <TARGET_DIR> --log <LOG> --dry-run
browser-harness -f batch2.py restore --site preview --from <TARGET_DIR> --log <LOG> --pages host,merged-a,merged-b
browser-harness -f batch2.py restore --site preview --from <TARGET_DIR> --log <LOG>
browser-harness -f batch2.py undo --site preview --from <EXPORT_DIR> --log <LOG>
```

The build stops and writes nothing when the export does not match the draft:
- a page or a block is missing;
- a block to drop has other text;
- a source block is neither placed nor dropped;
- a link would point to a redirect or to an unpublished page;
- a `#section` link has no heading with that id;
- a redirect does not end on a published page or topic page in one hop;
- a menu entry points to a page that is not published.

The report lists each dropped block with its reason, each added list or box, each changed
link and each new title.

Restore order:
1. Restore creates and updates the redirects first.
2. It reads the redirects back from the site.
3. It unpublishes a page only when the site has that page's redirect to the planned
   destination.
4. It deletes redirects that the export does not have last.

With `--pages`, restore changes only those pages and the redirects from them. It does not
change the menu.

## Checks
- `snapshot.py` reads the public pages (GET only) and stores the main content of each page.
- `explain.py` compares two snapshots and links each difference to a log record. It exits
  with 1 when a difference has no record.
- `python -m unittest test_cleanup test_regroup` runs the host gate, text engine, regroup
  and restore order tests.

## Redirect lock row
EmDash redirect writes need row `id = 1` in `_emdash_redirect_write_lock`. If the row is
missing, every redirect write returns `REDIRECT_BUSY`. `d1-sql.mjs` now adds the row when it
loads a dump. A database that is already loaded needs the row once:

```
INSERT INTO _emdash_redirect_write_lock (id, token, expires_at, generation)
VALUES (1, '', 0, 0) ON CONFLICT (id) DO NOTHING;
```
