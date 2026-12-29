"""Make the target site's docs, menu and redirects equal an export (export.py).

Used two ways:
  - sync:  restore --from <export of LIVE>     brings the preview up to the live content
  - undo:  restore --from <export of PREVIEW>  puts the preview back to that export

What it changes, and only when it differs from the export:
  - doc data (title, body, every data field), SEO fields, and published/unpublished state;
  - docs in the export that the target lacks are created (same slug) and published if published there;
  - the menu "docs-sidebar" is rebuilt when its tree differs (page links re-pointed by slug);
  - redirects are created, updated or deleted so the list equals the export.
What it never does: delete a doc, touch users, settings, sessions, API tokens, Access,
or docs that exist only on the target (they are listed, not changed).
"""
import json
import os
import time

MENU = "docs-sidebar"


def load_export(d):
    man = json.load(open(os.path.join(d, "manifest.json"), encoding="utf-8"))
    if not man.get("complete"):
        raise RuntimeError(f"{d}: export is not complete ({man.get('problems')}); refusing to restore from it")
    docs = {}
    for e in man["docs"]:
        full = json.load(open(os.path.join(d, e["file"]), encoding="utf-8"))
        docs[e["slug"]] = full.get("item", full)
    menus = json.load(open(os.path.join(d, "menus.json"), encoding="utf-8"))
    menu = next((m["menu"] for m in menus if m["summary"]["name"] == MENU), None)
    redirects = json.load(open(os.path.join(d, "redirects.json"), encoding="utf-8"))
    return man, docs, menu, redirects


def norm_seo(seo):
    seo = seo or {}
    return {k: seo.get(k) for k in ("title", "description", "image", "canonical")} | {"noIndex": bool(seo.get("noIndex"))}


def menu_tree(items, ref_to_slug):
    """A comparable list for a menu: one tuple per item in tree order."""
    kids = {}
    for it in items:
        kids.setdefault(it.get("parentId"), []).append(it)
    out = []

    def walk(pid, path):
        for it in sorted(kids.get(pid, []), key=lambda x: (x.get("sortOrder") or 0, x["id"])):
            target = ref_to_slug.get(it.get("referenceId"), f"?{it.get('referenceId')}") if it.get("referenceId") else it.get("customUrl")
            out.append((path, it.get("label"), it.get("type"), target, it.get("cssClasses"), it.get("target"),
                        it.get("titleAttr"), it.get("sortOrder") or 0))
            walk(it["id"], path + (it.get("label"),))

    walk(None, ())
    return out


