"""Tests for regroup.py and the restore order it relies on: python -m unittest test_regroup. No network."""
import copy
import json
import os
import tempfile
import unittest

import regroup
from regroup import Slugger, Stop, bake_hints, build, norm_href

TG = {"index": "t0", "g/host": "t1", "g/host/child": "t2", "g/intro": "t3", "g/other": "t4", "g/old": "t5"}


def blk(key, text, style="normal", li=None, href=None, level=None):
    b = {"_type": "block", "_key": key, "style": style, "markDefs": [], "children": [{"_type": "span", "_key": key + "s", "text": text, "marks": []}]}
    if li:
        b["listItem"], b["level"] = li, level or 1
    if href:
        b["markDefs"] = [{"_type": "link", "_key": key + "l", "href": href}]
        b["children"][0]["marks"] = [key + "l"]
    return b


def img(key, url="/x.png"):
    return {"_type": "image", "_key": key, "alt": "a", "asset": {"url": url}}


def doc(slug, body, status="published", title=None):
    return {"id": "id-" + slug.replace("/", "_"), "slug": slug, "status": status, "translationGroup": TG[slug], "draftRevisionId": None,
            "data": {"title": title or slug, "body": body, "legacy_source": f"src/{slug}.md"}, "seo": {}}


def site():
    return {
        "index": doc("index", [blk("a", "Home")]),
        "g/host": doc("g/host", [blk("k1", "Host intro."), blk("k2", "Host steps", "h2"), blk("k3", "Do this", li="number")]),
        "g/host/child": doc("g/host/child", [blk("k1", "Child intro to drop."), blk("k5", "Child part", "h2"),
                                             blk("k6", "Step one", li="number"), img("k7"),
                                             blk("k8", "back to host", href="/g/host/"), blk("k9", "rel", href="../../other/")]),
        "g/intro": doc("g/intro", [blk("i1", "Section intro.")]),
        "g/other": doc("g/other", [blk("o1", "See the child", href="https://university.etop.tech/g/host/child"),
                                   blk("o2", "Admin", href="https://university.etop.tech/_emdash/admin")]),
        "g/old": doc("g/old", [blk("x", "old")], status="draft"),
    }


def write_export(d, docs, redirects=()):
    os.makedirs(os.path.join(d, "docs"))
    man = {"origin": "test", "exported_at": "now", "complete": True, "docs": []}
    for s, it in docs.items():
        f = f"docs/{s.replace('/', '__')}.json"
        json.dump({"item": it, "_rev": "r"}, open(os.path.join(d, f), "w", encoding="utf-8"))
        man["docs"].append({"slug": s, "file": f})
    json.dump(man, open(os.path.join(d, "manifest.json"), "w", encoding="utf-8"))
    menu = {"id": "m", "name": "docs-sidebar", "items": [
        {"id": "m1", "parentId": None, "sortOrder": 0, "type": "page", "label": "Home", "referenceId": "t0", "customUrl": None},
        {"id": "m2", "parentId": None, "sortOrder": 1, "type": "custom", "label": "G", "customUrl": "#", "cssClasses": "sidebar-group"},
        {"id": "m3", "parentId": "m2", "sortOrder": 0, "type": "page", "label": "Overview", "referenceId": "t3", "customUrl": None}]}
    json.dump([{"summary": {"name": "docs-sidebar"}, "menu": menu}], open(os.path.join(d, "menus.json"), "w", encoding="utf-8"))
    json.dump(list(redirects), open(os.path.join(d, "redirects.json"), "w", encoding="utf-8"))


