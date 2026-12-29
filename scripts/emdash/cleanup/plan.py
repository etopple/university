"""Plan the batch 2 draft for one page: titles, text edits, alt text and image fixes.

Pure functions: plan_page(slug, item_data, draft) -> (new_data, records). Nothing here
reads or writes a site. Each record says what changed or why it was skipped.

Draft files (in the draft folder): titles.json, alt.json, edits.json, takedown.json.
Only "certain" edits are used; "ask" edits are recorded as skipped (waiting for BJ).
"""
import copy
import json
import os
import re

from ptedit import (Skip, block_text, image_indexes, is_text_block, locate, new_key, norm, nows,
                    replace_text, set_block_text, url_key)

RETIRED = "retired"  # pages that are unpublished and redirected: no new title


def load_draft(d):
    j = lambda n: json.load(open(os.path.join(d, n), encoding="utf-8"))
    draft = {"titles": j("titles.json"), "alt": j("alt.json"), "edits": j("edits.json"), "takedown": j("takedown.json")}
    retire = {}
    for path, t in draft["takedown"].items():
        if path.startswith("_"):
            continue
        retire[path] = {"redirect_to": t["redirect_to"], "why": "takedown.json"}
    for path, items in draft["edits"].items():
        if path.startswith("_"):
            continue
        for it in items:
            if it.get("confidence") == "certain" and it.get("redirect_to"):
                retire[path] = {"redirect_to": it["redirect_to"], "why": f"edits.json: {it.get('section')}"}
    draft["retire"] = retire
    mv = os.path.join(d, "menu-moves.json")
    draft["menu_moves"] = json.load(open(mv, encoding="utf-8"))["moves"] if os.path.exists(mv) else []
    mo = os.path.join(d, "menu-order.json")
    draft["menu_order"] = json.load(open(mo, encoding="utf-8"))["order"] if os.path.exists(mo) else []
    return draft


class Stop(Exception):
    """The anchor for a planned addition is missing or found more than once.
    Nothing is written to that page (or, for a menu item, to the menu)."""


class Already(Skip):
    """The new content is already there: nothing to do."""


def path_of(slug):
    return "/" if slug == "index" else "/" + slug.strip("/") + "/"


def rec(kind, status, **kw):
    return {"kind": kind, "status": status, **kw}


# ------------------------------------------------------------ handlers ------
# Page-specific steps for draft items that are not a plain text swap. Each one is
# keyed by page path and the draft item's section (and the start of its old text).

def h_delete_note_box(body, item, seed):
    """'Note <text>' is a note box whose only content is <text>: delete the box, or turn it into a paragraph."""
    old = item["old"]
    if not old.startswith("Note "):
        raise Skip("not a note box")
    b0, _, b1, _ = locate(body, old[5:])
    if b0 != b1 or b0 == 0 or b0 + 1 >= len(body):
        raise Skip("note text is not one block")
    s, e = body[b0 - 1], body[b0 + 1]
    if s.get("_type") != "asideStart" or e.get("_type") != "asideEnd":
        raise Skip("the text is not the whole content of a note box")
    if nows(block_text(body[b0])) != nows(old[5:]):
        raise Skip("the note box holds more than the old text")
    body = copy.deepcopy(body)
    if item["new"]:
        para = {"_type": "block", "_key": new_key(seed), "style": "normal", "markDefs": [],
                "children": [{"_type": "span", "_key": new_key(seed + "s"), "text": item["new"], "marks": []}]}
        body[b0 - 1:b0 + 2] = [para]
        return body, {"note_box": "replaced by a paragraph"}
    del body[b0 - 1:b0 + 2]
    return body, {"note_box": "deleted"}


def h_delete_image(url_part):
    def run(body, item, seed):
        idx = [i for i, b in enumerate(body) if b.get("_type") == "image" and url_part in ((b.get("asset") or {}).get("url") or "")]
        if len(idx) != 1:
            raise Skip(f"expected 1 image with {url_part!r}, found {len(idx)}")
        body = copy.deepcopy(body)
        gone = body.pop(idx[0])
        return body, {"image_deleted": gone["asset"]["url"][:80], "alt_was": gone.get("alt"), "caption_was": gone.get("caption")}
    return run


