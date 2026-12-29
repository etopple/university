"""Tests for the cleanup tool: python -m unittest test_cleanup (in this folder). No network."""
import unittest

import hostgate
from cms import Cms
from ptedit import Skip, block_text, replace_text, set_block_text

P = "https://university-emdash-preview.williampote.workers.dev"


def blk(key, *spans, style="normal", defs=()):
    return {"_type": "block", "_key": key, "style": style, "markDefs": list(defs),
            "children": [{"_type": "span", "_key": f"{key}s{i}", "text": t, "marks": list(m)} for i, (t, m) in enumerate(spans)]}


class HostGate(unittest.TestCase):
    def test_preview_writes_allowed(self):
        for m in ("PUT", "POST", "DELETE"):
            self.assertEqual(hostgate.check_write(P, m), P)
            self.assertEqual(hostgate.check_write(P + "/", m), P)

    def test_production_refused_by_default(self):
        for host in ("https://university.etop.tech", "https://www.university.etop.tech", "https://UNIVERSITY.etop.tech.",
                     "https://university.etop.tech:443", "https://university-emdash.williampote.workers.dev"):
            with self.assertRaises(hostgate.WriteRefused, msg=host):
                hostgate.check_write(host, "PUT")

    def test_production_allowed_only_with_flag(self):
        self.assertEqual(hostgate.check_write("https://university.etop.tech", "PUT", allow_production=True), "https://university.etop.tech")

    def test_other_hosts_always_refused(self):
        for host in ("https://example.com", "http://university-emdash-preview.williampote.workers.dev",
                     "https://university-emdash-preview.williampote.workers.dev.evil.com", P + ":8443"):
            with self.assertRaises(hostgate.WriteRefused, msg=host):
                hostgate.check_write(host, "POST", allow_production=True)

    def test_reads(self):
        self.assertEqual(hostgate.check_write("https://university.etop.tech", "GET"), "https://university.etop.tech")
        with self.assertRaises(hostgate.WriteRefused):
            hostgate.check_write("https://example.com", "GET")

    def test_client_refuses_before_any_request(self):
        sent = []

        class FakeTab:
            pass
        bh = {"list_tabs": lambda: [{"url": "https://university.etop.tech/_emdash/admin", "targetId": "t"}],
              "switch_tab": lambda t: None, "new_tab": lambda u: None, "wait_for_load": lambda: None}

        def js(expr):
            sent.append(expr)
            if expr == "location.origin":
                return "https://university.etop.tech"
            return '{"status":200,"text":"{\\"success\\":true,\\"data\\":{\\"role\\":50}}"}'
        bh["js"] = js
        c = Cms(bh, "https://university.etop.tech")
        n = len(sent)
        with self.assertRaises(hostgate.WriteRefused):
            c.call("PUT", "/content/docs/x", {"data": {}})
        with self.assertRaises(hostgate.WriteRefused):
            c.call("DELETE", "/menus/docs-sidebar/items/x")
        self.assertEqual(len(sent), n, "a refused write must not reach the browser")


class TextEdits(unittest.TestCase):
    def test_link_kept_when_link_text_changes(self):
        b = blk("a", ("eTop offers a ", []), ("password-manager.md", ["L"]), ("called Keeper.", []),
                defs=[{"_key": "L", "_type": "link", "href": "/pm/"}])
        body, _ = replace_text([b], "eTop offers a password-manager.mdcalled Keeper.", "eTop offers a password manager called Keeper.", "t")
        kids = [(c["text"], c["marks"]) for c in body[0]["children"]]
        self.assertEqual(kids, [("eTop offers a ", []), ("password manager", ["L"]), (" called Keeper.", [])])

    def test_whole_link_rewrite_keeps_target_and_drops_end_punctuation(self):
        b = blk("a", ("use ", []), ("how-to-hdb.md", ["L"]), defs=[{"_key": "L", "_type": "link", "href": "/hdb/"}])
        body, _ = replace_text([b], "use how-to-hdb.md", "use the Helpdesk Button.", "t")
        self.assertEqual([(c["text"], c["marks"]) for c in body[0]["children"]],
                         [("use ", []), ("the Helpdesk Button", ["L"]), (".", [])])

    def test_stray_backslash_paragraph_after_a_picture(self):
        body = [blk("a", ("Select Allow.", [])), {"_type": "image", "_key": "i", "asset": {"url": "/x.png"}}, blk("b", ("\\", []))]
        out, d = replace_text(body, "Select Allow. \\", "Select Allow.", "t")
        self.assertEqual([x["_key"] for x in out], ["a", "i"])

    def test_not_found_and_ambiguous_are_skipped(self):
        body = [blk("a", ("one two", [])), blk("b", ("one two", []))]
        with self.assertRaises(Skip):
            replace_text(body, "three", "x", "t")
        with self.assertRaises(Skip):
            replace_text(body, "one two", "x", "t")

    def test_line_break_kept_and_emoji_selector_removed(self):
        body = [blk("a", ("help.\n📧 Email: x", [])), blk("b", ("🗄️ Title 🗄️", []), style="h3")]
        out, _ = replace_text(body, "help. 📧 Email: x", "help. Email: x", "t")
        self.assertEqual(block_text(out[0]), "help.\nEmail: x")
        out, _ = replace_text(out, "🗄️ Title 🗄️", "Title", "t")
        self.assertEqual(block_text(out[1]), "Title")

    def test_rewrite_over_paragraphs(self):
        body = [blk("a", ("Hello.", [])), blk("b", ("Long letter.", [])), blk("c", ("Bye.", []))]
        out, d = replace_text(body, "Hello. Long letter. Bye.", "Short.", "t")
        self.assertEqual([block_text(x) for x in out], ["Short."])

    def test_rewrite_refused_over_a_picture(self):
        body = [blk("a", ("Hello there friend.", [])), {"_type": "image", "_key": "i", "asset": {"url": "/x.png"}}, blk("c", ("Bye now.", []))]
        with self.assertRaises(Skip):
            replace_text(body, "Hello there friend. Bye now.", "Short.", "t")

    def test_caption(self):
        body = [{"_type": "image", "_key": "i", "asset": {"url": "/x.png"}, "caption": "Old caption!"}]
        out, _ = replace_text(body, "Old caption!", "New caption.", "t")
        self.assertEqual(out[0]["caption"], "New caption.")

    def test_bold_kept(self):
        b = blk("a", ("Next Article:", ["strong"]), (" [Change the Default Application]", []))
        out = set_block_text(b, "Next article: Change the default app", "t")
        self.assertEqual([(c["text"], c["marks"]) for c in out["children"]],
                         [("Next article:", ["strong"]), (" Change the default app", [])])


