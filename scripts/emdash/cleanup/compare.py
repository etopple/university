"""Compare two snapshots (snapshot.py) page by page, on content only.

  python compare.py A.json B.json [--out report.md]

For each page in A: status, title, main text lines (as a diff), images, links,
headings, and the counts of list items, numbered steps, note boxes, collapsible
sections, tables, code blocks and images. Layout (menu HTML, header, footer) is
not compared.
"""
import argparse
import difflib
import json


def page_diff(a, b):
    out = []
    if a.get("status") != b.get("status"):
        out.append(f"status {a.get('status')} -> {b.get('status')}")
    if a.get("final") != b.get("final"):
        out.append(f"lands on {a.get('final')} -> {b.get('final')}")
    if a.get("title") != b.get("title"):
        out.append(f"title {a.get('title')!r} -> {b.get('title')!r}")
    for k in ("li", "ol_li", "aside", "details", "table", "pre", "img"):
        x, y = (a.get("counts") or {}).get(k), (b.get("counts") or {}).get(k)
        if x != y:
            out.append(f"count {k} {x} -> {y}")
    if a.get("headings") != b.get("headings"):
        for ln in difflib.unified_diff(a.get("headings") or [], b.get("headings") or [], lineterm="", n=0):
            if ln[:1] in "+-" and ln[:3] not in ("+++", "---"):
                out.append("heading " + ln)
    ia = [(i.get("src"), i.get("alt")) for i in a.get("images") or []]
    ib = [(i.get("src"), i.get("alt")) for i in b.get("images") or []]
    if ia != ib:
        for ln in difflib.unified_diff([f"{s} | alt={t!r}" for s, t in ia], [f"{s} | alt={t!r}" for s, t in ib], lineterm="", n=0):
            if ln[:1] in "+-" and ln[:3] not in ("+++", "---"):
                out.append("image " + ln)
    la = [f"{x['text']} -> {x['href']}" for x in a.get("links") or []]
    lb = [f"{x['text']} -> {x['href']}" for x in b.get("links") or []]
    if la != lb:
        for ln in difflib.unified_diff(la, lb, lineterm="", n=0):
            if ln[:1] in "+-" and ln[:3] not in ("+++", "---"):
                out.append("link " + ln)
    ta, tb = a.get("lines") or [], b.get("lines") or []
    if ta != tb:
        for ln in difflib.unified_diff(ta, tb, lineterm="", n=0):
            if ln[:1] in "+-" and ln[:3] not in ("+++", "---"):
                out.append("text " + ln)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--out")
    ap.add_argument("--only", help="comma-separated paths")
    x = ap.parse_args()
    A, B = json.load(open(x.a, encoding="utf-8")), json.load(open(x.b, encoding="utf-8"))
    only = set(filter(None, (x.only or "").split(",")))
    lines = [f"# Content compare\n\nA: {A['site']} ({A['at']})  \nB: {B['site']} ({B['at']})\n"]
    same = changed = 0
    for p in sorted(set(A["pages"]) | set(B["pages"])):
        if only and p not in only:
            continue
        a, b = A["pages"].get(p), B["pages"].get(p)
        if a is None or b is None:
            lines.append(f"## {p}\n- only in {'B' if a is None else 'A'}\n")
            changed += 1
            continue
        d = page_diff(a, b)
        if d:
            changed += 1
            lines.append(f"## {p}\n" + "\n".join("- " + ln for ln in d) + "\n")
        else:
            same += 1
    sa, sb = set(A.get("sitemap") or []), set(B.get("sitemap") or [])
    lines.append(f"\nSitemap: {len(sa)} -> {len(sb)}; removed {sorted(sa - sb)}; added {sorted(sb - sa)}\n")
    lines.append(f"\n{same} pages the same, {changed} with differences\n")
    text = "\n".join(lines)
    if x.out:
        open(x.out, "w", encoding="utf-8").write(text)
    print(text if not x.out else f"{same} same, {changed} differ -> {x.out}")


if __name__ == "__main__":
    main()
