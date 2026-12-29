"""Regroup the University: merge short pages into one guide, retire section intros, one 301
per page that goes, and a new flat menu (group, then page).

Offline and pure: it reads an export (export.py) and a draft (regroup.json) and writes a
TARGET export: the same files with the new page bodies, titles, published state, menu and
redirects. Nothing is sent to a site. Apply the target with restore (batch2.py restore
--from TARGET), which shows a dry run first and puts redirects in place before it
unpublishes a page. Undo is a restore from the export taken before.

  python regroup.py build --from EXPORT --draft regroup.json --out TARGET [--hints step-hints.json] [--report REPORT.json]

The same draft works on any export that holds the same pages (preview now, live later).
The build stops, and writes nothing, when the export does not match what the draft expects:
a missing page or block, a block whose text changed, a block that is neither placed nor
dropped, a link that would point to a page that goes, or a menu entry for a page that is
not published.
"""
import copy
import json
import os
import re
import shutil
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ptedit import block_text, is_text_block, nows, replace_text, Skip  # noqa: E402
from restore import load_export, MENU  # noqa: E402

SITE_HOSTS = ("https://university.etop.tech", "http://university.etop.tech", "https://www.university.etop.tech")
HEADING = re.compile(r"^h([1-6])$")


class Stop(Exception):
    """The export does not match the draft. Nothing is written."""


# ------------------------------------------------------------------ helpers ----

def path_of(slug):
    return "/" if slug == "index" else f"/{slug}/"


def slug_of(path):
    p = path.strip("/")
    return p or "index"


class Slugger:
    """github-slugger, as the site uses for heading ids (src/lib/pt.ts)."""

    def __init__(self):
        self.seen = {}

    @staticmethod
    def base(text):
        out = []
        for ch in text.lower():
            cat = unicodedata.category(ch)
            if ch in "-_ " or not (cat.startswith("P") or cat.startswith("S") or cat.startswith("C")):
                out.append(ch)
        return "".join(out).replace(" ", "-")

    def slug(self, text):
        s = self.base(text)
        orig = s
        while s in self.seen:
            self.seen[orig] += 1
            s = f"{orig}-{self.seen[orig]}"
        self.seen[s] = 0
        return s


def heading_level(b):
    m = HEADING.match(b.get("style") or "") if b.get("_type") == "block" and not b.get("listItem") else None
    return int(m.group(1)) if m else None


def anchors(body):
    """(key, level, text, id) for every heading, ids as the site makes them."""
    sl = Slugger()
    out = []
    for b in body:
        lv = heading_level(b)
        if lv:
            t = block_text(b)
            out.append((b.get("_key"), lv, t, sl.slug(t)))
    return out


def bake_hints(body, hints):
    """Write the step hints into the blocks (as withStepHints in src/lib/pt.ts does at render),
    so a screenshot stays in its step after it moves to another page."""
    if not hints:
        return copy.deepcopy(body)
    out = []

    def lvl(x):
        return max(1, int(x.get("level") or 1))

    def in_step(prev, level):
        return bool(prev) and (bool(prev.get("listItem")) or prev.get("listContinuation") is True) and lvl(prev) >= level

    for b in body:
        h = hints.get(b.get("_key"))
        prev = out[-1] if out else None
        nb = copy.deepcopy(b)
        if h and h[0] == "li":
            if b.get("listItem") and b.get("_type") == "block" and lvl(b) < h[1] and in_step(prev, h[1]):
                nb["level"] = h[1]
        elif h and not b.get("listItem") and b.get("listContinuation") is not True and h[0] == b.get("_type"):
            paragraph = b.get("_type") != "block" or (b.get("style") or "normal") == "normal"
            if paragraph and in_step(prev, h[1]):
                nb["listContinuation"], nb["level"] = True, h[1]
        out.append(nb)
    return out


