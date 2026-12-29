"""Apply the batch 2 draft to the preview: page edits, menu labels, takedowns.

  apply --draft DIR --log LOG.jsonl (--pages /a/,/b/ | --all) [--dry-run] [--offline EXPORT_DIR]

--dry-run reads the site and writes the plan to the log, changes nothing.
--offline EXPORT_DIR plans against an export instead of the site (no browser, no requests).
Each page is written once (PUT pinned to the revision that was read) and then
published pinned to the revision that the PUT returned. Every change and every
skip goes to the log with its reason.
"""
import json
import os
import time

from plan import load_draft, menu_plan, path_of, plan_page

MENU = "docs-sidebar"


class OfflineSite:
    origin = "offline"

    def __init__(self, d):
        man = json.load(open(os.path.join(d, "manifest.json"), encoding="utf-8"))
        self.docs = {}
        for e in man["docs"]:
            full = json.load(open(os.path.join(d, e["file"]), encoding="utf-8"))
            self.docs[e["id"]] = full
        menus = json.load(open(os.path.join(d, "menus.json"), encoding="utf-8"))
        self._menu = next(m["menu"] for m in menus if m["summary"]["name"] == MENU)
        self._redirects = json.load(open(os.path.join(d, "redirects.json"), encoding="utf-8"))

    def list_docs(self):
        return [f["item"] for f in self.docs.values()], len(self.docs)

    def get_doc(self, id_):
        return self.docs[id_]

    def menu(self, name=MENU):
        return self._menu

    def redirects(self):
        return self._redirects

    def call(self, *a, **k):
        raise RuntimeError("offline: no writes")