def draft(**over):
    d = {
        "menu": {"top": [{"slug": "index", "label": "Home"}],
                 "groups": [{"label": "Fix a problem", "pages": [{"slug": "g/host", "label": "Host"}, {"slug": "g/other", "label": "Other"}]}]},
        "titles": {"g/host": "Host and child"},
        "merges": [{"host": "g/host", "parts": [
            {"from": "g/host"},
            {"from": "g/host/child", "heading": "Child", "drop": {"k1": {"why": "repeated intro", "text": "Child intro to drop."}}}]}],
        "merged": {"g/host/child": {"host": "g/host", "why": "short"}},
        "retire": {"g/intro": {"to": "/topics/fix-a-problem/", "why": "section intro"}},
        "redirect_fix": {"/g/old": "/topics/fix-a-problem/"},
        "unlisted": [],
    }
    d.update(over)
    return d


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.exp = os.path.join(self.tmp, "exp")
        write_export(self.exp, site(), [{"source": "/g/old", "destination": "/g/intro/", "type": 301, "enabled": True}])

    def run_build(self, d=None, hints=None):
        return build(self.exp, d or draft(), hints)

    def test_merge_order_heading_drop_and_title(self):
        _, docs, _, _, rep = self.run_build()
        body = docs["g/host"]["data"]["body"]
        texts = [regroup.block_text(b) if b["_type"] == "block" else b["_type"] for b in body]
        self.assertEqual(texts, ["Host intro.", "Host steps", "Do this", "Child", "Child part", "Step one", "image", "back to host", "rel"])
        self.assertEqual(body[3]["style"], "h2")
        self.assertEqual(body[4]["style"], "h3", "the child's own H2 goes one level down under the new section heading")
        self.assertEqual(len({b["_key"] for b in body}), len(body), "keys stay unique")
        self.assertEqual(docs["g/host"]["data"]["title"], "Host and child")
        self.assertEqual(rep["dropped"][0]["why"], "repeated intro")
        self.assertNotIn("_from", json.dumps(docs["g/host"]["data"]))

    def test_links(self):
        _, docs, _, _, rep = self.run_build()
        body = docs["g/host"]["data"]["body"]
        back = next(b for b in body if regroup.block_text(b) == "back to host")
        self.assertEqual(back["markDefs"], [], "a link to the page itself becomes plain text")
        self.assertEqual(back["children"][0]["marks"], [])
        rel = next(b for b in body if regroup.block_text(b) == "rel")
        self.assertEqual(rel["markDefs"][0]["href"], "/g/other/", "a relative link in moved text is made a site path")
        other = docs["g/other"]["data"]["body"]
        self.assertEqual(other[0]["markDefs"][0]["href"], "/g/host/#child", "a link to a merged page goes to its section")
        self.assertEqual(other[1]["markDefs"][0]["href"], "https://university.etop.tech/_emdash/admin", "other links stay as they are")

    def test_unpublish_redirects_menu(self):
        _, docs, menu, red, rep = self.run_build()
        self.assertEqual(docs["g/host/child"]["status"], "draft")
        self.assertEqual(docs["g/intro"]["status"], "draft")
        self.assertIn("g/host/child", docs, "retire and merge never delete a page")
        byr = {r["source"]: r["destination"] for r in red}
        self.assertEqual(byr, {"/g/host/child": "/g/host/", "/g/intro": "/topics/fix-a-problem/", "/g/old": "/topics/fix-a-problem/"})
        labels = [(i["label"], i["parentId"]) for i in menu["items"]]
        self.assertEqual(labels, [("Home", None), ("Fix a problem", None), ("Host", "new-g01"), ("Other", "new-g01")])

    def test_stops(self):
        d = draft()
        d["merges"][0]["parts"][1]["drop"] = {}
        d["merges"][0]["parts"][1]["blocks"] = ["k5", "k8"]
        with self.assertRaisesRegex(Stop, r"neither placed nor dropped: \['k1', 'k9'\]"):
            self.run_build(d)
        d = draft()
        d["merges"][0]["parts"][1]["drop"]["k1"]["text"] = "Something else"
        with self.assertRaisesRegex(Stop, "changed"):
            self.run_build(d)
        d = draft(redirect_fix={"/g/old": "/g/intro/"})
        with self.assertRaisesRegex(Stop, "one hop"):
            self.run_build(d)
        d = draft()
        d["menu"]["groups"][0]["pages"].append({"slug": "g/intro", "label": "Intro"})
        with self.assertRaisesRegex(Stop, "menu lists pages that go"):
            self.run_build(d)
        d = draft()
        d["menu"]["groups"][0]["pages"].pop()
        with self.assertRaisesRegex(Stop, "in no group"):
            self.run_build(d)

    def test_stops_on_unsafe_drafts(self):
        d = draft()
        d["merges"][0]["parts"].pop(0)
        with self.assertRaisesRegex(Stop, "host page is not in its own parts"):
            self.run_build(d)
        d = draft()
        del d["merges"][0]["parts"][1]["drop"]["k1"]["text"]
        with self.assertRaisesRegex(Stop, "no expected text"):
            self.run_build(d)
        d = draft()
        d["merges"][0]["parts"][1]["box"] = [["caution", ["k6", "k1"]]]
        with self.assertRaisesRegex(Stop, "does not start and end on placed blocks"):
            self.run_build(d)
        d = draft()
        d["merges"][0]["parts"][1]["heading"] = "Renamed"
        with self.assertRaisesRegex(Stop, "no heading with that id"):
            # g/other links to /g/host/#child, which a renamed section no longer has
            from regroup import check
            man, docs, menu, red, _ = self.run_build()
            docs["g/host"]["data"]["body"] = [b for b in docs["g/host"]["data"]["body"] if regroup.block_text(b) != "Child"]
            check(docs, red, menu, draft())

    def test_section_link_when_the_first_part_has_no_heading(self):
        d = draft()
        d["merges"][0]["parts"][1] = {"from": "g/host/child", "blocks": ["k1", "k1"]}
        d["merges"][0]["parts"].append({"from": "g/host/child", "blocks": ["k5", "k9"], "heading": "Child"})
        _, docs, _, _, _ = self.run_build(d)
        self.assertEqual(docs["g/other"]["data"]["body"][0]["markDefs"][0]["href"], "/g/host/#child")

    def test_toc_and_box(self):
        d = draft()
        d["merges"][0]["toc"] = "auto"
        d["merges"][0]["parts"][1]["box"] = [["caution", ["k6"]]]
        d["merges"][0]["parts"].append({"from": "g/host/child", "blocks": ["k9", "k9"], "heading": "Third"})
        d["merges"][0]["parts"][1]["blocks"] = ["k1", "k8"]
        d["merges"][0]["parts"].insert(1, {"from": "g/host", "blocks": ["k3", "k3"], "heading": "Fourth"})
        d["merges"][0]["parts"][0]["blocks"] = ["k1", "k2"]
        _, docs, _, _, rep = self.run_build(d)
        body = docs["g/host"]["data"]["body"]
        types = [b["_type"] for b in body]
        i = types.index("asideStart")
        self.assertEqual(body[i]["variant"], "caution")
        self.assertEqual(regroup.block_text(body[i + 1]), "Step one")
        self.assertEqual(types[i + 2], "asideEnd")
        toc = [b for b in body if b.get("listItem") == "bullet" and (b.get("markDefs") or [{}])[0].get("href", "").startswith("#")]
        self.assertEqual(len(toc), 4, "more than 3 sections: a list of links to them")

    def test_write_target_is_an_export_restore_can_read(self):
        man, docs, menu, red, _ = self.run_build()
        out = os.path.join(self.tmp, "target")
        regroup.write_target(self.exp, out, man, docs, menu, red, "draft.json")
        from restore import load_export
        _, d2, m2, r2 = load_export(out)
        self.assertEqual(d2["g/host/child"]["status"], "draft")
        self.assertEqual(len(m2["items"]), 4)
        self.assertEqual(len(r2), 3)
        with self.assertRaises(Stop):
            regroup.write_target(self.exp, out, man, docs, menu, red, "draft.json")


