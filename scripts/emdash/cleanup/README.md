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

## Checks
- `snapshot.py` reads the public pages (GET only) and stores the main content of each page.
- `explain.py` compares two snapshots and links each difference to a log record. It exits
  with 1 when a difference has no record.
- `python -m unittest test_cleanup` runs the host gate and text engine tests.

## Redirect lock row
EmDash redirect writes need row `id = 1` in `_emdash_redirect_write_lock`. If the row is
missing, every redirect write returns `REDIRECT_BUSY`. `d1-sql.mjs` now adds the row when it
loads a dump. A database that is already loaded needs the row once:

```
INSERT INTO _emdash_redirect_write_lock (id, token, expires_at, generation)
VALUES (1, '', 0, 0) ON CONFLICT (id) DO NOTHING;
```