def norm_href(href, page_path):
    """An internal link as a site path ("/a/b/" plus "#frag"), or None for an outside link."""
    h = (href or "").strip()
    for host in SITE_HOSTS:
        if h.lower().startswith(host):
            h = h[len(host):] or "/"
    if re.match(r"^[a-z][a-z0-9+.-]*:", h, re.I) or h.startswith("//"):
        return None
    if h.startswith("#") or h == "":
        return None
    frag = ""
    if "#" in h:
        h, frag = h.split("#", 1)
        frag = "#" + frag
    if not h.startswith("/"):
        base = page_path if page_path.endswith("/") else page_path + "/"
        parts = [p for p in base.split("/") if p]
        for seg in h.split("/"):
            if seg in ("", "."):
                continue
            if seg == "..":
                parts = parts[:-1]
            else:
                parts.append(seg)
        h = "/" + "/".join(parts)
    h = re.sub(r"\.md$", "", h)
    h = re.sub(r"/index$", "/", h)
    return (h.rstrip("/") + "/" if h != "/" else "/"), frag


def text_prefix(b, n=40):
    if b.get("_type") == "image":
        return "IMG " + (b.get("asset") or {}).get("url", "")[-n:]
    return block_text(b)[:n] if b.get("_type") == "block" else b.get("_type")


def span(key, text, marks=()):
    return {"_type": "span", "_key": key, "text": text, "marks": list(marks)}


# -------------------------------------------------------------------- build ----

def _range_keys(body, rng, slug):
    keys = [b.get("_key") for b in body]
    if rng in (None, "all"):
        return list(range(len(body)))
    a, z = rng
    if a not in keys or z not in keys:
        raise Stop(f"{slug}: block range {a}..{z} not found")
    i, j = keys.index(a), keys.index(z)
    if j < i:
        raise Stop(f"{slug}: block range {a}..{z} is backwards")
    return list(range(i, j + 1))