class Helpers(unittest.TestCase):
    def test_slugger_matches_github_slugger(self):
        s = Slugger()
        self.assertEqual(s.slug("Step 2: Check What’s Using Your Resources"), "step-2-check-whats-using-your-resources")
        self.assertEqual(s.slug("When to Contact eTop"), "when-to-contact-etop")
        self.assertEqual(s.slug("OneDrive folder backup (Known Folder Move)"), "onedrive-folder-backup-known-folder-move")
        self.assertEqual(s.slug("When to Contact eTop"), "when-to-contact-etop-1")

    def test_bake_hints_keeps_a_screenshot_in_its_step(self):
        body = [blk("a", "one", li="number"), img("b")]
        out = bake_hints(body, {"b": ["image", 1]})
        self.assertTrue(out[1]["listContinuation"])
        self.assertEqual(out[1]["level"], 1)
        self.assertNotIn("listContinuation", body[1], "the input is not changed")
        self.assertNotIn("listContinuation", bake_hints([blk("p", "para"), img("b")], {"b": ["image", 1]})[1])

    def test_norm_href(self):
        self.assertEqual(norm_href("../../microsoft-authenticator/", "/a/b/c/"), ("/a/microsoft-authenticator/", ""))
        self.assertEqual(norm_href("https://university.etop.tech/x/y#z", "/"), ("/x/y/", "#z"))
        self.assertIsNone(norm_href("mailto:a@b", "/"))
        self.assertIsNone(norm_href("https://example.com/x", "/"))


