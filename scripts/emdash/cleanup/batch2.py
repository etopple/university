"""University cleanup batch 2: export, sync, apply, undo and check.

Run with browser-harness in a browser that is signed in to the site's /_emdash/admin:

  browser-harness -f batch2.py export  --site live|preview --out DIR
  browser-harness -f batch2.py restore --from EXPORT_DIR [--dry-run] [--pages a,b]   # make the preview equal an export
  browser-harness -f batch2.py apply   --draft DRAFT_DIR --log LOG.jsonl [--pages a,b | --all] [--dry-run]
  browser-harness -f batch2.py undo    --from EXPORT_DIR --log LOG.jsonl [--dry-run]

Writes go to the preview only. A production write is refused unless --production is
given (reserved for a later, approved run). See README.md in this folder.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "-f" else __file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import hostgate  # noqa: E402
from cms import Cms  # noqa: E402


def parse(argv):
    a = {"cmd": argv[0] if argv else "", "dry_run": False, "production": False, "all": False}
    i = 1
    while i < len(argv):
        k = argv[i]
        if k in ("--dry-run", "--production", "--all", "--with-menu", "--no-menu", "--structural"):
            a[k[2:].replace("-", "_")] = True
        elif k.startswith("--"):
            a[k[2:].replace("-", "_")] = argv[i + 1]
            i += 1
        else:
            raise SystemExit(f"unknown argument {k}")
        i += 1
    return a


def bh_helpers():
    g = globals()
    return {k: g[k] for k in ("js", "list_tabs", "switch_tab", "new_tab", "wait_for_load")}


def main(argv):
    a = parse(argv)
    target = hostgate.HOSTS.get(a.get("site", "preview"), a.get("site"))
    if a["cmd"] == "export":
        from export import export_site
        cms = Cms(bh_helpers(), target)
        m = export_site(cms, a["out"])
        return 0 if m["complete"] else 1
    if a["cmd"] in ("restore", "undo"):
        from restore import restore
        cms = Cms(bh_helpers(), target, allow_production=a["production"])
        return restore(cms, a)
    if a["cmd"] == "apply":
        from apply_draft import apply_draft
        cms = None if a.get("offline") else Cms(bh_helpers(), target, allow_production=a["production"])
        return apply_draft(cms, a)
    raise SystemExit(__doc__)


if __name__ == "__main__" or "browser-harness" in sys.argv[0] or (len(sys.argv) > 1 and sys.argv[1] == "-f"):
    rc = main(sys.argv[3:] if len(sys.argv) > 1 and sys.argv[1] == "-f" else sys.argv[1:])
    if rc:
        raise SystemExit(rc)