class Logger:
    def __init__(self, path):
        self.path = path

    def __call__(self, **rec):
        rec["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        if self.path:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def current_docs(cms):
    items, _ = cms.list_docs()
    return {it["slug"]: it for it in items}


def restore(cms, a, log=print):
    man, want_docs, want_menu, want_redirects = load_export(a["from"])
    dry = a["dry_run"]
    rec = Logger(a.get("log") if not dry else None)
    only = set(s.strip().strip("/") or "index" for s in a["pages"].split(",")) if a.get("pages") else None
    log(f"{'DRY RUN: ' if dry else ''}restore {cms.origin} from {a['from']} (export of {man['origin']}, {man['exported_at']})")
    have = current_docs(cms)
    tally = {"updated": 0, "created": 0, "published": 0, "unpublished": 0, "unchanged": 0, "target_only": 0, "failed": 0}
    # Redirects first (create and update only), so a page that the export has unpublished
    # already redirects when it goes. With --pages: only the redirects from those pages.
    only_src = {"/" + s for s in only} if only else None
    have_red = restore_redirects(cms, want_redirects, dry, rec, log, only_sources=only_src, delete=False)
    if not dry:
        # Trust what the site has now, not what was sent: a page is unpublished only when
        # its redirect is really there.
        have_red = {r["source"].rstrip("/"): r for r in cms.redirects()}
    else:
        have_red = {k.rstrip("/"): v for k, v in have_red.items()}
    want_red = {r["source"].rstrip("/"): r for r in want_redirects}

    for slug, want in sorted(want_docs.items()):
        if only and slug not in only:
            continue
        cur = have.get(slug)
        want_pub = want.get("status") == "published"
        try:
            if cur is None:
                log(f"create {slug} ({'publish' if want_pub else 'draft'})")
                tally["created"] += 1
                if dry:
                    continue
                body = {"slug": slug, "data": want["data"]}
                if any(v for k, v in norm_seo(want.get("seo")).items()):
                    body["seo"] = norm_seo(want.get("seo"))
                made = cms.call("POST", "/content/docs", body)
                item = made.get("item", made)
                rec(op="create", slug=slug, id=item["id"])
                if want_pub:
                    cms.call("POST", f"/content/docs/{item['id']}/publish", {"_rev": made.get("_rev")} if made.get("_rev") else {})
                    rec(op="publish", slug=slug, id=item["id"])
                    tally["published"] += 1
                continue
            full = cms.get_doc(cur["id"])
            item, rev = full["item"], full.get("_rev")
            if item.get("draftRevisionId"):
                log(f"  note {slug}: had an unsaved draft; the restore replaces it")
            data_same = item["data"] == want["data"] and not item.get("draftRevisionId")
            seo_same = norm_seo(item.get("seo")) == norm_seo(want.get("seo"))
            pub_same = (item.get("status") == "published") == want_pub
            if data_same and seo_same and pub_same:
                tally["unchanged"] += 1
                continue
            log(f"{'update' if not (data_same and seo_same) else 'state'} {slug}: data {'same' if data_same else 'differs'}, "
                f"seo {'same' if seo_same else 'differs'}, status {item.get('status')} -> {want.get('status')}")
            if dry:
                tally["updated" if not (data_same and seo_same) else "unchanged"] += 1
                continue
            if not (data_same and seo_same):
                body = {"data": want["data"], "_rev": rev}
                if not seo_same:
                    body["seo"] = norm_seo(want.get("seo"))
                w = cms.call("PUT", f"/content/docs/{item['id']}", body)
                rev = w.get("_rev", rev)
                rec(op="update", slug=slug, id=item["id"])
                tally["updated"] += 1
            if want_pub:
                cms.call("POST", f"/content/docs/{item['id']}/publish", {"_rev": rev} if rev else {})
                rec(op="publish", slug=slug, id=item["id"])
                tally["published"] += 1
            elif item.get("status") == "published":
                need = want_red.get("/" + slug)
                if need:
                    got = (have_red or {}).get("/" + slug)
                    if not got or not got.get("enabled", True) or got.get("destination") != need.get("destination"):
                        raise RuntimeError(f"not unpublished: the redirect /{slug} -> {need.get('destination')} is not in place")
                cms.call("POST", f"/content/docs/{item['id']}/unpublish", {})
                rec(op="unpublish", slug=slug, id=item["id"])
                tally["unpublished"] += 1
        except Exception as e:
            tally["failed"] += 1
            log(f"  FAILED {slug}: {e}")
            rec(op="failed", slug=slug, error=str(e))
    extra = sorted(set(have) - set(want_docs))
    tally["target_only"] = len(extra)
    if extra:
        log(f"only on {cms.origin}, left as they are: {', '.join(extra)}")

    if not only and not a.get("no_menu"):
        restore_menu(cms, want_docs, want_menu, dry, rec, log)
    if not only:
        restore_redirects(cms, want_redirects, dry, rec, log, upsert=False)
    log(json.dumps(tally))
    return 1 if tally["failed"] else 0


def restore_menu(cms, want_docs, want_menu, dry, rec, log):
    want_ref = {d["translationGroup"]: s for s, d in want_docs.items()}
    have_docs = current_docs(cms)
    have_ref = {d["translationGroup"]: s for s, d in have_docs.items() if d.get("translationGroup")}
    slug_to_have = {s: g for g, s in have_ref.items()}
    cur = cms.menu(MENU)
    want_sig, cur_sig = menu_tree(want_menu["items"], want_ref), menu_tree(cur["items"], have_ref)
    if want_sig == cur_sig:
        log(f"menu {MENU}: same ({len(cur_sig)} items)")
        return
    missing = [t for t in want_sig if t[3] and isinstance(t[3], str) and t[3].startswith("?")]
    if missing:
        raise RuntimeError(f"export menu has page links with no page in the export: {missing[:3]}")
    log(f"menu {MENU}: differs ({len(cur_sig)} items now, {len(want_sig)} wanted); rebuilding")
    if dry:
        a, b = set(cur_sig), set(want_sig)
        for t in [x for x in want_sig if x not in a][:40]:
            log(f"   + {' > '.join(filter(None, t[0]))} > {t[1]} [{t[3]}]")
        for t in [x for x in cur_sig if x not in b][:40]:
            log(f"   - {' > '.join(filter(None, t[0]))} > {t[1]} [{t[3]}]")
        return
    items = cur["items"]
    byid = {i["id"]: i for i in items}

    def depth(it):
        return 1 + depth(byid[it["parentId"]]) if it.get("parentId") in byid else 0

    rec(op="menu_rebuild_start", before=items)
    for it in sorted(items, key=depth, reverse=True):
        cms.call("DELETE", f"/menus/{MENU}/items/{it['id']}")
    wbyid = {i["id"]: i for i in want_menu["items"]}

    def wdepth(it):
        return 1 + wdepth(wbyid[it["parentId"]]) if it.get("parentId") in wbyid else 0

    new_id = {}
    for it in sorted(want_menu["items"], key=lambda x: (wdepth(x), x.get("sortOrder") or 0)):
        body = {"type": it["type"], "label": it["label"], "sortOrder": it.get("sortOrder") or 0}
        for k in ("customUrl", "target", "titleAttr", "cssClasses", "referenceCollection"):
            if it.get(k):
                body[k] = it[k]
        if it.get("referenceId"):
            slug = want_ref.get(it["referenceId"])
            if slug not in slug_to_have:
                raise RuntimeError(f"menu item {it['label']!r} links to {slug}, which the target does not have")
            body["referenceId"] = slug_to_have[slug]
        if it.get("parentId"):
            body["parentId"] = new_id[it["parentId"]]
        d = cms.call("POST", f"/menus/{MENU}/items", body)
        new_id[it["id"]] = (d.get("item") or d)["id"]
    after = cms.menu(MENU)
    ok = menu_tree(after["items"], have_ref) == want_sig
    rec(op="menu_rebuild_done", ok=ok, items=len(after["items"]))
    log(f"menu {MENU}: rebuilt, {len(after['items'])} items, {'matches the export' if ok else 'DOES NOT MATCH the export'}")
    if not ok:
        raise RuntimeError("menu rebuild does not match the export")


def restore_redirects(cms, want, dry, rec, log, only_sources=None, upsert=True, delete=True):
    """Make the redirects equal the export. upsert: create and update; delete: remove the
    ones the export does not have. only_sources limits both to those sources. Returns the
    redirects as they are afterwards (as planned, in a dry run), by source."""
    have = {r["source"]: r for r in cms.redirects()}
    wantd = {r["source"]: r for r in want if only_sources is None or r["source"].rstrip("/") in only_sources}
    after = dict(have)
    for src, r in (wantd.items() if upsert else ()):
        cur = have.get(src)
        fields = {k: r.get(k) for k in ("destination", "type", "enabled", "groupName")}
        if cur is None:
            log(f"redirect create {src} -> {r.get('destination')} ({r.get('type')})")
            after[src] = {"source": src} | fields
            if not dry:
                cms.call("POST", "/redirects", {k: v for k, v in ({"source": src} | fields).items() if v is not None})
                rec(op="redirect_create", source=src)
        elif any(cur.get(k) != v for k, v in fields.items()):
            log(f"redirect update {src} -> {r.get('destination')}")
            after[src] = cur | fields
            if not dry:
                cms.call("PUT", f"/redirects/{cur['id']}", {k: v for k, v in fields.items() if v is not None})
                rec(op="redirect_update", source=src, before=cur)
    for src, cur in (have.items() if delete and only_sources is None else ()):
        if src not in wantd:
            log(f"redirect delete {src} -> {cur.get('destination')}")
            if not dry:
                cms.call("DELETE", f"/redirects/{cur['id']}")
                rec(op="redirect_delete", before=cur)
    return after