class FakeCms:
    """Enough of cms.Cms for restore(): an in-memory site that records each write in order."""

    def __init__(self, docs, redirects, menu_items):
        self.origin = "fake"
        self.docs = copy.deepcopy(docs)
        self.red = {r["source"]: dict(r, id="r" + r["source"]) for r in redirects}
        self.menu_items = copy.deepcopy(menu_items)
        self.calls = []

    def list_docs(self):
        return [{"slug": s, "id": d["id"], "status": d["status"], "translationGroup": d["translationGroup"]} for s, d in self.docs.items()], None

    def get_doc(self, id_):
        d = next(x for x in self.docs.values() if x["id"] == id_)
        return {"item": copy.deepcopy(d), "_rev": "r"}

    def menu(self, name):
        return {"items": copy.deepcopy(self.menu_items)}

    def redirects(self):
        return list(copy.deepcopy(self.red).values())

    def call(self, method, path, body=None):
        self.calls.append((method, path))
        if path == "/redirects" and method == "POST":
            self.red[body["source"]] = dict(body, id="r" + body["source"])
        elif path.startswith("/redirects/") and method == "PUT":
            src = next(s for s, r in self.red.items() if r["id"] == path.split("/redirects/")[1])
            self.red[src].update(body)
        elif path.startswith("/redirects/") and method == "DELETE":
            src = next(s for s, r in self.red.items() if r["id"] == path.split("/redirects/")[1])
            del self.red[src]
        elif path.endswith("/unpublish"):
            next(d for d in self.docs.values() if d["id"] == path.split("/")[3])["status"] = "draft"
        elif path.endswith("/publish"):
            next(d for d in self.docs.values() if d["id"] == path.split("/")[3])["status"] = "published"
        elif method == "PUT" and path.startswith("/content/docs/"):
            next(d for d in self.docs.values() if d["id"] == path.split("/")[3])["data"] = body["data"]
        elif path.startswith("/menus/") and method == "DELETE":
            self.menu_items = [i for i in self.menu_items if i["id"] != path.rsplit("/", 1)[1]]
        elif path.startswith("/menus/") and method == "POST":
            it = dict(body, id=f"n{len(self.calls)}")
            self.menu_items.append(it)
            return {"item": it}
        return {}


