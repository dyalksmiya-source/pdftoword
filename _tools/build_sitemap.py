"""Build sitemap.xml from _tools/seo.json (indexable pages only).

- One <url> per page with "index": true, in seo.json order.
- <lastmod>: the date of the last git commit that changed the page's content;
  today if the page has uncommitted content changes (it is about to be published).
  A change inside the generated footer block only (<!-- footer:start ... footer:end -->)
  is not a content change and never moves lastmod (Google: lastmod = significant changes).
- xhtml:link hreflang alternates (+ x-default) for pages with translations.

Usage (from website/):
    python _tools/build_sitemap.py           # write sitemap.xml
    python _tools/build_sitemap.py --check   # exit 1 if sitemap.xml is stale
"""
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

SITE = Path(__file__).resolve().parent.parent
CFG = json.loads((Path(__file__).resolve().parent / "seo.json").read_text(encoding="utf-8"))
BASE = CFG["site"]


def git(*args, repo=None):
    return subprocess.run(["git", "-C", str(repo or SITE), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout.strip()


FOOTER_BLOCK = re.compile(r"<!-- footer:start.*?<!-- footer:end -->", re.S)


def content_of(html):
    """Page text without the generated footer block (footer-only edits are not content changes)."""
    return FOOTER_BLOCK.sub("", html.replace("\r\n", "\n"))


def show(rev, page, repo=None):
    r = subprocess.run(["git", "-C", str(repo or SITE), "show", f"{rev}:{page}"], capture_output=True)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def lastmod(page, repo=None):
    repo = Path(repo or SITE)
    today = datetime.date.today().isoformat()
    if git("status", "--porcelain", "--", page, repo=repo):
        head = show("HEAD", page, repo)
        work = (repo / page).read_text(encoding="utf-8") if (repo / page).exists() else ""
        if head is None or content_of(head) != content_of(work):
            return today
    for line in git("log", "--format=%H %cs", "--", page, repo=repo).splitlines():
        sha, date = line.split()
        before = show(sha + "^", page, repo)
        after = show(sha, page, repo)
        if before is None or after is None or content_of(before) != content_of(after):
            return date
    return git("log", "-1", "--format=%cs", "--", page, repo=repo) or today


def build():
    pages = CFG["pages"]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for page, p in pages.items():
        if not p.get("index"):
            continue
        out.append("  <url>")
        out.append(f"    <loc>{escape(BASE + p['url'])}</loc>")
        out.append(f"    <lastmod>{lastmod(page)}</lastmod>")
        group = [k for k, v in pages.items() if v.get("index") and v.get("group") and v.get("group") == p.get("group")]
        if group:
            order = ["en", "fr", "ar"]
            for k in sorted(group, key=lambda k: order.index(pages[k]["lang"])):
                out.append(f'    <xhtml:link rel="alternate" hreflang="{pages[k]["lang"]}" href="{escape(BASE + pages[k]["url"])}"/>')
            xd = next(k for k in group if pages[k]["lang"] == CFG["x_default"])
            out.append(f'    <xhtml:link rel="alternate" hreflang="x-default" href="{escape(BASE + pages[xd]["url"])}"/>')
        out.append("  </url>")
    out.append("</urlset>")
    return "\n".join(out) + "\n"


def main():
    new = build()
    target = SITE / "sitemap.xml"
    old = target.read_bytes().decode("utf-8").replace("\r\n", "\n") if target.exists() else ""  # line endings ignored
    if "--check" in sys.argv:
        print("sitemap.xml", "up to date" if new == old else "OUT OF DATE")
        return 0 if new == old else 1
    target.write_text(new, encoding="utf-8", newline="\n")
    print(f"sitemap.xml written: {new.count('<url>')} URLs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
