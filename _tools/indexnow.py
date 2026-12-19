"""Submit pdf2wordly.com URLs to IndexNow (Bing, Yandex and other IndexNow engines).

How to use (from website/), only AFTER the pages are pushed and live:
    python _tools/indexnow.py --dry-run                      # print what would be sent (all sitemap URLs)
    python _tools/indexnow.py --dry-run /fr/ /llms.txt       # print for chosen URLs only
    python _tools/indexnow.py /pdf-to-word-resume.html       # really submit chosen URLs
    python _tools/indexnow.py                                # really submit every URL in sitemap.xml

- URLs may be absolute (https://pdf2wordly.com/...) or site paths (/...). Other hosts are refused.
- The key file must be live first: https://pdf2wordly.com/<KEY>.txt (it contains only the key).
- Submit only URLs that really changed; do not resubmit the whole sitemap every day.
- IndexNow is not Google. Google ignores it; use Search Console for Google.
- No dependencies: Python standard library only.
"""
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
HOST = "pdf2wordly.com"
BASE = f"https://{HOST}"
KEY = "30434cc2cc20da652b917d9173c3e372"
KEY_LOCATION = f"{BASE}/{KEY}.txt"
ENDPOINT = "https://api.indexnow.org/indexnow"
MAX_URLS = 10000  # IndexNow limit per request


def sitemap_urls():
    xml = (SITE / "sitemap.xml").read_text(encoding="utf-8")
    return re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)


def normalize(u):
    if u.startswith("/"):
        u = BASE + u
    if not u.startswith(BASE + "/"):
        raise SystemExit(f"refused (not {BASE}): {u}")
    return u


def payload(urls):
    return {"host": HOST, "key": KEY, "keyLocation": KEY_LOCATION, "urlList": urls}


def main(argv):
    dry = "--dry-run" in argv
    args = [a for a in argv if a != "--dry-run"]
    key_file = SITE / f"{KEY}.txt"
    if not key_file.exists() or key_file.read_text(encoding="utf-8").strip() != KEY:
        raise SystemExit(f"key file {key_file.name} missing or wrong")
    urls = [normalize(a) for a in args] if args else sitemap_urls()
    urls = list(dict.fromkeys(urls))
    if not urls:
        raise SystemExit("no URLs")
    if len(urls) > MAX_URLS:
        raise SystemExit(f"too many URLs ({len(urls)} > {MAX_URLS})")
    body = json.dumps(payload(urls), indent=2)
    if dry:
        print(f"DRY RUN: would POST {len(urls)} URL(s) to {ENDPOINT}")
        print(body)
        return 0
    req = urllib.request.Request(ENDPOINT, data=body.encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"HTTP {r.status}: {len(urls)} URL(s) submitted")  # 200 or 202 = accepted
            return 0
    except urllib.error.HTTPError as e:
        # 400 bad request, 403 key not valid / not found, 422 URLs not for this host, 429 too many requests
        print(f"HTTP {e.code}: {e.reason}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