def apply_draft(cms, a, log=print):
    draft = load_draft(a["draft"])
    offline = bool(a.get("offline"))
    if offline:
        cms = OfflineSite(a["offline"])
    dry = a["dry_run"] or offline
    if not a.get("log"):
        raise SystemExit("--log is required")
    if not a.get("pages") and not a.get("all"):
        raise SystemExit("give --pages /path/,/path/ or --all")

    def write(**r):
        r["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        r["dry_run"] = dry
        with open(a["log"], "a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    listing, _ = cms.list_docs()
    by_slug = {it["slug"]: it for it in listing}
    ref_to_slug = {it.get("translationGroup"): it["slug"] for it in listing}
    all_paths = set(draft["titles"]["pages"]) | {p for p in draft["edits"] if not p.startswith("_")} | set(draft["alt"]) | set(draft["retire"])
    if a.get("all"):
        only = None
        done = {p.strip() if p.strip().endswith("/") else p.strip() + "/" for p in (a.get("skip_pages") or "").split(",") if p.strip()}
        paths = sorted(all_paths - done)
    else:
        only = {p.strip() if p.strip().endswith("/") else p.strip() + "/" for p in a["pages"].split(",") if p.strip()}
        paths = sorted(only)
    log(f"{'DRY RUN ' if dry else ''}apply draft {a['draft']} to {cms.origin}: {len(paths)} page(s)")
    write(op="run_start", site=cms.origin, draft=a["draft"], pages=paths if only else "all")

    tally = {"pages_written": 0, "pages_unchanged": 0, "applied": 0, "skipped": 0, "unchanged": 0, "failed": 0}
    skipped = []
    for path in paths:
        slug = "index" if path == "/" else path.strip("/")
        it = by_slug.get(slug)
        if it is None:
            write(op="page", path=path, status="skipped", reason="no such page on the site")
            skipped.append((path, "page", "no such page on the site"))
            tally["skipped"] += 1
            continue
        full = cms.get_doc(it["id"])
        item, rev = full["item"], full.get("_rev")
        if item.get("draftRevisionId"):
            write(op="page", path=path, status="skipped", reason="page has unpublished draft changes")
            skipped.append((path, "page", "page has unpublished draft changes"))
            tally["skipped"] += 1
            continue
        new_data, recs = plan_page(slug, item["data"], draft)
        for r in recs:
            write(op="change", path=path, **r)
            if r["status"] in ("applied",):
                tally["applied"] += 1
            elif r["status"] == "skipped":
                tally["skipped"] += 1
                skipped.append((path, r["kind"], r.get("reason")))
            elif r["status"] == "unchanged":
                tally["unchanged"] += 1
            elif r["status"] in ("failed", "blocked"):
                tally[r["status"] if r["status"] == "failed" else "skipped"] += 1
                skipped.append((path, r["kind"], f"{r['status'].upper()}: {r.get('reason')}"))
        if new_data == item["data"]:
            tally["pages_unchanged"] += 1
            continue
        if dry:
            tally["pages_written"] += 1
            continue
        try:
            w = cms.call("PUT", f"/content/docs/{item['id']}", {"data": new_data, "_rev": rev})
            new_rev = w.get("_rev") if isinstance(w, dict) else None
            if not new_rev:
                raise RuntimeError("the save returned no _rev; page left as a draft")
            cms.call("POST", f"/content/docs/{item['id']}/publish", {"_rev": new_rev})
            write(op="page_written", path=path, id=item["id"], rev_before=rev, rev_after=new_rev)
            tally["pages_written"] += 1
            log(f"wrote {path}: {sum(1 for r in recs if r['status'] == 'applied')} change(s)")
        except Exception as e:
            tally["failed"] += 1
            write(op="page_failed", path=path, error=str(e))
            log(f"FAILED {path}: {e}")

    # menu labels and removals
    menu = cms.menu(MENU)
    actions = menu_plan(menu["items"], ref_to_slug, draft, only_paths=only)
    for act in actions:
        if act["status"] == "unchanged":
            write(op="menu", action=act["op"], **{k: v for k, v in act.items() if k != "op"})
            tally["unchanged"] += 1
            continue
        if act["status"] in ("skipped", "failed", "blocked"):
            write(op="menu", action=act["op"], **{k: v for k, v in act.items() if k != "op"})
            skipped.append((act["entry"], "menu", act["reason"] if act["status"] == "skipped" else f"{act['status'].upper()}: {act['reason']}"))
            tally["failed" if act["status"] == "failed" else "skipped"] += 1
            continue
        try:
            if not dry:
                if act["op"] == "label":
                    cms.call("PUT", f"/menus/{MENU}/items/{act['id']}", {"label": act["new"]})
                elif act["op"] in ("move", "order"):
                    cms.call("PUT", f"/menus/{MENU}/items/{act['id']}", {"parentId": act["parentId"], "sortOrder": act["sortOrder"]})
                elif act["op"] == "delete":
                    cms.call("DELETE", f"/menus/{MENU}/items/{act['id']}")
            act["status"] = "applied"
            tally["applied"] += 1
        except Exception as e:
            act["status"], act["error"] = "failed", str(e)
            tally["failed"] += 1
        write(op="menu", action=act["op"], **{k: v for k, v in act.items() if k != "op"})

    # takedowns: redirect, then unpublish (the menu entry went above)
    have = {r["source"].rstrip("/"): r for r in cms.redirects()}
    for path, t in sorted(draft["retire"].items()):
        if only is not None and path not in only:
            continue
        src, dst = path.rstrip("/"), t["redirect_to"]
        dslug = "index" if dst == "/" else dst.strip("/")
        if dslug not in by_slug:
            write(op="redirect", source=src, status="skipped", reason=f"target {dst} is not a page on the site")
            skipped.append((path, "redirect", f"target {dst} missing"))
            tally["skipped"] += 1
            continue
        try:
            if src in have:
                h = have[src]
                ok = h.get("destination") == dst and h.get("enabled", True) and int(h.get("type") or 301) == 301
                st = "unchanged" if ok else "skipped"
                write(op="redirect", source=src, destination=dst, status=st, existing=h)
                if not ok:
                    # Never take a page down unless an enabled 301 to the reviewed target is in place.
                    skipped.append((path, "redirect", "a different or disabled redirect exists; page left published"))
                    write(op="unpublish", path=path, status="skipped", reason="redirect is not the reviewed enabled 301")
                    tally["skipped"] += 1
                    continue
            else:
                if not dry:
                    cms.call("POST", "/redirects", {"source": src, "destination": dst, "type": 301, "enabled": True})
                write(op="redirect", source=src, destination=dst, type=301, status="applied")
                tally["applied"] += 1
            it = by_slug.get(path.strip("/"))
            if it is None:
                write(op="unpublish", path=path, status="skipped", reason="no such page")
                continue
            if it.get("status") != "published":
                write(op="unpublish", path=path, status="unchanged", reason=f"status is {it.get('status')}")
                continue
            if not dry:
                cms.call("POST", f"/content/docs/{it['id']}/unpublish", {})
            write(op="unpublish", path=path, id=it["id"], status="applied", why=t["why"])
            tally["applied"] += 1
        except Exception as e:
            tally["failed"] += 1
            write(op="takedown_failed", path=path, error=str(e))
            log(f"FAILED takedown {path}: {e}")

    write(op="run_end", tally=tally)
    log(json.dumps(tally))
    for s in skipped:
        log(f"  skipped {s[0]} [{s[1]}]: {s[2]}")
    return 1 if tally["failed"] else 0