def assemble(merge, docs, hints_for, report):
    """The new body of one host page. Returns (body, sections) where sections maps each
    source slug to the key of its section heading (None for no heading)."""
    host = merge["host"]
    sources = {}
    for p in merge["parts"]:
        s = p["from"]
        if s not in docs:
            raise Stop(f"{host}: source page {s} is not in the export")
        sources.setdefault(s, {"used": set(), "drop": {}})
        for k, d in (p.get("drop") or {}).items():
            sources[s]["drop"][k] = d
    if host not in sources:
        raise Stop(f"{host}: the host page is not in its own parts; its text would be lost")
    baked = {s: bake_hints(docs[s]["data"].get("body") or [], hints_for(s)) for s in sources}
    # Every dropped block must still be there with the text the draft saw.
    for s, info in sources.items():
        byk = {b.get("_key"): b for b in baked[s]}
        for k, d in info["drop"].items():
            if k not in byk:
                raise Stop(f"{host}: {s} has no block {k} to drop")
            want = (d or {}).get("text")
            if want is None:
                raise Stop(f"{host}: drop of {s} block {k} has no expected text")
            if nows(text_prefix(byk[k], max(40, len(want)))) != nows(want):
                raise Stop(f"{host}: {s} block {k} changed: {text_prefix(byk[k])!r} != {want!r}")

    used_keys = set()
    seq = [0]

    def fresh(stem):
        seq[0] += 1
        k = f"rg{seq[0]:03d}{stem}"
        while k in used_keys:
            seq[0] += 1
            k = f"rg{seq[0]:03d}{stem}"
        used_keys.add(k)
        return k

    # The host's own keys win; another page's block with the same key gets a new one.
    for b in baked.get(host, []):
        used_keys.add(b.get("_key"))

    body, sections = [], {}
    lead = merge.get("lead")
    if lead:
        for text, href in lead:
            k, lk = fresh("l"), fresh("m")
            body.append({"_type": "block", "_key": k, "style": "normal", "listItem": "bullet", "level": 1,
                         "markDefs": [{"_type": "link", "_key": lk, "href": href}], "children": [span(k + "s", text, [lk])]})
        report["added"].append({"host": host, "what": "list of the ways to reach us, at the top", "items": [t for t, _ in lead]})

    for p in merge["parts"]:
        s, info = p["from"], sources[p["from"]]
        src = baked[s]
        idx = _range_keys(src, p.get("blocks"), s)
        level = int(p.get("level", 2))
        if p.get("heading"):
            k = fresh("h")
            body.append({"_type": "block", "_key": k, "style": f"h{level}", "markDefs": [], "children": [span(k + "s", p["heading"])]})
            if sections.get(s) is None:
                sections[s] = k  # the first heading of this page's text, also after a part with no heading
        else:
            sections.setdefault(s, None)
        picked = [i for i in idx if src[i].get("_key") not in info["drop"]]
        info["used"].update(src[i].get("_key") for i in idx)
        lv = [heading_level(src[i]) for i in picked if heading_level(src[i])]
        shift = (level + 1 - min(lv)) if (p.get("heading") and lv) else 0
        restyle = p.get("restyle") or {}
        boxes = {keys[0]: (variant, keys[-1]) for variant, keys in (p.get("box") or [])}
        picked_keys = [src[i].get("_key") for i in picked]
        for variant, keys in (p.get("box") or []):
            if keys[0] not in picked_keys or keys[-1] not in picked_keys or picked_keys.index(keys[-1]) < picked_keys.index(keys[0]):
                raise Stop(f"{host}: box {keys} of {s} does not start and end on placed blocks")
        box_end = {}
        for i in picked:
            b = copy.deepcopy(src[i])
            key = b.get("_key")
            if key in boxes:
                variant, last = boxes[key]
                body.append({"_type": "asideStart", "_key": fresh("a"), "variant": variant})
                box_end[last] = True
                report["added"].append({"host": host, "what": f"{variant} box around a block from {s}", "block": key})
            if key in restyle:
                style, text = restyle[key]
                if b.get("_type") != "block":
                    raise Stop(f"{host}: {s} block {key} is not text; it cannot become a heading")
                b["style"], b["markDefs"] = style, []
                b["children"] = [span(key + "s", text)]
                b.pop("listItem", None)
                b.pop("level", None)
            elif shift and heading_level(b):
                b["style"] = f"h{min(6, max(2, heading_level(b) + shift))}"
            for rk, old, new in [r for r in (p.get("replace") or []) if r[0] == key]:
                try:
                    out, _ = replace_text([b], old, new, seed=f"{host}|{key}")
                except Skip as e:
                    raise Stop(f"{host}: {s} block {key}: {e}") from e
                b = out[0]
            if s != host and key in used_keys:
                b["_key"] = fresh("k")
            used_keys.add(b["_key"])
            b["_from"] = s
            body.append(b)
            if key in box_end:
                body.append({"_type": "asideEnd", "_key": fresh("e"), "closes": "aside"})
    # Every block of every source is placed or dropped with a reason.
    for s, info in sources.items():
        missing = [b.get("_key") for b in baked[s] if b.get("_key") not in info["used"] and b.get("_key") not in info["drop"]]
        if missing:
            raise Stop(f"{host}: blocks of {s} are neither placed nor dropped: {missing}")
        for k, d in info["drop"].items():
            blk = next(b for b in baked[s] if b.get("_key") == k)
            report["dropped"].append({"host": host, "from": s, "block": k, "text": text_prefix(blk, 80), "why": (d or {}).get("why")})

    if merge.get("toc") == "auto":
        h2 = [(k, t) for k, lv, t, _ in anchors(body) if lv == 2]
        if len(h2) > 3:
            first = next(i for i, b in enumerate(body) if heading_level(b) == 2)
            toc = [{"_type": "block", "_key": fresh("t"), "style": "normal", "markDefs": [], "children": [span("rgts", "In this guide:")]}]
            ids = {k: a for k, _, _, a in anchors(body)}
            for k, t in h2:
                bk, lk = fresh("t"), fresh("u")
                toc.append({"_type": "block", "_key": bk, "style": "normal", "listItem": "bullet", "level": 1,
                            "markDefs": [{"_type": "link", "_key": lk, "href": "#" + ids[k]}], "children": [span(bk + "s", t, [lk])]})
            toc[0]["children"][0]["_key"] = toc[0]["_key"] + "s"
            body[first:first] = toc
            report["added"].append({"host": host, "what": "list of links to the sections", "items": [t for _, t in h2]})
    return body, sections