def h_insert_intro(body, item, seed):
    words = sum(len(block_text(b).split()) for b in body if is_text_block(b))
    if words:
        raise Skip(f"the page has {words} words now; the draft expected an empty page")
    para = {"_type": "block", "_key": new_key(seed), "style": "normal", "markDefs": [],
            "children": [{"_type": "span", "_key": new_key(seed + "s"), "text": item["new"], "marks": []}]}
    return [para] + copy.deepcopy(body), {"inserted": "paragraph at the top"}


def h_unwrap_details(summary, blank_url_part):
    """Authenticator: delete the blank image and the collapsible section titled <summary>; keep its other content."""
    def run(body, item, seed):
        starts = [i for i, b in enumerate(body) if b.get("_type") == "detailsStart" and norm(b.get("summary")) == norm(summary)]
        if len(starts) != 1:
            raise Skip(f"expected 1 collapsible section {summary!r}, found {len(starts)}")
        s = starts[0]
        e = next((i for i in range(s + 1, len(body)) if body[i].get("_type") == "detailsEnd"), None)
        if e is None or any(body[i].get("_type") == "detailsStart" for i in range(s + 1, e)):
            raise Skip("collapsible section has no simple end")
        inner = body[s + 1:e]
        imgs = [b for b in inner if b.get("_type") == "image"]
        if len(imgs) != 1 or blank_url_part not in imgs[0]["asset"]["url"]:
            raise Skip("the section does not hold exactly the one blank image")
        rest = [b for b in inner if b.get("_type") != "image"]
        want_after = nows(item["new"])
        if nows(rest and block_text(rest[0])) != want_after:
            raise Skip(f"first block left in the section is {block_text(rest[0]) if rest else None!r}, expected {item['new']!r}")
        body = copy.deepcopy(body)
        body[s:e + 1] = copy.deepcopy(rest)
        return body, {"details_removed": summary, "image_deleted": imgs[0]["asset"]["url"][:80], "kept": [block_text(b) for b in rest]}
    return run


def h_drop_duplicate_link(body, item, seed):
    """Authenticator: 'App Store Get the app Get the app' -> keep one 'Get the app' (same target)."""
    gets = [i for i, b in enumerate(body) if is_text_block(b) and norm(block_text(b)) == "Get the app"]
    pairs = []
    for i in gets:
        j = i + 1
        while j < len(body) and body[j].get("_type") in ("detailsEnd",):
            j += 1
        if j in gets:
            hi = [d.get("href") for d in body[i].get("markDefs") or []]
            hj = [d.get("href") for d in body[j].get("markDefs") or []]
            if hi == hj and hi:
                pairs.append((i, j))
    if len(pairs) != 1:
        raise Skip(f"expected 1 repeated 'Get the app' link with the same target, found {len(pairs)}")
    body = copy.deepcopy(body)
    gone = body.pop(pairs[0][1])
    return body, {"deleted_block": block_text(gone), "href": gone["markDefs"][0]["href"]}


def h_drop_citation_links(href_part, count):
    def run(body, item, seed):
        body = copy.deepcopy(body)
        found = 0
        for b in body:
            if not is_text_block(b):
                continue
            defs = {d["_key"]: d for d in b.get("markDefs") or []}
            kids = b.get("children", [])
            keep = []
            for k, ch in enumerate(kids):
                lk = [m for m in ch.get("marks", []) if m in defs and href_part in (defs[m].get("href") or "")]
                if lk and ch.get("text", "").strip("\u200b ") == "1":
                    found += 1
                    if keep and keep[-1]["text"].endswith("\u200b"):
                        keep[-1]["text"] = keep[-1]["text"].rstrip("\u200b")
                    if k + 1 < len(kids) and kids[k + 1].get("text", "").startswith("\u200b"):
                        kids[k + 1]["text"] = kids[k + 1]["text"].lstrip("\u200b")
                    continue
                keep.append(ch)
            if len(keep) != len(kids):
                b["children"] = [c for c in keep if c.get("text") != ""] or keep[:1]
                live = {m for c in b["children"] for m in c.get("marks", [])}
                b["markDefs"] = [d for d in b.get("markDefs") or [] if d["_key"] in live]
        if found != count:
            raise Skip(f"expected {count} citation links '1', found {found}")
        return body, {"citation_links_deleted": found}
    return run