class LinkTarget(unittest.TestCase):
    BAD = "https://x.example.com&#x20"

    def page(self, text):
        return [blk("a", (text, ["L"]), defs=[{"_type": "link", "_key": "L", "href": self.BAD}])]

    def test_text_and_target(self):
        from plan import h_text_and_link_target
        h = h_text_and_link_target("x.example.com&", "https://x.example.com")
        item = {"old": "Navigate to https://x.example.com&#x20;", "new": "Go to https://x.example.com"}
        for start in ("Navigate to https://x.example.com&#x20;", "Go to https://x.example.com"):
            body, detail = h(self.page(start), item, "t")
            self.assertEqual(body[0]["markDefs"][0]["href"], "https://x.example.com")
            self.assertEqual(block_text(body[0]), "Go to https://x.example.com")
        with self.assertRaises(Skip):
            h(self.page("Something else"), item, "t")


class ExactlyOnce(unittest.TestCase):
    """Review of PR 78 (P1-a, P1-b): a change applies only when the old text is there exactly once."""

    def img(self, caption):
        return {"_type": "image", "_key": "i", "asset": {"url": "https://x/a.png"}, "caption": caption}

    def test_overlapping_matches_skip(self):
        with self.assertRaises(Skip):
            replace_text([blk("a", ("Then go go go now", []))], "go go", "go", "t")
        with self.assertRaises(Skip):
            replace_text([blk("a", ("aaa", []))], "aa", "b", "t")

    def test_twice_in_text_does_not_fall_back_to_caption(self):
        body = [blk("a", ("Click Save.", [])), blk("b", ("Click Save.", [])), self.img("Click Save.")]
        with self.assertRaises(Skip):
            replace_text(body, "Click Save.", "Press Save.", "t")

    def test_once_in_text_and_once_in_caption_skips(self):
        body = [blk("a", ("Click Save.", [])), self.img("Click Save.")]
        with self.assertRaises(Skip):
            replace_text(body, "Click Save.", "Press Save.", "t")

    def test_caption_only_still_works(self):
        body, _ = replace_text([blk("a", ("Other text", [])), self.img("Click Save.")], "Click Save.", "Press Save.", "t")
        self.assertEqual(body[1]["caption"], "Press Save.")


SO = "/g/sophos/"
CF = "/g/cloudflare/"


def link_blk(key, text, href, list_item=None):
    b = blk(key, (text, ["L" + key]), defs=[{"_type": "link", "_key": "L" + key, "href": href}])
    if list_item:
        b["listItem"], b["level"] = list_item, 1
    return b


def links_of(b):
    defs = {d["_key"]: d["href"] for d in b.get("markDefs", [])}
    return [(c["text"], defs[m]) for c in b["children"] for m in c["marks"] if m in defs]