def link_targets(draft, docs, sections_by_host, bodies):
    """Old page path -> new path (with #section where the page became a section)."""
    out = {}
    for m, info in draft["merged"].items():
        host = info["host"]
        sec = sections_by_host[host].get(m)
        frag = ""
        if sec:
            ids = {k: a for k, _, _, a in anchors(bodies[host])}
            frag = "#" + ids[sec]
        out[path_of(m)] = path_of(host) + frag
    for r, info in draft["retire"].items():
        out[path_of(r)] = info["to"]
    for src, dest in draft.get("redirect_fix", {}).items():
        out[src.rstrip("/") + "/"] = dest
    return out


def repair_links(body, page_path, own_from, targets, report, slug):
    """Point links at the page that now has the content. A link to this same page becomes
    a #section link, or plain text when it points to the top of this page."""
    for b in body:
        defs = b.get("markDefs") or []
        drop = set()
        for d in defs:
            if d.get("_type") != "link":
                continue
            base = path_of(b["_from"]) if b.get("_from") else page_path
            n = norm_href(d.get("href"), base)
            if not n:
                continue
            path, frag = n
            new = targets.get(path)
            if new is None and path == page_path:
                new = page_path + frag
            if new is None:
                # A relative link in a block that moved to another page would now resolve
                # against the wrong address: make it a site path. Other links stay as they are.
                moved = b.get("_from") and path_of(b["_from"]) != page_path
                if moved and not re.match(r"^(/|[a-z][a-z0-9+.-]*:)", d["href"], re.I):
                    report["links"].append({"page": slug, "from": d["href"], "to": path + frag, "why": "relative link in moved text made a site path"})
                    d["href"] = path + frag
                continue
            npath, _, nfrag = new.partition("#")
            if npath == page_path:
                if nfrag:
                    report["links"].append({"page": slug, "from": d["href"], "to": "#" + nfrag, "why": "now a section of this page"})
                    d["href"] = "#" + nfrag
                else:
                    report["links"].append({"page": slug, "from": d["href"], "to": None, "why": "pointed to this page itself: link removed, text kept"})
                    drop.add(d["_key"])
                continue
            report["links"].append({"page": slug, "from": d["href"], "to": new, "why": "page merged or retired"})
            d["href"] = new
        if drop:
            b["markDefs"] = [d for d in defs if d.get("_key") not in drop]
            for c in b.get("children", []):
                c["marks"] = [m for m in c.get("marks", []) if m not in drop]