def h_safe_link(body, item, seed):
    text, href = item["link_text"], item["new_href"]
    body = copy.deepcopy(body)
    hits = []
    for b in body:
        if not is_text_block(b):
            continue
        defs = {d["_key"]: d for d in b.get("markDefs") or []}
        for ch in b.get("children", []):
            for m in ch.get("marks", []):
                d = defs.get(m)
                if d and d.get("_type") == "link" and norm(ch.get("text")) == norm(text) and "safelinks.protection.outlook.com" in (d.get("href") or ""):
                    hits.append(d)
    if len(hits) != 1:
        raise Skip(f"expected 1 Safe Links link with the text {text!r}, found {len(hits)}")
    hits[0]["href"] = href
    return body, {"link_text": text, "new_href": href, "old_href": "(Outlook Safe Links address, not copied)"}


def _same_href(a, b):
    return (a or "").rstrip("/") == (b or "").rstrip("/")


def _span(key, text, marks=()):
    return {"_type": "span", "_key": key, "text": text, "marks": list(marks)}


def h_insert_callout(body, item, seed):
    """Add a callout box (asideStart/asideEnd, as the site already uses) before the first
    paragraph. item: old = start of the expected first paragraph, new = the callout text,
    link_text (once in new), href, variant."""
    new, lt = item["new"], item["link_text"]
    if new.count(lt) != 1:
        raise Stop("the link text must be in the callout text exactly once")
    if any(is_text_block(b) and nows(new) in nows(block_text(b)) for b in body):
        raise Already("the callout is already on the page")
    hits = [i for i, b in enumerate(body) if is_text_block(b) and nows(block_text(b)).startswith(nows(item["old"]))]
    if len(hits) != 1:
        raise Stop(f"expected 1 paragraph that starts with {item['old']!r}, found {len(hits)}")
    if hits[0] != 0:
        raise Stop("the expected paragraph is not the first block of the page")
    k, lk = new_key(seed), new_key(seed + "#link")
    before, after = new.split(lt)
    spans = [_span(k + "s0", before), _span(k + "s1", lt, [lk]), _span(k + "s2", after)]
    blocks = [{"_type": "asideStart", "_key": k + "a", "variant": item.get("variant", "note")},
              {"_type": "block", "_key": k, "style": "normal",
               "markDefs": [{"_type": "link", "_key": lk, "href": item["href"]}],
               "children": [x for x in spans if x["text"]]},
              {"_type": "asideEnd", "_key": k + "e", "closes": "aside"}]
    return blocks + copy.deepcopy(body), {"inserted": "callout before the first paragraph", "variant": blocks[0]["variant"],
                                          "text": new, "link_text": lt, "href": item["href"]}


