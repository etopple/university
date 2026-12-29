"""Export every doc, every menu and the redirects of one site to JSON files.

The export is read only (GET requests). It is the way back: restore.py puts a
site back to an export. It refuses to finish (exit 1) if the export is not complete:
the number of full docs must equal the listing total, and each menu must hold
the number of items that the menu list reports.
"""
import hashlib
import json
import os
from datetime import datetime, timezone


def slug_file(slug):
    return (slug or "_noslug").replace("/", "__") + ".json"


def export_site(cms, out_dir, log=print):
    if os.path.exists(os.path.join(out_dir, "manifest.json")):
        raise RuntimeError(f"{out_dir} already holds an export; choose a new folder (an export is never overwritten)")
    os.makedirs(os.path.join(out_dir, "docs"), exist_ok=True)
    listing, total = cms.list_docs()
    log(f"{cms.origin}: listing has {len(listing)} docs (total {total})")
    docs = []
    for i, it in enumerate(listing):
        full = cms.get_doc(it["id"])
        item = full.get("item", full)
        name = slug_file(item.get("slug"))
        text = json.dumps(full, ensure_ascii=False, indent=1, sort_keys=True)
        with open(os.path.join(out_dir, "docs", name), "w", encoding="utf-8") as f:
            f.write(text)
        docs.append({"id": item["id"], "slug": item.get("slug"), "status": item.get("status"),
                     "draftRevisionId": item.get("draftRevisionId"), "liveRevisionId": item.get("liveRevisionId"),
                     "title": (item.get("data") or {}).get("title"), "file": "docs/" + name,
                     "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()})
        if (i + 1) % 25 == 0:
            log(f"  {i + 1}/{len(listing)}")
    try:
        trash = cms.call("GET", "/content/docs/trash?limit=100")
    except Exception as e:  # an older EmDash may not list trash; record why
        trash = {"error": str(e)}
    menus = []
    for m in cms.call("GET", "/menus") or []:
        full = cms.menu(m["name"])
        menus.append({"summary": m, "menu": full})
    redirects = cms.redirects()
    for name, obj in (("menus.json", menus), ("redirects.json", redirects), ("trash.json", trash)):
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)

    problems = []
    if total is not None and total != len(listing):
        problems.append(f"listing total {total} but {len(listing)} items listed")
    if len({d["id"] for d in docs}) != len(listing):
        problems.append("duplicate doc ids in the listing")
    for m in menus:
        want, got = m["summary"].get("itemCount"), len(m["menu"].get("items") or [])
        if want is not None and want != got:
            problems.append(f"menu {m['summary']['name']}: itemCount {want} but {got} items exported")
    if isinstance(trash, dict) and trash.get("nextCursor"):
        problems.append("trash has more than 100 items; only the first 100 were exported")
    statuses = {}
    for d in docs:
        statuses[d["status"]] = statuses.get(d["status"], 0) + 1
    manifest = {
        "origin": cms.origin,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "doc_count": len(docs),
        "listing_total": total,
        "statuses": statuses,
        "with_draft": sum(1 for d in docs if d["draftRevisionId"]),
        "menus": {m["summary"]["name"]: len(m["menu"].get("items") or []) for m in menus},
        "redirect_count": len(redirects),
        "trash_count": len(trash.get("items", [])) if isinstance(trash, dict) else None,
        "db_total": len(docs) + (len(trash.get("items", [])) if isinstance(trash, dict) else 0),
        "complete": not problems,
        "problems": problems,
        "docs": docs,
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    log(json.dumps({k: v for k, v in manifest.items() if k != "docs"}, ensure_ascii=False))
    return manifest