class RestoreOrder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.exp = os.path.join(self.tmp, "exp")
        write_export(self.exp, site(), [{"source": "/g/old", "destination": "/g/intro/", "type": 301, "enabled": True}])
        man, docs, menu, red, _ = build(self.exp, draft())
        self.target = os.path.join(self.tmp, "target")
        regroup.write_target(self.exp, self.target, man, docs, menu, red, "d")
        from restore import load_export
        _, self.before_docs, self.before_menu, self.before_red = load_export(self.exp)

    def fake(self):
        return FakeCms(self.before_docs, self.before_red, self.before_menu["items"])

    def test_redirect_goes_in_before_the_page_is_unpublished(self):
        from restore import restore
        cms = self.fake()
        rc = restore(cms, {"from": self.target, "dry_run": False, "log": None}, log=lambda *a: None)
        self.assertEqual(rc, 0)
        i_red = cms.calls.index(("POST", "/redirects"))
        i_unpub = next(i for i, c in enumerate(cms.calls) if c[1].endswith("/unpublish"))
        self.assertLess(i_red, i_unpub)
        self.assertEqual(cms.docs["g/host/child"]["status"], "draft")
        self.assertEqual(cms.red["/g/old"]["destination"], "/topics/fix-a-problem/")

    def test_no_unpublish_without_the_redirect(self):
        from restore import restore
        cms = self.fake()
        real = cms.call

        def no_redirect_writes(method, path, body=None):
            if path.startswith("/redirects") and method != "GET":
                cms.calls.append((method, path))
                return {}
            return real(method, path, body)
        cms.call = no_redirect_writes
        rc = restore(cms, {"from": self.target, "dry_run": False, "log": None}, log=lambda *a: None)
        self.assertEqual(rc, 1, "pages whose redirect is missing fail")
        self.assertEqual(cms.docs["g/host/child"]["status"], "published")
        self.assertEqual(cms.docs["g/intro"]["status"], "published")

    def test_redirect_read_back_with_a_final_slash(self):
        from restore import restore
        cms = self.fake()
        real = cms.redirects
        cms.redirects = lambda: [dict(r, source=r["source"] + "/") for r in real()]
        rc = restore(cms, {"from": self.target, "dry_run": False, "log": None, "pages": "g/host,g/host/child"}, log=lambda *a: None)
        self.assertEqual(rc, 0)
        self.assertEqual(cms.docs["g/host/child"]["status"], "draft")

    def test_pages_stage_brings_only_their_redirects(self):
        from restore import restore
        cms = self.fake()
        restore(cms, {"from": self.target, "dry_run": False, "log": None, "pages": "g/host,g/host/child"}, log=lambda *a: None)
        self.assertEqual(set(cms.red), {"/g/old", "/g/host/child"})
        self.assertEqual(cms.red["/g/old"]["destination"], "/g/intro/", "other redirects wait for the full run")
        self.assertEqual(cms.docs["g/host/child"]["status"], "draft")
        self.assertEqual(cms.docs["g/intro"]["status"], "published")

    def test_undo_puts_everything_back(self):
        from restore import menu_tree, restore
        cms = self.fake()
        restore(cms, {"from": self.target, "dry_run": False, "log": None}, log=lambda *a: None)
        rc = restore(cms, {"from": self.exp, "dry_run": False, "log": None}, log=lambda *a: None)
        self.assertEqual(rc, 0)
        for s, d in self.before_docs.items():
            self.assertEqual(cms.docs[s]["status"], d["status"], s)
            self.assertEqual(cms.docs[s]["data"], d["data"], s)
        self.assertEqual({k: v["destination"] for k, v in cms.red.items()}, {"/g/old": "/g/intro/"})
        ref = {d["translationGroup"]: s for s, d in self.before_docs.items()}
        self.assertEqual(menu_tree(cms.menu_items, ref), menu_tree(self.before_menu["items"], ref))


if __name__ == "__main__":
    unittest.main()