def h_add_link_after(body, item, seed):
    """Add a list item with one link right after the list item whose link has the text
    item["old"] and the target item["anchor_href"]. item: new = link text, href."""
    def links(b):
        defs = {d["_key"]: d for d in b.get("markDefs") or [] if d.get("_type") == "link"}
        return [(c.get("text", ""), defs[m]["href"]) for c in b.get("children", []) for m in c.get("marks", []) if m in defs]
    if any(is_text_block(b) and any(norm(t) == norm(item["new"]) and _same_href(h, item["href"]) for t, h in links(b)) for b in body):
        raise Already("the new link is already on the page")
    hits = [i for i, b in enumerate(body) if is_text_block(b) and b.get("listItem")
            and any(norm(t) == norm(item["old"]) and _same_href(h, item["anchor_href"]) for t, h in links(b))]
    if len(hits) != 1:
        raise Stop(f"expected 1 list item that links {item['old']!r} to {item['anchor_href']}, found {len(hits)}")
    a = body[hits[0]]
    k, lk = new_key(seed), new_key(seed + "#link")
    nb = {"_type": "block", "_key": k, "style": a.get("style", "normal"), "listItem": a["listItem"],
          "markDefs": [{"_type": "link", "_key": lk, "href": item["href"]}], "children": [_span(k + "s0", item["new"], [lk])]}
    if "level" in a:
        nb["level"] = a["level"]
    body = copy.deepcopy(body)
    body.insert(hits[0] + 1, nb)
    return body, {"inserted": "list item after the anchor link", "after_block": a.get("_key"), "link_text": item["new"], "href": item["href"]}


def h_delete_leading_break(body, item, seed):
    """Delete the divider (break block) when it is the first block of the page."""
    if not body or body[0].get("_type") != "break":
        raise Skip("the first block is not a divider")
    return copy.deepcopy(body[1:]), {"blocks_removed": 1, "removed": {"_type": "break", "_key": body[0].get("_key")}}


def h_text_and_link_target(bad_part, new_href):
    """Change the text, then fix the one link whose target holds bad_part.

    If an earlier run already changed the text, only the link target is fixed."""
    def h(body, item, seed):
        try:
            body, detail = replace_text(body, item["old"], item["new"], seed)
        except Skip:
            locate(body, item["new"])  # raises Skip unless the new text is there exactly once
            body, detail = copy.deepcopy(body), {"text": "already changed"}
        hits = [d for b in body if is_text_block(b) for d in b.get("markDefs") or []
                if d.get("_type") == "link" and bad_part in (d.get("href") or "")]
        if len(hits) != 1:
            raise Skip(f"expected 1 link with {bad_part!r} in its target, found {len(hits)}")
        old_href = hits[0]["href"]
        hits[0]["href"] = new_href
        detail = dict(detail, old_href=old_href, new_href=new_href)
        return body, detail
    return h


def h_company_portal(body, item, seed):
    """Keep page: intro + 4 bullet steps; each of the 3 screenshots stays after its step."""
    want = [nows(x) for x in ("Download the Microsoft Company Portal from the app store",
                               "Launch the Company Portal and Sign in",
                               "Once in, you’ll see the apps that are in your catalog. Select the app and tap Install.",
                               "To remove the app, select the app on the home screen and hold to delete. The application can be reinstalled from the company portal.")]
    texts = [i for i, b in enumerate(body) if is_text_block(b)]
    if [nows(block_text(body[i])) for i in texts] != want:
        raise Skip("the page text is not the expected old text")
    imgs = [b for b in body if b.get("_type") == "image"]
    if [b.get("_type") for b in body] != ["block", "image", "block", "image", "block", "image", "block"]:
        raise Skip("the page layout is not text, image, text, image, text, image, text")
    lines = item["new"].split("\n")
    intro, steps = lines[0], [ln[2:] for ln in lines[1:]]
    if len(steps) != 4 or not all(ln.startswith("- ") for ln in lines[1:]):
        raise Skip("new text is not an intro and 4 list lines")
    out = [{"_type": "block", "_key": body[0]["_key"] + "i", "style": "normal", "markDefs": [],
            "children": [{"_type": "span", "_key": body[0]["_key"] + "is", "text": intro, "marks": []}]}]
    for n, step in enumerate(steps):
        src = copy.deepcopy(body[2 * n])
        blk = set_block_text(src, step, seed + str(n))
        blk.update({"listItem": "bullet", "level": 1, "style": "normal"})
        out.append(blk)
        if n < 3:
            img = copy.deepcopy(body[2 * n + 1])
            img.update({"level": 1, "listContinuation": True})
            out.append(img)
    return out, {"layout": "intro paragraph + 4 bullet steps; screenshots 1-3 stay after steps 1-3", "images_kept": len(imgs)}