def build(export_dir, draft, hints_all=None):
    man, docs, menu, redirects = load_export(export_dir)
    docs = copy.deepcopy(docs)
    report = {"dropped": [], "added": [], "links": [], "moved": {}, "redirects": [], "unpublished": [], "titles": []}
    hints_all = hints_all or {}

    def hints_for(s):
        return hints_all.get((docs[s]["data"].get("legacy_source") or ""), None)

    groups = draft["menu"]["groups"]
    in_menu = [p["slug"] for g in groups for p in g["pages"]] + [p["slug"] for p in draft["menu"].get("top", [])]
    going = set(draft["merged"]) | set(draft["retire"])
    for s in list(draft["merged"]) + list(draft["retire"]) + in_menu + draft.get("unlisted", []):
        if s not in docs:
            raise Stop(f"page {s} is not in the export")
    for s in going:
        if docs[s]["status"] != "published":
            raise Stop(f"page {s} should go, but it is not published now ({docs[s]['status']})")
    if set(in_menu) & going:
        raise Stop(f"menu lists pages that go: {sorted(set(in_menu) & going)}")
    published = {s for s, d in docs.items() if d["status"] == "published"}
    stay = published - going
    unplaced = stay - set(in_menu) - set(draft.get("unlisted", []))
    if unplaced:
        raise Stop(f"published pages that are in no group and not unlisted: {sorted(unplaced)}")
    if len(in_menu) != len(set(in_menu)):
        raise Stop("a page is in the menu twice")

    # Merge.
    bodies, sections_by_host = {}, {}
    for m in draft["merges"]:
        host = m["host"]
        hosted = {p["from"] for p in m["parts"]} - {host}
        want = {s for s, i in draft["merged"].items() if i["host"] == host}
        if hosted != want:
            raise Stop(f"{host}: parts merge {sorted(hosted)} but the draft merges {sorted(want)}")
        bodies[host], sections_by_host[host] = assemble(m, docs, hints_for, report)
        report["moved"][host] = sorted(hosted)
    # Links: every page that stays published.
    targets = link_targets(draft, docs, sections_by_host, bodies)
    for s in sorted(stay):
        body = bodies.get(s) or copy.deepcopy(docs[s]["data"].get("body") or [])
        repair_links(body, path_of(s), None, targets, report, s)
        for b in body:
            b.pop("_from", None)
        if s in bodies or body != (docs[s]["data"].get("body") or []):
            docs[s]["data"]["body"] = body
    # Titles.
    for s, t in draft.get("titles", {}).items():
        if docs[s]["data"].get("title") != t:
            report["titles"].append({"page": s, "from": docs[s]["data"].get("title"), "to": t})
            docs[s]["data"]["title"] = t
    # Pages that go: unpublished, never deleted.
    for s in sorted(going):
        docs[s]["status"] = "draft"
        report["unpublished"].append(s)
    # Redirects: one per page that goes, and old ones re-pointed. No chains.
    red = {r["source"]: copy.deepcopy(r) for r in redirects}
    for s in sorted(going):
        dest = path_of(draft["merged"][s]["host"]) if s in draft["merged"] else draft["retire"][s]["to"]
        src = "/" + s
        if src in red and red[src]["destination"] != dest:
            raise Stop(f"redirect {src} already exists to {red[src]['destination']}")
        red[src] = {"source": src, "destination": dest, "type": 301, "enabled": True, "groupName": None}
        report["redirects"].append({"from": src, "to": dest})
    for src, dest in draft.get("redirect_fix", {}).items():
        if src not in red:
            raise Stop(f"redirect to re-point {src} is not in the export")
        report["redirects"].append({"from": src, "to": dest, "was": red[src]["destination"]})
        red[src]["destination"] = dest
    # Menu.
    menu = build_menu(menu, docs, draft)
    check(docs, list(red.values()), menu, draft)
    return man, docs, menu, list(red.values()), report


def topic_path(label):
    return "/topics/" + re.sub(r"^-+|-+$", "", re.sub(r"[^a-z0-9]+", "-", label.lower())) + "/"


def build_menu(menu, docs, draft):
    """The new menu: top links, then one group per topic with its pages, in draft order."""
    by_slug = {s: d for s, d in docs.items()}
    items, n = [], 0

    def page_item(slug, label, parent, order):
        nonlocal n
        n += 1
        return {"id": f"new-p{n:03d}", "parentId": parent, "sortOrder": order, "type": "page", "label": label,
                "referenceCollection": "docs", "referenceId": by_slug[slug]["translationGroup"],
                "customUrl": None, "target": None, "titleAttr": None, "cssClasses": None}

    order = 0
    for p in draft["menu"].get("top", []):
        items.append(page_item(p["slug"], p["label"], None, order))
        order += 1
    for gi, g in enumerate(draft["menu"]["groups"]):
        gid = f"new-g{gi + 1:02d}"
        items.append({"id": gid, "parentId": None, "sortOrder": order, "type": "custom", "label": g["label"],
                      "customUrl": "#", "referenceCollection": None, "referenceId": None, "target": None,
                      "titleAttr": None, "cssClasses": "sidebar-group"})
        order += 1
        for pi, p in enumerate(g["pages"]):
            items.append(page_item(p["slug"], p["label"], gid, pi))
    out = copy.deepcopy(menu)
    out["items"] = items
    return out