class Additions(unittest.TestCase):
    """Sophos Connect VPN answer (December 29): a callout, a second link and a menu order."""
    CALLOUT = {"section": "Add callout", "old": "This guide will demonstrate", "confidence": "certain",
               "new": "Use Sophos here. Otherwise use the Cloudflare Zero Trust guide.",
               "link_text": "Cloudflare Zero Trust guide", "href": CF, "variant": "note"}
    LINK = {"section": "Add link", "old": "Sophos Guide", "anchor_href": SO, "new": "Cloudflare Zero Trust guide",
            "href": CF, "confidence": "certain"}

    def draft(self, path, items, order=()):
        return {"titles": {"pages": {}, "menu": []}, "alt": {}, "edits": {path: items}, "retire": {},
                "menu_moves": [], "menu_order": list(order)}

    def test_callout(self):
        from plan import Already, Stop, h_insert_callout
        page = [blk("a", ("This guide will demonstrate how to use it.", [])), blk("b", ("Step", []))]
        body, _ = h_insert_callout(page, self.CALLOUT, "t")
        self.assertEqual([b["_type"] for b in body[:3]], ["asideStart", "block", "asideEnd"])
        self.assertEqual(body[0]["variant"], "note")
        self.assertEqual(block_text(body[1]), self.CALLOUT["new"])
        self.assertEqual(links_of(body[1]), [("Cloudflare Zero Trust guide", CF)])
        self.assertEqual(body[3:], page)
        with self.assertRaises(Already):
            h_insert_callout(body, self.CALLOUT, "t")
        for bad in ([blk("b", ("Step", []))],                                    # not found
                    [page[0], blk("c", ("This guide will demonstrate more.", []))],  # twice
                    [blk("b", ("Step", [])), page[0]]):                          # not first
            with self.assertRaises(Stop):
                h_insert_callout(bad, self.CALLOUT, "t")

    def test_add_link(self):
        from plan import Already, Stop, h_add_link_after
        page = [blk("p", ("See:", [])), link_blk("a", "Sophos Guide", SO + "", "bullet"), link_blk("z", "Other", "/x/", "bullet")]
        body, _ = h_add_link_after(page, self.LINK, "t")
        self.assertEqual([b["_key"] for b in body][:2] + [body[3]["_key"]], ["p", "a", "z"])
        self.assertEqual((body[2]["listItem"], body[2]["level"]), ("bullet", 1))
        self.assertEqual(links_of(body[2]), [("Cloudflare Zero Trust guide", CF)])
        with self.assertRaises(Already):
            h_add_link_after(body, self.LINK, "t")
        with self.assertRaises(Stop):
            h_add_link_after([page[0], page[2]], self.LINK, "t")
        with self.assertRaises(Stop):
            h_add_link_after(page + [link_blk("b", "Sophos Guide", SO, "bullet")], self.LINK, "t")

    def test_stop_writes_nothing_to_the_page(self):
        from plan import plan_page
        data = {"title": "T", "body": [blk("b", ("Step one\\", [])), blk("a", ("No anchor here", []))]}
        stray = {"section": "Stray character", "old": "Step one\\", "new": "Step one", "confidence": "certain"}
        new, recs = plan_page("g/sophos", data, self.draft(SO, [stray, self.CALLOUT]))
        self.assertEqual(new, data)
        self.assertEqual(sorted(r["status"] for r in recs), ["blocked", "failed"])

    def menu(self, cf_order=2, so_order=1):
        return [{"id": "G", "label": "Secure", "cssClasses": "sidebar-group", "sortOrder": 1},
                {"id": "O", "parentId": "G", "label": "Overview", "referenceId": "r0", "sortOrder": 0},
                {"id": "S", "parentId": "G", "label": "Sophos", "referenceId": "rs", "sortOrder": so_order},
                {"id": "C", "parentId": "G", "label": "Cloudflare", "cssClasses": "sidebar-group", "customUrl": "#", "sortOrder": cf_order},
                {"id": "CO", "parentId": "C", "label": "Overview", "referenceId": "rc", "sortOrder": 0},
                {"id": "X", "parentId": "G", "label": "ScreenConnect", "cssClasses": "sidebar-group", "sortOrder": 3}]

    REFS = {"r0": "g", "rs": "g/sophos", "rc": "g/cloudflare"}
    ORDER = {"first": {"group_of": CF}, "before": {"page": SO}}

    def test_menu_order(self):
        from plan import menu_plan
        acts = menu_plan(self.menu(), self.REFS, self.draft(SO, [], [self.ORDER]))
        self.assertEqual({(a["id"], a["sortOrder"]) for a in acts}, {("C", 1), ("S", 2)})
        acts = menu_plan(self.menu(cf_order=1, so_order=2), self.REFS, self.draft(SO, [], [self.ORDER]))
        self.assertEqual([a["status"] for a in acts], ["unchanged"])
        bad = {"first": {"group_of": "/g/missing/"}, "before": {"page": SO}}
        acts = menu_plan(self.menu(), self.REFS, self.draft(SO, [], [bad, self.ORDER]))
        self.assertEqual(sorted(a["status"] for a in acts), ["blocked", "blocked", "failed"])

    def test_undo_sees_the_menu_order(self):
        from restore import menu_tree
        self.assertNotEqual(menu_tree(self.menu(), self.REFS), menu_tree(self.menu(cf_order=1, so_order=2), self.REFS))


class LeadingDivider(unittest.TestCase):
    def test_only_first_block(self):
        from plan import h_delete_leading_break
        brk = {"_type": "break", "_key": "b", "style": "lineBreak"}
        body, _ = h_delete_leading_break([brk, blk("a", ("Overview", []))], {}, "t")
        self.assertEqual([b["_key"] for b in body], ["a"])
        with self.assertRaises(Skip):
            h_delete_leading_break([blk("a", ("Overview", [])), brk], {}, "t")


if __name__ == "__main__":
    unittest.main()