def h_move_outlook_screenshot(body, seed):
    """images-broken.md: move the Sort folders screenshot up to after the 'Select Sort folders' step."""
    idx = image_indexes(body, "/.gitbook/assets/image (137).png")
    if len(idx) != 1:
        raise Skip(f"expected the screenshot image (137) once, found {len(idx)}")
    steps = [i for i, b in enumerate(body) if is_text_block(b) and b.get("listItem") == "number" and nows(block_text(b)) == nows("Select Sort Folders")]
    if len(steps) != 1:
        raise Skip("step 'Select Sort Folders' not found once")
    s = steps[0]
    end = s + 1
    while end < len(body) and is_text_block(body[end]) and body[end].get("listItem") and (body[end].get("level") or 1) > 1:
        end += 1
    if end >= len(body) or not (is_text_block(body[end]) and body[end].get("listItem") == "number"):
        raise Skip("the step after 'Select Sort Folders' is not where expected")
    body = copy.deepcopy(body)
    img = body.pop(idx[0])
    img.update({"level": 2, "listContinuation": True})
    body.insert(end, img)
    return body, {"moved": "image (137) to the end of step 'Select Sort Folders'"}


# path -> list of (section, old-prefix or None, handler)
SPECIAL = {
    "/team/meet-the-team/": [("Broken image", "[image]", h_delete_image("media.licdn.com"))],
    "/education/self-help-guides/office-365-guides/outlook/how-to-sort-folders-in-the-new-outlook/": [
        ("Broken image", "[image]", h_delete_image("/assets/outlook-view-tab.png")),
        ("Leading divider", None, h_delete_leading_break)],
    "/education/self-help-guides/office-365-guides/microsoft-authenticator/": [
        ("Blank images", "Link to Google Play Store", h_unwrap_details("Link to Google Play Store", "RWHRpj")),
        ("Blank images", "Link to IOS App Store", h_unwrap_details("Link to IOS App Store", "RWHRpz")),
        ("Repeated link", None, h_drop_duplicate_link),
        ("Leftover citations", None, h_drop_citation_links("mobile-authenticator-app", 5)),
    ],
    "/education/self-help-guides/office-365-guides/mobile-phone-setup/microsoft-company-portal/": [
        ("Company Portal merge (keep this page)", None, h_company_portal)],
    "/education/self-help-guides/etop-tools/secure-remote-connection/screen-connect/": [
        ("Leftover or broken text", "Navigate to https://etopclient.screenconnect.com",
         h_text_and_link_target("etopclient.screenconnect.com&", "https://etopclient.screenconnect.com"))],
}


def pick_handler(path, item):
    if item.get("section") == "Add callout":
        return h_insert_callout
    if item.get("section") == "Add link":
        return h_add_link_after
    for section, prefix, h in SPECIAL.get(path, []):
        if item.get("section") == section and (prefix is None or item["old"].startswith(prefix)):
            return h
    if item.get("new_href"):
        return h_safe_link
    if item["old"].startswith("Note ") and "GitBook tip" in item["old"]:
        return h_delete_note_box
    if item["old"] == "":
        return h_insert_intro
    return None


# ---------------------------------------------------------------- plan ------

