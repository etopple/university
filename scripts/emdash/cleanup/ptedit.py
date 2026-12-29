"""Text edits on EmDash Portable Text, matched against the stored text.

The draft gives each edit as the text a reader sees ("old") and the text it
becomes ("new"). The stored text can differ from what a reader sees: line breaks
inside a paragraph, link "mentions" with no space around them, zero-width spaces,
emoji variation selectors, and stray "\\" lines stored as their own paragraph.
So the match ignores whitespace, U+200B and U+FE0F, and it may run over
neighbouring text blocks. Anything else must be equal.

A match must be unique on the page. No match, or more than one, raises Skip and
nothing changes. The replacement keeps the marks and links of every word that
stays the same (a word-level diff), so a link keeps its target when its text changes.
"""
import copy
import difflib
import hashlib
import re
import unicodedata
from urllib.parse import unquote

IGNORED = {"\u200b", "\ufe0f", "\u200c", "\u200d"}
TOK = re.compile(r"\s+|\w+|[^\w\s]", re.U)
SENTINEL = "\x00"


class Skip(Exception):
    pass


class NotFound(Skip):
    """The old text is not in the page text at all."""


def count_overlapping(target, hay):
    """Start of every match, overlapping ones too ("aa" is twice in "aaa")."""
    return [m.start() for m in re.finditer("(?=" + re.escape(target) + ")", hay)]


def nfc(s):
    return unicodedata.normalize("NFC", s or "")


def norm(s):
    """Whitespace collapsed, ignored characters removed: for comparing short labels and titles."""
    s = "".join(ch for ch in nfc(s) if ch not in IGNORED)
    return " ".join(s.split())


def nows(s):
    return "".join(ch for ch in nfc(s) if ch not in IGNORED and not ch.isspace())


def is_text_block(b):
    return b.get("_type") == "block" and all(c.get("_type") == "span" for c in b.get("children", []))


def block_text(b):
    return "".join(c.get("text", "") for c in b.get("children", []) if c.get("_type") == "span")


def new_key(seed):
    return "c" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:9]


# ---------------------------------------------------------------- locate ----

def locate_chars(body, old):
    """Find old in the page's text blocks, ignoring whitespace. Pictures, boxes and other
    non-text blocks between two text blocks are stepped over (they have no text).
    Returns one (block index, char offset) per matched character. Raises Skip unless
    old is found exactly once."""
    target = nows(old)
    if not target:
        raise Skip("empty old text")
    chars = []
    for bi, b in enumerate(body):
        if not is_text_block(b):
            continue
        t = nfc(block_text(b))
        for off, ch in enumerate(t):
            if ch in IGNORED or ch.isspace():
                continue
            chars.append((ch, bi, off))
    hay = "".join(c[0] for c in chars)
    hits = count_overlapping(target, hay)
    if not hits:
        raise NotFound("old text not found in the stored page text")
    if len(hits) > 1:
        raise Skip(f"old text found {len(hits)} times on the page")
    return [(c[1], c[2]) for c in chars[hits[0]:hits[0] + len(target)]]


def locate(body, old):
    """(b0, off0, b1, off1) of the unique match; end exclusive."""
    m = locate_chars(body, old)
    return m[0][0], m[0][1], m[-1][0], m[-1][1] + 1


# --------------------------------------------------------------- replace ----

def _tokens(block):
    out = []
    for si, c in enumerate(block.get("children", [])):
        for m in TOK.finditer(c.get("text", "")):
            out.append([m.group(), si])
    return out


def _key(tok):
    return " " if tok.isspace() else tok


TRIM_END = " \t\n.,;:)!?"


def _distribute(O, N, left, right_after, marked):
    """Span index for each new token N in a changed stretch that replaced old tokens O."""
    assign = [None] * len(N)
    texts = list(N)
    sub = difflib.SequenceMatcher(None, [_key(t[0]).lower() for t in O], [_key(t).lower() for t in N], autojunk=False)
    for tag, a1, a2, b1, b2 in sub.get_opcodes():
        if tag == "equal":
            for k in range(a2 - a1):
                if not N[b1 + k].isspace():
                    assign[b1 + k] = O[a1 + k][1]
                elif "\n" in O[a1 + k][0]:
                    texts[b1 + k] = O[a1 + k][0]  # keep a stored line break
    kept = {x for x in assign if x is not None}
    lost = []
    for _, si in O:
        if marked(si) and si not in kept and si not in lost:
            lost.append(si)
    words = [j for j, t in enumerate(N) if assign[j] is None and not t.isspace()]
    if len(lost) == 1 and words:
        for j in range(words[0], words[-1] + 1):
            if assign[j] is None:
                assign[j] = lost[0]
    prev = left
    for j in range(len(N)):
        if assign[j] is None:
            right = next((x for x in assign[j + 1:] if x is not None), right_after)
            if prev == right and prev is not None:
                assign[j] = prev
            else:
                plain = [x for x in (prev, right) if x is not None and not marked(x)]
                assign[j] = plain[0] if plain else -1
        prev = assign[j]
    return assign, texts


