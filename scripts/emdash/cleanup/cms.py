"""EmDash admin API through a signed-in browser tab (browser-harness).

Each request is a same-origin fetch() inside an admin tab of the target site, so it
uses the editor's own Access session and no token. Requests run one at a time with
a short pause. Every non-GET request passes hostgate.check_write first, and the
page script refuses to send it if the tab is not on the expected origin.
"""
import json
import time

import hostgate


class ApiError(Exception):
    def __init__(self, method, path, status, code, message):
        super().__init__(f"{method} {path} -> {status} {code} {message}".strip())
        self.status, self.code = status, code


class Cms:
    def __init__(self, bh, origin, allow_production=False, delay=0.12):
        """bh: dict of browser-harness helpers (js, list_tabs, switch_tab, new_tab, wait_for_load)."""
        self.bh = bh
        self.origin = hostgate.check_read(origin)
        self.allow_production = allow_production
        self.delay = delay
        self.writes = 0
        self._attach()

    def _attach(self):
        tabs = [t for t in self.bh["list_tabs"]() if t["url"].startswith(self.origin + "/_emdash")]
        if tabs:
            self.bh["switch_tab"](tabs[0]["targetId"])
        else:
            self.bh["new_tab"](self.origin + "/_emdash/admin")
            self.bh["wait_for_load"]()
            time.sleep(2)
        here = self.bh["js"]("location.origin")
        if here != self.origin:
            raise RuntimeError(f"admin tab is on {here}, expected {self.origin} (sign-in page?)")
        me = self.call("GET", "/auth/me")
        if not me or not me.get("role"):
            raise RuntimeError(f"not signed in to {self.origin}/_emdash/admin")
        self.role = me["role"]

    def call(self, method, path, body=None):
        method = method.upper()
        hostgate.check_write(self.origin, method, self.allow_production)
        if method != "GET":
            self.writes += 1
        payload = json.dumps(body, ensure_ascii=False) if body is not None else "null"
        expr = (
            "(async()=>{"
            f"if(location.origin!=={json.dumps(self.origin)})return JSON.stringify({{status:0,text:'wrong tab: '+location.origin}});"
            f"const body={payload};"
            f"const r=await fetch('/_emdash/api'+{json.dumps(path)},{{method:{json.dumps(method)},credentials:'same-origin',"
            "headers:{'content-type':'application/json','x-emdash-request':'1'},"
            "body: body===null?undefined:JSON.stringify(body)});"
            "return JSON.stringify({status:r.status,text:await r.text()});})()"
        )
        raw = None
        for attempt in range(3):
            try:
                raw = self.bh["js"](expr)
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(2)
        res = json.loads(raw)
        time.sleep(self.delay)
        status, text = res["status"], res["text"]
        if status == 0:
            raise RuntimeError(text)
        try:
            data = json.loads(text)
        except ValueError:
            raise ApiError(method, path, status, f"HTTP_{status}", text[:200])
        if status >= 400 or data.get("success") is False:
            err = data.get("error") or {}
            raise ApiError(method, path, status, err.get("code", ""), err.get("message", ""))
        return data.get("data")

    # ---- reads -------------------------------------------------------------
    def list_docs(self, extra=""):
        items, cursor = [], None
        while True:
            q = "limit=100" + (f"&cursor={cursor}" if cursor else "") + extra
            d = self.call("GET", f"/content/docs?{q}")
            items += d.get("items", [])
            cursor = d.get("nextCursor")
            if not cursor:
                return items, d.get("total")

    def get_doc(self, id_):
        return self.call("GET", f"/content/docs/{id_}")

    def menu(self, name="docs-sidebar"):
        return self.call("GET", f"/menus/{name}")

    def redirects(self):
        items, cursor = [], None
        while True:
            d = self.call("GET", "/redirects?limit=100" + (f"&cursor={cursor}" if cursor else ""))
            items += d.get("items", [])
            cursor = d.get("nextCursor")
            if not cursor:
                return items