def check(docs, redirects, menu, draft):
    """Stop when the target would have a broken menu entry, a redirect chain, or a link
    to a page that goes or to a section that does not exist."""
    pub = {path_of(s) for s, d in docs.items() if d["status"] == "published"}
    every = {path_of(s) for s in docs}
    topics = {topic_path(g["label"]) for g in draft["menu"]["groups"]}
    ref = {d["translationGroup"]: s for s, d in docs.items()}
    for it in menu["items"]:
        if it["type"] == "page" and docs[ref[it["referenceId"]]]["status"] != "published":
            raise Stop(f"menu entry {it['label']!r} points to a page that is not published")
    srcs = {r["source"].rstrip("/") + "/" for r in redirects if r.get("enabled", True)}
    for r in redirects:
        d = r["destination"].split("#")[0]
        if d in srcs or (d not in pub and d not in topics):
            raise Stop(f"redirect {r['source']} -> {r['destination']} does not end on a published page in one hop")
        if r["source"].rstrip("/") + "/" in pub:
            raise Stop(f"redirect {r['source']} would hide a published page")
    for s, d in docs.items():
        if d["status"] != "published":
            continue
        ids = {a for _, _, _, a in anchors(d["data"].get("body") or [])}
        for b in d["data"].get("body") or []:
            for md in b.get("markDefs") or []:
                h = md.get("href") or ""
                if md.get("_type") != "link":
                    continue
                if h.startswith("#"):
                    if h[1:] not in ids:
                        raise Stop(f"{s}: link {h} has no heading with that id on the page")
                    continue
                n = norm_href(h, path_of(s))
                if n and (n[0] in srcs or (n[0] in every and n[0] not in pub)):
                    raise Stop(f"{s}: link {h} points to a redirect or to a page that is not published")
                if n and n[1] and n[0] in pub:
                    other = docs[slug_of(n[0])]["data"].get("body") or []
                    if n[1][1:] not in {a for _, _, _, a in anchors(other)}:
                        raise Stop(f"{s}: link {h} has no heading with that id on {n[0]}")


def write_target(export_dir, out_dir, man, docs, menu, redirects, draft_path):
    if os.path.exists(out_dir):
        raise Stop(f"{out_dir} exists; choose a new folder")
    shutil.copytree(export_dir, out_dir)
    for e in man["docs"]:
        p = os.path.join(out_dir, e["file"])
        full = json.load(open(p, encoding="utf-8"))
        full["item"] = docs[e["slug"]]
        with open(p, "w", encoding="utf-8") as f:
            f.write(json.dumps(full, ensure_ascii=False, indent=1, sort_keys=True))
    menus = json.load(open(os.path.join(out_dir, "menus.json"), encoding="utf-8"))
    for m in menus:
        if m["summary"]["name"] == MENU:
            m["menu"] = menu
    json.dump(menus, open(os.path.join(out_dir, "menus.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(redirects, open(os.path.join(out_dir, "redirects.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    man = dict(man, built_by="regroup.py", built_from=os.path.abspath(export_dir), draft=os.path.abspath(draft_path))
    json.dump(man, open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def main(argv):
    a = {}
    i = 1
    while i < len(argv):
        a[argv[i].lstrip("-").replace("-", "_")] = argv[i + 1]
        i += 2
    if not argv or argv[0] != "build" or not {"from", "draft", "out"} <= set(a):
        raise SystemExit(__doc__)
    draft = json.load(open(a["draft"], encoding="utf-8"))
    hints_path = a.get("hints") or os.path.join(HERE, "..", "..", "..", "src", "_generated", "step-hints.json")
    hints = json.load(open(hints_path, encoding="utf-8")) if os.path.exists(hints_path) else {}
    try:
        man, docs, menu, redirects, report = build(a["from"], draft, hints)
    except Stop as e:
        print(f"STOP: {e}\nNothing was written.")
        return 1
    write_target(a["from"], a["out"], man, docs, menu, redirects, a["draft"])
    if a.get("report"):
        json.dump(report, open(a["report"], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    pub = sum(1 for d in docs.values() if d["status"] == "published")
    print(json.dumps({"published": pub, "unpublished_now": len(report["unpublished"]), "redirects": len(redirects),
                      "menu_items": len(menu["items"]), "dropped_blocks": len(report["dropped"]),
                      "links_changed": len(report["links"]), "titles": len(report["titles"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