def set_block_text(block, new_text, seed):
    """Give block the text new_text, keeping marks and links on the words that stay.

    Words are matched with a word-level diff. In a changed stretch, a new word that
    equals an old word (ignoring case) keeps that word's span. If a marked span (a
    link, bold) loses all its words, the new words of that stretch take its marks,
    so a link keeps its target when its whole text is rewritten. Any other new word
    joins the span on its left and right if they are the same, else the unmarked one.
    Last, spaces and end punctuation that a changed marked span gained at its edges
    move out of it, so a link does not underline a trailing space or full stop."""
    block = copy.deepcopy(block)
    children = block.get("children") or [{"_type": "span", "_key": new_key(seed + "s"), "text": "", "marks": []}]
    marked = lambda si: si >= 0 and bool(children[si].get("marks"))
    old = _tokens(block)
    new = [m.group() for m in TOK.finditer(new_text)]
    sm = difflib.SequenceMatcher(None, [_key(t[0]) for t in old], [_key(t) for t in new], autojunk=False)
    out = []  # [text, span index (-1: new unmarked span)]
    changed_spans = set()
    pending_nl = None  # a deleted stored line break, given to the next kept space
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                t = old[i1 + k][0]
                if pending_nl and k == 0 and t.isspace() and "\n" not in t:
                    t = pending_nl
                out.append([t, old[i1 + k][1]])
            pending_nl = None
            continue
        for _, si in old[i1:i2]:
            changed_spans.add(si)
        if op == "delete":
            nl = next((t for t, _ in old[i1:i2] if t.isspace() and "\n" in t), None)
            if nl and out and out[-1][0].isspace() and "\n" not in out[-1][0]:
                out[-1][0] = nl
            elif nl:
                pending_nl = nl
            continue
        pending_nl = None
        assign, texts = _distribute(old[i1:i2], new[j1:j2], out[-1][1] if out else None,
                                    old[i2][1] if i2 < len(old) else None, marked)
        for t, si in zip(texts, assign):
            out.append([t, si])
            changed_spans.add(si)
    spans = []
    for text, si in out:
        if spans and spans[-1][1] == si:
            spans[-1][0] += text
        else:
            spans.append([text, si])
    # move edge spaces and end punctuation out of changed marked spans
    fixed = []
    for text, si in spans:
        if marked(si) and si in changed_spans:
            orig = children[si].get("text", "")
            lead = len(text) - len(text.lstrip())
            lead = 0 if orig[:1].isspace() else lead
            tail = 0
            while tail < len(text) - lead and text[len(text) - 1 - tail] in TRIM_END and not orig.endswith(text[len(text) - 1 - tail:]):
                tail += 1
            if lead:
                fixed.append([text[:lead], -1])
            fixed.append([text[lead:len(text) - tail], si])
            if tail:
                fixed.append([text[len(text) - tail:], -1])
        else:
            fixed.append([text, si])
    # merge a moved piece into an unmarked neighbour
    merged = []
    for text, si in fixed:
        if not text:
            continue
        if merged and (merged[-1][1] == si or (si == -1 and not marked(merged[-1][1]))):
            merged[-1][0] += text
        elif merged and merged[-1][1] == -1 and not marked(si):
            merged[-1] = [merged[-1][0] + text, si]
        else:
            merged.append([text, si])
    new_children, used = [], {}
    for text, si in merged:
        if si == -1:
            ch = {"_type": "span", "_key": new_key(seed + str(len(new_children))), "text": text, "marks": []}
        else:
            ch = copy.deepcopy(children[si])
            ch["text"] = text
            n = used.get(si, 0)
            if n:
                ch["_key"] = f"{ch.get('_key', 's')}-{n + 1}"
            used[si] = n + 1
        new_children.append(ch)
    for ch in new_children:
        if ch.get("marks") and not ch["text"].strip():
            ch["marks"] = []
    if not new_children:
        new_children = [{"_type": "span", "_key": new_key(seed + "e"), "text": "", "marks": []}]
    block["children"] = new_children
    live_marks = {m for ch in new_children for m in ch.get("marks", [])}
    if block.get("markDefs"):
        block["markDefs"] = [d for d in block["markDefs"] if d.get("_key") in live_marks]
    return block


def block_is_empty(b):
    return is_text_block(b) and not nows(block_text(b))


def drop_empty_boxes(body):
    """Remove box markers that hold nothing (start immediately followed by its end)."""
    out = []
    for b in body:
        if out and b.get("_type") in ("asideEnd", "detailsEnd") and out[-1].get("_type") == b["_type"].replace("End", "Start"):
            out.pop()
            continue
        out.append(b)
    return out


def _nows_positions(s):
    s = nfc(s)
    return [(ch, i) for i, ch in enumerate(s) if ch not in IGNORED and not ch.isspace()]


