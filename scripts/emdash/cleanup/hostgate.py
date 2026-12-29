"""Which hosts the cleanup tool may write to.

Writes go to the preview only. Production is refused unless the caller passes
allow_production=True (the --production flag), and that flag is for a later,
approved run. Every other host is always refused. Reads (GET) are allowed on
the preview and on production.
"""
from urllib.parse import urlsplit

PREVIEW = "https://university-emdash-preview.williampote.workers.dev"
LIVE = "https://university.etop.tech"
PRODUCTION_ORIGINS = {
    "https://university.etop.tech",
    "https://www.university.etop.tech",
    "https://university-emdash.williampote.workers.dev",
}
HOSTS = {"preview": PREVIEW, "live": LIVE}


class WriteRefused(Exception):
    pass


def normalize_origin(url):
    """Return scheme://host for a URL, in lower case, with no trailing dot or port 443."""
    p = urlsplit(url.strip())
    if p.scheme not in ("https",):
        raise WriteRefused(f"refused: {url!r} is not an https address")
    host = (p.hostname or "").rstrip(".").lower()
    if not host:
        raise WriteRefused(f"refused: {url!r} has no host")
    if p.port not in (None, 443):
        raise WriteRefused(f"refused: {url!r} uses port {p.port}")
    return f"https://{host}"


def check_read(origin):
    o = normalize_origin(origin)
    if o == PREVIEW or o in PRODUCTION_ORIGINS:
        return o
    raise WriteRefused(f"refused: {o} is not a University host")


def check_write(origin, method, allow_production=False):
    """Raise WriteRefused unless a write with this method may go to this origin."""
    o = normalize_origin(origin)
    if method.upper() in ("GET", "HEAD"):
        return check_read(o)
    if o == PREVIEW:
        return o
    if o in PRODUCTION_ORIGINS:
        if allow_production:
            return o
        raise WriteRefused(f"refused: {method} to {o} is a production write. This tool writes to the preview only; "
                           "a production run needs --production and BJ's approval.")
    raise WriteRefused(f"refused: {method} to {o}: the tool writes to the preview only")
