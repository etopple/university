"""Read-only snapshot of a University site's public pages, for before/after compares.

  python snapshot.py --site https://<host> --out snap.json [--slugs export_dir]

For each page in the sitemap (plus each slug in an export, if given) it records:
status, <title>, the main content text, images (src, alt), links (text, href),
headings, the number of list items, note boxes, collapsible sections, tables and
code blocks. It also records the sidebar menu (labels and links, in order) from
the home page. GET requests only, one at a time.
"""
import argparse
import json
import re
import subprocess
import time
from html import unescape
from html.parser import HTMLParser

UA = "Mozilla/5.0 (eTop University check)"


def fetch(url):
    """GET with curl (Windows schannel needs --ssl-no-revoke). Returns (status, final_url, body)."""
    out = subprocess.run(["curl", "-s", "--ssl-no-revoke", "-A", UA, "-L", "--max-redirs", "5",
                          "-w", "\n__META__%{http_code} %{url_effective} %{num_redirects}", url],
                         capture_output=True, timeout=60)
    text = out.stdout.decode("utf-8", "replace")
    body, _, meta = text.rpartition("\n__META__")
    code, final, nred = meta.split(" ")
    return int(code), final, body, int(nred)


def first_hop(url):
    out = subprocess.run(["curl", "-s", "--ssl-no-revoke", "-A", UA, "-o", "NUL" if subprocess.os.name == "nt" else "/dev/null",
                          "-w", "%{http_code} %{redirect_url}", url], capture_output=True, timeout=60)
    code, _, loc = out.stdout.decode().partition(" ")
    return int(code), loc.strip()


class Page(HTMLParser):
    VOID = {"img", "br", "hr", "meta", "link", "input", "source", "wbr", "col", "area", "base", "embed", "param", "track"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.in_main = 0
        self.in_nav = 0
        self.title = ""
        self._title = False
        self.text, self.images, self.links, self.headings = [], [], [], []
        self.counts = {"li": 0, "ol_li": 0, "aside": 0, "details": 0, "table": 0, "pre": 0, "img": 0}
        self.menu = []
        self._a = None
        self._h = None
        self._sum = None
        self._lists = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag == "title":
            self._title = True
        if tag == "div" and "sl-markdown-content" in cls.split() and not self.in_main:
            self.in_main = 1
            self.stack.append("MAIN")
            return
        if tag == "nav" and a.get("aria-label") == "Main":
            self.in_nav = 1
            self.stack.append("NAV")
            return
        if tag not in self.VOID:
            self.stack.append(tag)
        if self.in_nav:
            if tag == "a":
                self._a = {"href": a.get("href"), "text": ""}
            if tag == "summary":
                self._sum = ""
            return
        if not self.in_main:
            return
        if tag in ("ol", "ul"):
            self._lists.append(tag)
        if tag == "li":
            self.counts["li"] += 1
            if self._lists and self._lists[-1] == "ol":
                self.counts["ol_li"] += 1
        if tag == "aside":
            self.counts["aside"] += 1
        if tag in ("details", "table", "pre"):
            self.counts[tag] += 1
        if tag == "img":
            self.counts["img"] += 1
            self.images.append({"src": a.get("src"), "alt": a.get("alt")})
        if tag == "a":
            self._a = {"href": a.get("href"), "text": ""}
        if re.fullmatch(r"h[1-6]", tag):
            self._h = {"level": tag, "text": ""}
        if tag in ("p", "li", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td", "th", "summary", "pre"):
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._title = False
        if self.in_nav:
            if tag == "a" and self._a is not None:
                self.menu.append({"type": "link", "label": " ".join(self._a["text"].split()), "href": self._a["href"]})
                self._a = None
            if tag == "summary" and self._sum is not None:
                self.menu.append({"type": "group", "label": " ".join(self._sum.split())})
                self._sum = None
        if self.in_main:
            if tag in ("ol", "ul") and self._lists:
                self._lists.pop()
            if tag == "a" and self._a is not None:
                self.links.append({"text": " ".join(self._a["text"].split()), "href": self._a["href"]})
                self._a = None
            if self._h is not None and tag == self._h["level"]:
                self.headings.append(self._h["level"] + " " + " ".join(self._h["text"].split()))
                self._h = None
        if tag in self.VOID:
            return
        # pop to the matching tag
        while self.stack:
            t = self.stack.pop()
            if t == "MAIN":
                self.in_main = 0
                break
            if t == "NAV":
                self.in_nav = 0
                break
            if t == tag:
                break

    def handle_data(self, data):
        if self._title:
            self.title += data
        if self.in_nav:
            if self._a is not None:
                self._a["text"] += data
            if self._sum is not None:
                self._sum += data
            return
        if not self.in_main:
            return
        self.text.append(data)
        if self._a is not None:
            self._a["text"] += data
        if self._h is not None:
            self._h["text"] += data


def parse(body):
    p = Page()
    p.feed(body)
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(p.text))
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    return {"title": " ".join(p.title.split()), "lines": lines, "images": p.images, "links": p.links,
            "headings": p.headings, "counts": p.counts, "menu": p.menu}


def sitemap_paths(site):
    paths = []
    code, _, body, _ = fetch(site + "/sitemap.xml")
    locs = re.findall(r"<loc>([^<]+)</loc>", body)
    for loc in locs:
        if loc.endswith(".xml"):
            _, _, sub, _ = fetch(loc)
            paths += [re.sub(r"^https?://[^/]+", "", u) for u in re.findall(r"<loc>([^<]+)</loc>", sub)]
        else:
            paths.append(re.sub(r"^https?://[^/]+", "", loc))
    return paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--slugs", help="export dir; also snapshot every published slug in it")
    ap.add_argument("--extra", default="", help="comma-separated extra paths")
    a = ap.parse_args()
    site = a.site.rstrip("/")
    paths = sitemap_paths(site)
    sitemap = list(paths)
    if a.slugs:
        man = json.load(open(a.slugs + "/manifest.json", encoding="utf-8"))
        for d in man["docs"]:
            p = "/" if d["slug"] == "index" else "/" + d["slug"] + "/"
            if p not in paths:
                paths.append(p)
    for p in filter(None, a.extra.split(",")):
        if p not in paths:
            paths.append(p)
    pages = {}
    for i, p in enumerate(paths):
        code, final, body, nred = fetch(site + p)
        rec = {"status": code, "final": re.sub(r"^https?://[^/]+", "", final), "redirects": nred}
        if code == 200 and "<html" in body[:2000].lower():
            rec.update(parse(body))
        pages[p] = rec
        time.sleep(0.05)
    menu = pages.get("/", {}).get("menu")
    for r in pages.values():
        r.pop("menu", None)
    json.dump({"site": site, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "sitemap": sitemap, "menu": menu, "pages": pages},
              open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    bad = {p: r["status"] for p, r in pages.items() if r["status"] != 200}
    print(f"{site}: {len(pages)} pages ({len(sitemap)} in sitemap), non-200: {bad}")


if __name__ == "__main__":
    main()