def replace_text(body, old, new, seed):
    """Replace the unique stored occurrence of old with new. Returns (body, detail).

    old and new are aligned character by character (whitespace ignored). Each text
    block in the match gets the part of new that lines up with its own part of old,
    so a stray "\\" paragraph is emptied and removed while pictures and boxes between
    the blocks stay where they are. A match over several blocks whose new text is a
    rewrite (little in common) puts all of new into the first block, and is refused
    if a picture or box sits between those blocks."""
    if "\n" in new:
        raise Skip("new text has line breaks or a list; needs a page-specific step")
    try:
        match = locate_chars(body, old)
    except NotFound as e:
        return replace_caption(body, old, new, e)
    in_captions = caption_count(body, old)
    if in_captions:
        raise Skip(f"old text found once in the page text and {in_captions} times in picture captions")
    old_n = nows(old)
    npos = _nows_positions(new)
    new_n = "".join(c for c, _ in npos)
    nfc_new = nfc(new)
    sm = difflib.SequenceMatcher(None, old_n, new_n, autojunk=False)
    ops = [o for o in sm.get_opcodes() if o[0] != "insert"]

    def M(x):
        if x <= 0:
            return 0
        if x >= len(old_n):
            return len(new_n)
        for tag, i1, i2, j1, j2 in ops:
            if i1 <= x < i2:
                return j1 + min(x - i1, j2 - j1)
        return len(new_n)

    def seg(ja, jb):
        if jb <= ja:
            return ""
        return nfc_new[npos[ja][1]:npos[jb - 1][1] + 1]

    blocks = []  # [block index, first char offset, last char offset + 1, a, b]
    for x, (bi, off) in enumerate(match):
        if blocks and blocks[-1][0] == bi:
            blocks[-1][2], blocks[-1][4] = off + 1, x + 1
        else:
            blocks.append([bi, off, off + 1, x, x + 1])
    body = copy.deepcopy(body)
    before = [block_text(body[bi]) for bi, *_ in blocks]
    rewrite = len(blocks) > 1 and sm.ratio() < 0.5
    first, last = blocks[0][0], blocks[-1][0]
    if rewrite:
        between = [b.get("_type") for b in body[first:last + 1] if not is_text_block(b)]
        if between:
            raise Skip(f"rewrite over several blocks with {between} between them; needs a page-specific step")
        new_texts = {first: (blocks[0][1], blocks[0][2], new)}
        for bi, o0, o1, _, _ in blocks[1:]:
            new_texts[bi] = (o0, o1, "")
    else:
        new_texts = {bi: (o0, o1, seg(M(a), M(b))) for bi, o0, o1, a, b in blocks}
    for bi, (o0, o1, text) in new_texts.items():
        t = nfc(block_text(body[bi]))
        while o1 < len(t) and t[o1] == "\ufe0f":  # a variation selector belongs to the emoji before it
            o1 += 1
        raw = block_text(body[bi])
        if t != raw:
            body[bi] = set_block_text(body[bi], t, seed + f"n{bi}")
        body[bi] = set_block_text(body[bi], t[:o0] + text + t[o1:], seed + f"b{bi}")
    after = [block_text(body[bi]) for bi in new_texts]
    gone = {bi for bi in new_texts if block_is_empty(body[bi])}
    keep = [b for i, b in enumerate(body) if i not in gone]
    if len(drop_empty_boxes(body)) == len(body):  # never touch a box that was already empty
        keep = drop_empty_boxes(keep)
    return keep, {"blocks": [body[bi].get("_key") for bi in new_texts], "stored_before": before, "stored_after": after,
                  "blocks_removed": len(body) - len(keep), "rewrite": rewrite}


def caption_count(body, old):
    """How many times old appears in picture captions (whitespace ignored, overlaps counted)."""
    target = nows(old)
    return sum(len(count_overlapping(target, nows(b["caption"])))
               for b in body if b.get("_type") == "image" and b.get("caption"))


def replace_caption(body, old, new, why):
    """The old text is not in the page text: accept it only if it is exactly one picture's
    whole caption and appears nowhere else in any caption."""
    hits = [i for i, b in enumerate(body) if b.get("_type") == "image" and b.get("caption") and norm(b["caption"]) == norm(old)]
    if len(hits) != 1 or caption_count(body, old) != 1:
        raise why
    body = copy.deepcopy(body)
    was = body[hits[0]]["caption"]
    body[hits[0]]["caption"] = new
    return body, {"caption_of": (body[hits[0]].get("asset") or {}).get("url", "")[:80], "stored_before": [was], "stored_after": [new]}


# ---------------------------------------------------------------- images ----

def url_key(u):
    u = unquote(u or "").strip()
    u = re.sub(r"^https?://(www\.)?university\.etop\.tech(?=/)", "", u)
    return u


def image_indexes(body, url):
    k = url_key(url)
    return [i for i, b in enumerate(body) if b.get("_type") == "image" and url_key((b.get("asset") or {}).get("url")) == k]