def plan_page(slug, data, draft):
    path = path_of(slug)
    original = data
    data = copy.deepcopy(data)
    out = []
    retired = path in draft["retire"]

    # title
    t = draft["titles"]["pages"].get(path)
    if t and t.get("change") is not False and t["new_h1"] != t["old_h1"]:
        if retired:
            out.append(rec("title", "skipped", reason="page is retired (unpublished and redirected): no new title", old=t["old_h1"]))
        elif norm(data.get("title")) == norm(t["new_h1"]):
            out.append(rec("title", "unchanged", reason="already the new title", new=t["new_h1"]))
        elif norm(data.get("title")) != norm(t["old_h1"]):
            out.append(rec("title", "skipped", reason="stored title is not the expected old title", stored=data.get("title"), expected=t["old_h1"]))
        else:
            out.append(rec("title", "applied", old=data.get("title"), new=t["new_h1"]))
            data["title"] = t["new_h1"]

    # text edits
    body = data.get("body") or []
    # Stray "\\" removals first: other edits on the same page may change the text they quote.
    ordered = sorted(enumerate(draft["edits"].get(path, [])), key=lambda x: x[1].get("section") != "Stray character")
    for n, item in ordered:
        base = {"n": n, "section": item.get("section"), "old": item["old"][:160], "new": item["new"][:160]}
        if item.get("confidence") == "answered":
            out.append(rec("edit", "skipped", reason=f"answered by BJ; done by: {item.get('handled_by')}", **base))
            continue
        if item.get("confidence") != "certain":
            out.append(rec("edit", "skipped", reason="ask item: waits for BJ", question=item.get("question"), **base))
            continue
        if item.get("redirect_to"):
            out.append(rec("edit", "planned-elsewhere", reason=f"page is retired and redirected to {item['redirect_to']}", **base))
            continue
        seed = f"{slug}#{n}"
        h = pick_handler(path, item)
        try:
            if h:
                body, detail = h(body, item, seed)
            else:
                body, detail = replace_text(body, item["old"], item["new"], seed)
            out.append(rec("edit", "applied", detail=detail, **base))
        except Already as e:
            out.append(rec("edit", "unchanged", reason=str(e), **base))
        except Skip as e:
            out.append(rec("edit", "skipped", reason=str(e), **base))
        except Stop as e:
            out.append(rec("edit", "failed", reason=str(e), **base))

    # images-broken.md: the screenshot move on the Outlook sort page
    if path == "/education/self-help-guides/office-365-guides/outlook/how-to-sort-folders-in-the-new-outlook/":
        try:
            body, detail = h_move_outlook_screenshot(body, slug + "#move")
            out.append(rec("image-move", "applied", detail=detail))
        except Skip as e:
            out.append(rec("image-move", "skipped", reason=str(e)))

    # alt text
    seen = {}
    for im in draft["alt"].get(path, []):
        k = url_key(im["image"])
        occ = seen.get(k, 0)
        seen[k] = occ + 1
        if im["new_alt"] is None:
            out.append(rec("alt", "planned-elsewhere", image=im["image"][:90], reason="broken or blank image: removed by an edit"))
            continue
        idx = image_indexes(body, im["image"])
        if occ >= len(idx):
            out.append(rec("alt", "skipped", image=im["image"][:90], reason=f"image not found on the page (occurrence {occ + 1})"))
            continue
        b = body[idx[occ]]
        cur = b.get("alt") or ""
        if norm(cur) == norm(im["new_alt"]):
            out.append(rec("alt", "unchanged", image=im["image"][:90], alt=cur))
            continue
        if norm(cur) != norm(im["old_alt"] or ""):
            out.append(rec("alt", "skipped", image=im["image"][:90], reason="stored alt is not the expected old alt", stored=cur, expected=im["old_alt"]))
            continue
        body = copy.deepcopy(body)
        body[idx[occ]]["alt"] = im["new_alt"]
        out.append(rec("alt", "applied", image=im["image"][:90], old=cur, new=im["new_alt"]))
    data["body"] = body
    if any(r["status"] == "failed" for r in out):
        for r in out:
            if r["status"] == "applied":
                r["status"], r["reason"] = "blocked", "another item on this page stopped; nothing written to this page"
        return copy.deepcopy(original), out
    return data, out


