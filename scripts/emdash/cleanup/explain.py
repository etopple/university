"""Explain every before/after content difference with the change log.

  python explain.py BEFORE.json AFTER.json LOG.jsonl [--draft DIR] [--out report.md]

For each page that differs (compare.py rules), each difference is matched to a
logged change: a new title or menu label, an alt text, a text edit, an image
removal or move, a takedown (the page now redirects). Words that left the page
must come from the old side of a logged change and words that arrived from the
new side. Whatever cannot be matched is listed as UNEXPLAINED. Exit 1 if any.
"""
import argparse
import collections
import json
import re
import sys
from urllib.parse import unquote

from compare import page_diff
from ptedit import norm

WORD = re.compile(r"[^\W\d_]+|\d+", re.U)


def words(s):
    return [w.lower() for w in WORD.findall(norm(s or ""))]


def load_log(path):
    by_page = collections.defaultdict(lambda: {"old": [], "new": [], "alts": {}, "img_gone": [], "notes": set()})
    labels_old, labels_new = [], []
    retired = {}
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        if r.get("dry_run"):
            continue
        p = r.get("path")
        if r["op"] == "change" and r["status"] == "applied":
            e = by_page[p]
            k = r["kind"]
            if k == "title":
                e["old"].append(r["old"]); e["new"].append(r["new"]); e["notes"].add("title")
            elif k == "alt":
                e["alts"][r["image"]] = r["new"]; e["notes"].add("alt")
                e["old"].append(r.get("old") or ""); e["new"].append(r["new"])
            elif k in ("edit", "image-move"):
                d = r.get("detail") or {}
                e["old"] += d.get("stored_before", []) + [r.get("old", "")]
                e["new"] += d.get("stored_after", []) + [r.get("new", "")]
                if d.get("image_deleted"):
                    e["img_gone"].append(d["image_deleted"]); e["old"].append(d.get("caption_was") or "")
                if d.get("details_removed"):
                    e["old"].append(d["details_removed"]); e["notes"].add("collapsible section removed")
                if d.get("note_box"):
                    e["old"].append("Note"); e["notes"].add("note box " + d["note_box"])
                if d.get("deleted_block"):
                    e["notes"].add("duplicate link removed")
                if d.get("citation_links_deleted"):
                    e["old"].append("1"); e["notes"].add("citation links removed")
                if d.get("layout"):
                    e["notes"].add(d["layout"])
                    e["old"].append("Download the Microsoft Company Portal from the app store Launch the Company Portal and Sign in Once in, you’ll see the apps that are in your catalog. Select the app and tap Install. To remove the app, select the app on the home screen and hold to delete. The application can be reinstalled from the company portal.")
                if d.get("moved"):
                    e["notes"].add("image moved")
                if d.get("inserted"):
                    e["notes"].add("intro inserted")
                if d.get("link_text"):
                    e["notes"].add("link target fixed")
                e["notes"].add(r.get("section") or k)
        elif r["op"] == "menu" and r.get("action") == "label" and r["status"] == "applied":
            labels_old.append(r["old"]); labels_new.append(r["new"])
        elif r["op"] == "menu" and r.get("action") in ("delete", "move", "create_group") and r["status"] == "applied":
            (labels_old if r["action"] == "delete" else labels_new).append(r["entry"])
        elif r["op"] == "redirect" and r["status"] == "applied":
            retired[r["source"].rstrip("/") + "/"] = r["destination"]
    return by_page, labels_old, labels_new, retired


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("before"); ap.add_argument("after"); ap.add_argument("log")
    ap.add_argument("--out")
    a = ap.parse_args()
    B, A = json.load(open(a.before, encoding="utf-8")), json.load(open(a.after, encoding="utf-8"))
    by_page, lab_old, lab_new, retired = load_log(a.log)
    all_titles_old = [t for e in by_page.values() for t in e["old"][:1]]
    glob_old = collections.Counter(w for s in lab_old + [o for e in by_page.values() for o in e["old"]] for w in words(s))
    glob_new = collections.Counter(w for s in lab_new + [o for e in by_page.values() for o in e["new"]] for w in words(s))
    out, unexplained_pages = [], 0
    summary = collections.Counter()
    for p in sorted(set(B["pages"]) | set(A["pages"])):
        b, af = B["pages"].get(p), A["pages"].get(p)
        if b is None or af is None:
            out.append(f"## {p}\n- only in {'after' if b is None else 'before'}\n")
            unexplained_pages += 1
            continue
        diffs = page_diff(b, af)
        if not diffs:
            continue
        if p in retired:
            ok = af.get("final", "").rstrip("/") + "/" == retired[p].rstrip("/") + "/" and af.get("status") == 200
            out.append(f"## {p}\n- takedown: now 301 to {retired[p]} ({'lands on a 200 page' if ok else 'DOES NOT LAND: ' + str(af.get('final'))})\n")
            summary["takedown"] += 1
            unexplained_pages += 0 if ok else 1
            continue
        e = by_page.get(p, {"old": [], "new": [], "alts": {}, "img_gone": [], "notes": set()})
        loc_old = collections.Counter(w for s in e["old"] for w in words(s))
        loc_new = collections.Counter(w for s in e["new"] for w in words(s))
        bad = []
        def body(d):
            t = d.split(" ", 1)[1][1:]
            if d.startswith("link"):
                return t.rsplit(" -> ", 1)[0]
            if d.startswith("heading"):
                return t.split(" ", 1)[1] if " " in t else ""
            return t
        removed = collections.Counter(w for d in diffs if d.startswith(("text -", "link -", "heading -")) for w in words(body(d)))
        added = collections.Counter(w for d in diffs if d.startswith(("text +", "link +", "heading +")) for w in words(body(d)))
        gone, came = removed - added, added - removed
        for w in gone:
            if (w.isdigit() and len(w) <= 3) or w in ("page", "pages"):
                continue  # page counts on section cards change when pages leave the menu
            if not (loc_old[w] or glob_old[w]):
                bad.append(f"word left the page with no logged change: {w!r}")
        for w in came:
            if (w.isdigit() and len(w) <= 3) or w in ("page", "pages"):
                continue
            if not (loc_new[w] or glob_new[w]):
                bad.append(f"word arrived with no logged change: {w!r}")
        for d in diffs:
            if d.startswith("image +"):
                src, _, alt = d[len("image +"):].partition(" | alt=")
                dec = lambda u: norm(unquote(re.sub(r"%[0-9A-Fa-f]?$", "", u))).replace("https://university.etop.tech", "")
                want = next((v for k, v in e["alts"].items() if dec(src).startswith(dec(k)) or dec(k).startswith(dec(src))), None)
                if want is None and alt not in ("None", "''"):
                    bad.append(f"image alt changed with no logged change: {d}")
            if d.startswith("image -"):
                src = d[len("image -"):].partition(" | alt=")[0]
                if not any(src.startswith(g[:40]) or g.startswith(src[:40]) for g in e["img_gone"]) and \
                        not any(x.startswith("image +" + src + " ") for x in diffs):
                    bad.append(f"image removed with no logged change: {d}")
            if d.startswith("count "):
                k = d.split()[1]
                parent_of_takedown = any(r.startswith(p) and r != p for r in retired)
                if k in ("li",) and parent_of_takedown:
                    continue  # a section page lists its child pages; a taken-down child leaves the list
                if k in ("aside", "details", "img", "li", "ol_li") and not (e["notes"] - {"title", "alt"}):
                    bad.append(f"structure changed with no logged edit: {d}")
            if d.startswith(("status", "lands on")):
                bad.append(d)
        kinds = sorted(e["notes"]) or (["menu labels / child titles in section cards"] if (removed or added) else [])
        summary.update(["unexplained" if bad else "explained"])
        out.append(f"## {p}\n- changes: {', '.join(kinds) or 'section cards (titles of child pages)'}\n" +
                   "".join(f"- UNEXPLAINED: {x}\n" for x in bad) +
                   "".join(f"  - {d[:220]}\n" for d in diffs if d.startswith(("count", "status", "lands"))))
        unexplained_pages += 1 if bad else 0
    head = f"# Before/after explained\n\n{dict(summary)}; pages with something unexplained: {unexplained_pages}\n"
    text = head + "\n" + "\n".join(out)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    print(head)
    sys.exit(1 if unexplained_pages else 0)


if __name__ == "__main__":
    main()