def menu_plan(menu_items, ref_to_slug, draft, only_paths=None):
    """Label changes and removals for the docs-sidebar menu. Returns a list of actions."""
    byid = {i["id"]: i for i in menu_items}

    def trail(it):
        t, p = [], it.get("parentId")
        while p:
            t.append(byid[p]["label"])
            p = byid[p].get("parentId")
        return " > ".join(reversed(t))

    def href(it):
        if it.get("referenceId"):
            s = ref_to_slug.get(it["referenceId"])
            return None if s is None else ("/" if s == "index" else "/" + s)
        return None

    actions = []
    retired_hrefs = {p.rstrip("/") or "/" for p in draft["retire"]}
    for e in draft["titles"]["menu"]:
        if e.get("change") is False or e["new_label"] == e["old_label"]:
            continue
        cands = [it for it in menu_items if trail(it) == e["trail"] and norm(it["label"]) == norm(e["old_label"]) and
                 ((e["type"] == "group" and it.get("cssClasses") == "sidebar-group") or (e["type"] == "link" and href(it) == e.get("href")))]
        key = e.get("href") or (e["trail"] + " > " + e["old_label"])
        if only_paths is not None:
            hp = e.get("href") or ""
            hp = "/" if hp == "/" else hp.rstrip("/") + "/"
            if e["type"] == "group" or hp not in only_paths:
                continue
        if not cands and any(norm(it["label"]) == norm(e["new_label"]) and
                             ((e["type"] == "group" and it.get("cssClasses") == "sidebar-group") or (e["type"] == "link" and href(it) == e.get("href")))
                             for it in menu_items):
            actions.append({"op": "none", "status": "unchanged", "entry": key, "reason": "label is already the new label"})
            continue
        if (e.get("href") or "").rstrip("/") in retired_hrefs or e["new_label"].startswith("("):
            actions.append({"op": "none", "status": "skipped", "entry": key, "reason": "entry is removed (retired page): no new label"})
            continue
        if e["type"] == "group" and e["old_label"] == "🔬 Microsoft Issues":
            actions.append({"op": "none", "status": "skipped", "entry": key, "reason": "group is removed with the Microsoft issues page"})
            continue
        if len(cands) != 1:
            actions.append({"op": "none", "status": "skipped", "entry": key, "reason": f"found {len(cands)} menu items with this trail, label and link"})
            continue
        actions.append({"op": "label", "status": "planned", "id": cands[0]["id"], "entry": key, "old": cands[0]["label"], "new": e["new_label"]})

    # removals
    for path in draft["retire"]:
        if only_paths is not None and path not in only_paths:
            continue
        h = path.rstrip("/")
        links = [it for it in menu_items if href(it) == h]
        if path.endswith("/microsoft-issues/"):
            groups = [it for it in menu_items if it.get("cssClasses") == "sidebar-group" and any(c.get("parentId") == it["id"] and href(c) == h for c in menu_items)]
            if len(groups) == 1:
                g = groups[0]
                kids = [it for it in menu_items if it.get("parentId") == g["id"]]
                for k in kids:
                    actions.append({"op": "delete", "status": "planned", "id": k["id"], "entry": f"{trail(k)} > {k['label']}", "href": href(k)})
                actions.append({"op": "delete", "status": "planned", "id": g["id"], "entry": f"{trail(g)} > {g['label']} (group)"})
                continue
        if len(links) != 1:
            actions.append({"op": "none", "status": "skipped", "entry": h, "reason": f"found {len(links)} menu links to the retired page"})
            continue
        actions.append({"op": "delete", "status": "planned", "id": links[0]["id"], "entry": f"{trail(links[0])} > {links[0]['label']}", "href": h})
    # moves (menu-moves.json): the entry goes to the end of another group; a group left empty goes
    emptied = set()
    for mv in draft.get("menu_moves", []):
        hp = mv["href"].rstrip("/") + "/"
        if only_paths is not None and hp not in only_paths:
            continue
        links = [it for it in menu_items if href(it) == mv["href"].rstrip("/") and trail(it) == mv["from_trail"]]
        groups = [it for it in menu_items if it.get("cssClasses") == "sidebar-group" and trail(it) == mv["to_group_trail"]
                  and norm(it["label"]) == norm(mv["to_group_label"])]
        if len(links) != 1 or len(groups) != 1:
            actions.append({"op": "none", "status": "skipped", "entry": mv["href"],
                            "reason": f"move: found {len(links)} entries and {len(groups)} target groups"})
            continue
        it, g = links[0], groups[0]
        last = max([x.get("sortOrder") or 0 for x in menu_items if x.get("parentId") == g["id"]] + [-1])
        actions.append({"op": "move", "status": "planned", "id": it["id"], "entry": f"{trail(it)} > {it['label']}",
                        "to": f"{trail(g)} > {g['label']}", "parentId": g["id"], "sortOrder": last + 1,
                        "from_parentId": it.get("parentId"), "from_sortOrder": it.get("sortOrder")})
        old_parent = it.get("parentId")
        if mv.get("remove_empty_group") and old_parent and all(x["id"] == it["id"] for x in menu_items if x.get("parentId") == old_parent):
            p = byid[old_parent]
            emptied.add(p["id"])
            actions.append({"op": "delete", "status": "planned", "id": p["id"], "entry": f"{trail(p)} > {p['label']} (group left empty by the move)"})
    actions = [a for a in actions if not (a["op"] == "label" and a.get("id") in emptied)]
    # a delete also covers the same id planned twice (TM page under the Microsoft issues group)
    seen, out = set(), []
    for a in actions:
        if a["op"] == "delete":
            if a["id"] in seen:
                continue
            seen.add(a["id"])
        out.append(a)
    # menu-order.json: put entry A before entry B in the same group (sortOrder only)
    def find(loc):
        if "page" in loc:
            return [it for it in menu_items if href(it) == loc["page"].rstrip("/")]
        kids = [it for it in menu_items if href(it) == loc["group_of"].rstrip("/")]
        return [byid[k["parentId"]] for k in kids if k.get("parentId") in byid
                and byid[k["parentId"]].get("cssClasses") == "sidebar-group"]

    stopped = []
    for o in draft.get("menu_order", []):
        paths = {(o["first"].get("page") or o["first"].get("group_of")).rstrip("/") + "/",
                 (o["before"].get("page") or o["before"].get("group_of")).rstrip("/") + "/"}
        if only_paths is not None and not (paths & only_paths):
            continue
        fa, fb = find(o["first"]), find(o["before"])
        if len(fa) != 1 or len(fb) != 1 or fa[0].get("parentId") != fb[0].get("parentId"):
            stopped.append({"op": "order", "status": "failed", "entry": json.dumps(o["first"]),
                            "reason": f"menu order: found {len(fa)} and {len(fb)} entries"
                                      + ("" if len(fa) != 1 or len(fb) != 1 else " in different groups")
                                      + "; nothing written to the menu"})
            continue
        x, y = fa[0], fb[0]
        xo, yo = x.get("sortOrder") or 0, y.get("sortOrder") or 0
        entry = f"{trail(x)} > {x['label']} before {y['label']}"
        if xo < yo:
            out.append({"op": "order", "status": "unchanged", "entry": entry, "reason": "already in this order"})
            continue
        out.append({"op": "order", "status": "planned", "id": x["id"], "entry": f"{trail(x)} > {x['label']}",
                    "parentId": x.get("parentId"), "sortOrder": yo, "from_sortOrder": xo, "why": o.get("why")})
        out.append({"op": "order", "status": "planned", "id": y["id"], "entry": f"{trail(y)} > {y['label']}",
                    "parentId": y.get("parentId"), "sortOrder": xo, "from_sortOrder": yo, "why": o.get("why")})
    if stopped:
        for a in out:
            if a["status"] == "planned":
                a["status"], a["reason"] = "blocked", "a menu-order entry stopped; nothing written to the menu"
        out = stopped + out
    # deletes after labels; children before parents (they were appended in that order)
    return [a for a in out if a["op"] != "delete"] + [a for a in out if a["op"] == "delete"]
