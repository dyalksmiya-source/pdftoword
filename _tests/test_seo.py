"""Technical SEO checks for the static site (seo.json is the inventory).

Run from website/:   python -m unittest discover -s _tests -v
"""
import json
import re
import subprocess
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
CFG = json.loads((SITE / "_tools" / "seo.json").read_text(encoding="utf-8"))
SITE_CFG = json.loads((SITE / "_tools" / "site-config.json").read_text(encoding="utf-8"))
BASE = CFG["site"]
PAGES = CFG["pages"]
INDEXABLE = {k: v for k, v in PAGES.items() if v.get("index")}
GUIDES = ["scanned-pdf-to-word.html", "how-to-convert-pdf-to-word.html", "pdf-to-word-without-losing-formatting.html",
          "pdf-to-word-tables-and-business-documents.html", "pdf-to-word-resume.html", "convert-multiple-pdf-files-to-word.html",
          "pdf-to-word-on-mac-and-mobile.html", "pdf-to-word-alternative-to-ilovepdf.html", "pdf-to-word-vs-smallpdf.html",
          "unlock-password-protected-pdf-to-word.html", "pdf-to-word-not-working.html", "pdf-to-word-faq.html"]


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.h1 = 0
        self.hrefs = []
        self.imgs = []
        self.text = []
        self.skip = 0
        self.in_body = False
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "body":
            self.in_body = True
        if tag == "h1":
            self.h1 += 1
        if tag in ("script", "style"):
            self.skip += 1
        if tag == "a" and a.get("href") is not None:
            self.hrefs.append(a["href"])
        if tag == "img":
            self.imgs.append(a)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip -= 1

    def handle_data(self, data):
        if self.in_body and not self.skip:
            self.text.append(data)


def read(page):
    return (SITE / page).read_text(encoding="utf-8")


def parse(page):
    p = Page()
    p.feed(read(page))
    return p


def head(page):
    s = read(page)
    return s[:s.index("</head>")]


def attr(h, rx):
    m = re.search(rx, h)
    return html_unescape(m.group(1)) if m else None


def html_unescape(s):
    import html
    return html.unescape(s)


def norm(s):
    s = html_unescape(s).lower()
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("’", "'")):
        s = s.replace(a, b)
    return " ".join(s.split())


def ld_blocks(page):
    out = []
    for b in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', read(page), re.S):
        out.append(json.loads(b))
    return out


def ld_items(page):
    items = []
    for j in ld_blocks(page):
        items.extend(j["@graph"] if "@graph" in j else [j])
    return items


class ToolsUpToDate(unittest.TestCase):
    def run_tool(self, name):
        r = subprocess.run([sys.executable, str(SITE / "_tools" / name), "--check"], capture_output=True, text=True, cwd=SITE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_apply_seo_up_to_date(self):
        self.run_tool("apply_seo.py")

    def test_sitemap_up_to_date(self):
        self.run_tool("build_sitemap.py")

    def test_every_html_page_is_in_the_inventory(self):
        found = {p.relative_to(SITE).as_posix() for p in list(SITE.glob("*.html")) + list(SITE.glob("*/*.html"))
                 if not p.relative_to(SITE).parts[0].startswith(("_", "."))}
        self.assertEqual(found, set(PAGES))


class TitlesDescriptionsH1(unittest.TestCase):
    def test_unique_and_lengths(self):
        titles, descs, h1s = {}, {}, {}
        for page, p in INDEXABLE.items():
            h = head(page)
            title = attr(h, r"<title>(.*?)</title>")
            desc = attr(h, r'<meta name="description" content="([^"]*)"')
            self.assertEqual(title, p["title"], page)
            self.assertEqual(desc, p["description"], page)
            self.assertLessEqual(len(title), 60, f"{page}: title {len(title)} chars")
            self.assertLessEqual(len(desc), 155, f"{page}: description {len(desc)} chars")
            self.assertGreaterEqual(len(desc), 70, f"{page}: description too short")
            self.assertTrue(title.endswith(CFG["brand"]), f"{page}: brand last")
            self.assertEqual(len(re.findall(r"<title>", h)), 1, page)
            self.assertEqual(len(re.findall(r'<meta name="description"', h)), 1, page)
            pg = parse(page)
            self.assertEqual(pg.h1, 1, f"{page}: exactly one H1")
            h1 = norm(re.sub(r"<[^>]+>", "", re.search(r"<h1[^>]*>(.*?)</h1>", read(page), re.S).group(1)))
            titles.setdefault(title, []).append(page)
            descs.setdefault(desc, []).append(page)
            h1s.setdefault(h1, []).append(page)
        for name, seen in (("title", titles), ("description", descs), ("H1", h1s)):
            dupes = {k: v for k, v in seen.items() if len(v) > 1}
            self.assertEqual(dupes, {}, f"duplicate {name}")

    def test_primary_keyword_unique_and_in_title(self):
        primaries = {}
        for page, p in INDEXABLE.items():
            primaries.setdefault(norm(p["primary"]), []).append(page)
            words = [w for w in norm(p["primary"]).split() if len(w) > 2 or w in ("to",)]
            hay = norm(p["title"] + " " + p["description"])
            self.assertTrue(all(w in hay for w in words), f"{page}: primary '{p['primary']}' not in title/description")
        self.assertEqual({k: v for k, v in primaries.items() if len(v) > 1}, {}, "cannibalisation")


class CanonicalHreflang(unittest.TestCase):
    def test_self_canonical_absolute_clean(self):
        for page, p in INDEXABLE.items():
            h = head(page)
            canon = re.findall(r'<link rel="canonical" href="([^"]*)"', h)
            self.assertEqual(canon, [BASE + p["url"]], page)
            self.assertNotIn("index.html", canon[0])
            self.assertTrue(canon[0].startswith("https://pdf2wordly.com/"))

    def test_hreflang_reciprocal(self):
        clusters = {}
        for page, p in INDEXABLE.items():
            alts = dict(re.findall(r'<link rel="alternate" hreflang="([^"]*)" href="([^"]*)"', head(page)))
            if p.get("group"):
                self.assertEqual(set(alts), {"en", "fr", "ar", "x-default"}, page)
                self.assertEqual(alts[p["lang"]], BASE + p["url"], f"{page}: hreflang includes itself")
                clusters.setdefault(p["group"], []).append((page, alts))
            else:
                self.assertEqual(alts, {}, f"{page}: no translations, no hreflang")
        for group, members in clusters.items():
            first = members[0][1]
            for page, alts in members:
                self.assertEqual(alts, first, f"{group}: {page} not reciprocal")
            for lang, url in first.items():
                if lang == "x-default":
                    continue
                target = next(k for k, v in INDEXABLE.items() if BASE + v["url"] == url)
                self.assertEqual(PAGES[target]["lang"], lang)

    def test_html_lang_and_dir(self):
        for page, p in PAGES.items():
            m = re.search(r'<html lang="([a-z]+)"( dir="rtl")?', read(page))
            self.assertEqual(m.group(1), p["lang"], page)
            self.assertEqual(bool(m.group(2)), p["lang"] == "ar", f"{page}: dir")


class Robots(unittest.TestCase):
    def test_noindex_pages(self):
        must_noindex = {"account.html", "login.html", "forgot-password.html", "reset-password.html", "404.html",
                        "fr/login.html", "fr/forgot-password.html", "fr/reset-password.html",
                        "ar/login.html", "ar/forgot-password.html", "ar/reset-password.html"}
        for page in must_noindex:
            self.assertFalse(PAGES[page]["index"], page)
            h = head(page)
            self.assertEqual(re.findall(r'<meta name="robots" content="([^"]*)"', h), ["noindex, follow"], page)
            self.assertNotIn('rel="canonical"', h, page)
        for page in INDEXABLE:
            self.assertEqual(re.findall(r'<meta name="robots" content="([^"]*)"', head(page)), ["index, follow, max-image-preview:large"], page)
        for page in ("delete-account.html", "fr/delete-account.html", "ar/delete-account.html"):
            self.assertIn(page, INDEXABLE, "Google Play help page stays indexable")

    def test_robots_txt(self):
        r = (SITE / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("Allow: /", r)
        self.assertIn("Sitemap: https://pdf2wordly.com/sitemap.xml", r)
        for line in r.splitlines():
            if line.lower().startswith("disallow:"):
                self.assertIn(line.split(":", 1)[1].strip(), ("/api/",), "nothing important blocked")


class Sitemap(unittest.TestCase):
    def test_matches_inventory(self):
        import xml.dom.minidom
        sm = (SITE / "sitemap.xml").read_text(encoding="utf-8")
        xml.dom.minidom.parseString(sm)
        locs = re.findall(r"<loc>(.*?)</loc>", sm)
        self.assertEqual(sorted(locs), sorted(BASE + p["url"] for p in INDEXABLE.values()))
        self.assertEqual(len(locs), len(set(locs)))
        self.assertEqual(len(re.findall(r"<lastmod>\d{4}-\d{2}-\d{2}</lastmod>", sm)), len(locs))
        for page, p in PAGES.items():
            if not p.get("index"):
                self.assertNotIn(p.get("url", page), [l.replace(BASE, "") for l in locs])


class SitemapLastmodIgnoresFooter(unittest.TestCase):
    """A change inside the generated footer block only must never move <lastmod> (Google: lastmod = significant changes)."""

    def test_footer_only_change_keeps_lastmod(self):
        import datetime, importlib.util, os, tempfile
        spec = importlib.util.spec_from_file_location("build_sitemap", SITE / "_tools" / "build_sitemap.py")
        bs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bs)
        page = "p.html"
        body = lambda main, foot: (f"<html><main>{main}</main><footer>\n<!-- footer:start: generated -->\n"
                                   f"<ul><li>{foot}</li></ul>\n<!-- footer:end -->\n</footer></html>\n")
        with tempfile.TemporaryDirectory() as d:
            def commit(text, date):
                Path(d, page).write_text(text, encoding="utf-8", newline="\n")
                env = dict(os.environ, GIT_AUTHOR_DATE=f"{date}T12:00:00", GIT_COMMITTER_DATE=f"{date}T12:00:00")
                for cmd in (["add", page], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", date]):
                    subprocess.run(["git", "-C", d, *cmd], check=True, env=env, capture_output=True)
            subprocess.run(["git", "-C", d, "init", "-q"], check=True)
            subprocess.run(["git", "-C", d, "config", "core.autocrlf", "false"], check=True)
            commit(body("A", "f1"), "2020-01-01")
            commit(body("A", "f2"), "2021-01-01")                     # footer only
            self.assertEqual(bs.lastmod(page, repo=d), "2020-01-01")
            commit(body("B", "f2"), "2022-01-01")                     # real content change
            self.assertEqual(bs.lastmod(page, repo=d), "2022-01-01")
            Path(d, page).write_text(body("B", "f2"), encoding="utf-8", newline="\r\n")  # CRLF working copy only
            self.assertEqual(bs.lastmod(page, repo=d), "2022-01-01")
            Path(d, page).write_text(body("B", "f3"), encoding="utf-8", newline="\n")   # uncommitted, footer only
            self.assertEqual(bs.lastmod(page, repo=d), "2022-01-01")
            Path(d, page).write_text(body("C", "f3"), encoding="utf-8", newline="\n")   # uncommitted content change
            self.assertEqual(bs.lastmod(page, repo=d), datetime.date.today().isoformat())


class ChecksIgnoreLineEndings(unittest.TestCase):
    """A CRLF working copy (git autocrlf=true on Windows, after a branch switch) must never look "out of date"."""

    @staticmethod
    def load(name):
        import importlib.util
        spec = importlib.util.spec_from_file_location(name, SITE / "_tools" / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_apply_seo_crlf_page_is_up_to_date(self):
        seo = self.load("apply_seo")
        for page in ["index.html", "ar/index.html", "fr/index.html", "pdf-to-word-faq.html", "about.html"]:
            crlf = read(page).replace("\r\n", "\n").replace("\n", "\r\n")
            stale, new = seo.check_text(page, crlf)
            self.assertFalse(stale, page)
            self.assertNotIn("\r", new, page)

    def test_apply_site_config_crlf_page_is_up_to_date(self):
        cfg = self.load("apply_site_config")
        for page in ["index.html", "fr/index.html", "ar/index.html"]:
            crlf = read(page).replace("\r\n", "\n").replace("\n", "\r\n")
            changed, updated, unknown = cfg.check_text(crlf)
            self.assertFalse(changed, page)
            self.assertEqual(unknown, set(), page)

    def test_apply_seo_still_detects_real_change(self):
        seo = self.load("apply_seo")
        broken = read("about.html").replace("<title>", "<title>X ", 1).replace("\n", "\r\n")
        stale, _ = seo.check_text("about.html", broken)
        self.assertTrue(stale)


class Links(unittest.TestCase):
    def test_no_internal_link_to_index_html(self):
        for page in PAGES:
            bad = [h for h in parse(page).hrefs if re.search(r"(^|/)index\.html", h)]
            self.assertEqual(bad, [], page)

    def test_internal_links_resolve(self):
        pages = {p: parse(p) for p in PAGES}
        for page, pg in pages.items():
            for h in pg.hrefs:
                if h.startswith("https://pdf2wordly.com"):
                    h = h[len("https://pdf2wordly.com"):] or "/"
                elif re.match(r"^[a-z]+:", h) or h.startswith("//") or h == "#":
                    continue
                path, _, frag = h.partition("#")
                if not path:
                    target = page
                elif path.startswith("/"):
                    target = path.lstrip("/") or "index.html"
                else:
                    target = (Path(page).parent / path).as_posix()
                if target.endswith("/") or (SITE / target).is_dir():
                    target = target.rstrip("/") + "/index.html"
                target = target.lstrip("./") if target.startswith("./") else target
                self.assertTrue((SITE / target).exists(), f"{page}: {h}")
                if frag and target in pages:
                    self.assertIn(frag, pages[target].ids, f"{page}: {h}")

    def test_guides_link_converter_and_related(self):
        for g in GUIDES:
            s = read(g)
            block = re.search(r"<!-- related:start.*?<!-- related:end -->", s, re.S)
            self.assertIsNotNone(block, g)
            links = re.findall(r'href="/([a-z-]+\.html)"', block.group(0))
            self.assertEqual(len(links), 3, g)
            self.assertNotIn(g, links)
            self.assertTrue(all(l in GUIDES for l in links), g)
            self.assertIn('href="/#converter"', s, f"{g}: links to the converter")

    def test_home_links_main_guides(self):
        for page in ("index.html", "fr/index.html", "ar/index.html"):
            s = read(page)
            main = s[s.index("<main"):s.index("</main>")]
            self.assertGreaterEqual(len(set(re.findall(r'href="/([a-z-]+\.html)"', main)) & set(GUIDES)), 5, page)

    def test_footer_clean(self):
        for page in PAGES:
            s = read(page)
            m = re.search(r"<!-- footer:start.*?<!-- footer:end -->", s, re.S)
            if 'class="footer-inner"' not in s:
                continue
            self.assertIsNotNone(m, page)
            hrefs = re.findall(r'href="([^"]+)"', m.group(0))
            self.assertEqual(len(hrefs), len(set(hrefs)), f"{page}: duplicate footer links")
            self.assertEqual(re.findall(r"<h3>([^<]+)</h3>", m.group(0))[0], {"en": "Tools", "fr": "Outils", "ar": "أدوات"}[PAGES[page]["lang"]])


class StructuredData(unittest.TestCase):
    def test_valid_json_and_types(self):
        for page in PAGES:
            for j in ld_blocks(page):
                self.assertEqual(j.get("@context"), "https://schema.org", page)
        for page in INDEXABLE:
            types = [i["@type"] for i in ld_items(page)]
            self.assertIn("Organization", types, page)
            self.assertIn("WebSite", types, page)
            self.assertEqual(types.count("Organization"), 1, page)
        for page in ("index.html", "fr/index.html", "ar/index.html", "scanned-pdf-to-word.html"):
            app = next(i for i in ld_items(page) if i["@type"] == "WebApplication")
            offers = {o["price"]: o for o in app["offers"]}
            self.assertEqual(set(offers), {"0", SITE_CFG["pro-price"].lstrip("$")}, page)
            self.assertEqual({o["priceCurrency"] for o in app["offers"]}, {"USD"})
            self.assertEqual(offers[SITE_CFG["pro-price"].lstrip("$")]["priceSpecification"]["unitCode"], "MON")
            self.assertEqual(app["inLanguage"], PAGES[page]["lang"])
        logo = next(i for i in ld_items("index.html") if i["@type"] == "Organization")["logo"]["url"]
        self.assertTrue((SITE / logo.replace(BASE + "/", "")).exists())

    def test_faq_only_where_visible(self):
        for page in PAGES:
            text = norm(" ".join(parse(page).text))
            for item in ld_items(page):
                if item["@type"] != "FAQPage":
                    continue
                for q in item["mainEntity"]:
                    self.assertIn(norm(q["name"]), text, f"{page}: FAQ question not visible: {q['name']}")
                    ans = norm(re.sub(r"<[^>]+>", "", q["acceptedAnswer"]["text"]))
                    self.assertIn(ans[:60], text, f"{page}: FAQ answer not visible: {ans[:60]}")

    def test_breadcrumbs_on_guides(self):
        for g in GUIDES:
            bc = [i for i in ld_items(g) if i["@type"] == "BreadcrumbList"]
            self.assertEqual(len(bc), 1, g)
            items = bc[0]["itemListElement"]
            self.assertEqual(items[0]["item"], BASE + "/", g)
            self.assertEqual(items[-1]["item"], BASE + PAGES[g]["url"], g)


    def test_article_real_dates_and_visible_update(self):
        pages = [p for p, v in PAGES.items() if "published" in v]
        self.assertGreaterEqual(len(pages), 10)
        for page in PAGES:
            arts = [i for i in ld_items(page) if i["@type"] == "Article"]
            self.assertEqual(len(arts), 1 if page in pages else 0, page)
        for page in pages:
            v = PAGES[page]
            a = next(i for i in ld_items(page) if i["@type"] == "Article")
            h1 = re.search(r"<h1[^>]*>(.*?)</h1>", read(page), re.S).group(1)
            self.assertEqual(norm(re.sub(r"<[^>]+>", "", h1)), norm(a["headline"]), page)
            self.assertEqual(a["description"], v["description"], page)
            self.assertEqual(a["url"], BASE + v["url"], page)
            self.assertEqual(a["author"], {"@id": BASE + "/#organization"}, page)
            self.assertEqual(a["publisher"], {"@id": BASE + "/#organization"}, page)
            self.assertNotIn("aggregateRating", a)
            # real dates: published = first commit of the file; modified between published and the last commit
            git = lambda *args: subprocess.run(["git", *args], cwd=SITE, capture_output=True, text=True).stdout.split()
            first = git("log", "--follow", "--diff-filter=A", "--format=%cs", "--", page)
            last = git("log", "-1", "--format=%cs", "--", page)
            if git("status", "--porcelain", "--", page):  # uncommitted edit: about to be published today (as build_sitemap)
                import datetime
                last = [datetime.date.today().isoformat()]
            if first:
                self.assertEqual(a["datePublished"], first[-1], page)
                self.assertTrue(a["datePublished"] <= a["dateModified"] <= last[0], page)
            self.assertEqual((a["datePublished"], a["dateModified"]), (v["published"], v["modified"]), page)
            self.assertIn(f'Last updated: <time datetime="{v["modified"]}">', read(page), page)


    def test_faq_page_schema_matches_visible_questions(self):
        for page, v in PAGES.items():
            if not v.get("faq_from_page"):
                continue
            s = read(page)
            body = s[s.index('<article class="legal-body">'):s.index("</article>")]
            visible = [norm(re.sub(r"<[^>]+>", "", q)) for q in re.findall(r"<h3[^>]*>(.*?)</h3>", body, re.S)]
            faqs = [i for i in ld_items(page) if i["@type"] == "FAQPage"]
            self.assertEqual(len(faqs), 1, page)
            self.assertEqual([norm(q["name"]) for q in faqs[0]["mainEntity"]], visible, page)
            self.assertGreaterEqual(len(visible), 10, page)
            text = norm(" ".join(parse(page).text))
            text = re.sub(r"\s+([.,;:!?)])", r"\1", text).replace("( ", "(")
            for q in faqs[0]["mainEntity"]:
                self.assertIn(norm(q["acceptedAnswer"]["text"]), text, f"{page}: answer not visible: {q['name']}")


class Social(unittest.TestCase):
    def test_open_graph_and_twitter(self):
        from PIL import Image
        img = Image.open(SITE / "og-image.png")
        self.assertEqual(img.size, (1200, 630))
        for page, p in INDEXABLE.items():
            h = head(page)
            og = dict(re.findall(r'<meta property="(og:[a-z:_]+)" content="([^"]*)"', h))
            for k in ("og:type", "og:title", "og:description", "og:url", "og:image", "og:image:width", "og:image:height", "og:locale", "og:site_name"):
                self.assertIn(k, og, f"{page}: {k}")
            self.assertEqual(og["og:url"], BASE + p["url"], page)
            self.assertEqual(og["og:locale"], CFG["locales"][p["lang"]])
            alternates = re.findall(r'<meta property="og:locale:alternate" content="([^"]*)"', h)
            self.assertEqual(len(alternates), 2 if p.get("group") else 0, page)
            tw = dict(re.findall(r'<meta name="(twitter:[a-z:]+)" content="([^"]*)"', h))
            self.assertEqual(tw.get("twitter:card"), "summary_large_image", page)
            self.assertEqual(tw.get("twitter:image"), CFG["image"]["url"], page)


class Speed(unittest.TestCase):
    def test_images_sized_and_lazy(self):
        for page in PAGES:
            for i, im in enumerate(parse(page).imgs):
                self.assertIn("width", im, page)
                self.assertIn("height", im, page)
                if i > 0:
                    self.assertEqual(im.get("loading"), "lazy", page)

    def test_font_preload_and_no_stale_hosts(self):
        for page in PAGES:
            h = head(page)
            if "fonts.googleapis.com/css2" in h:
                self.assertIn('<link rel="preload" as="style" href="https://fonts.googleapis.com/css2', h, page)
            self.assertNotIn("pdftoword-production-94af.up.railway.app", read(page), page)

    def test_billing_only_on_pricing_pages_and_paddle_lazy(self):
        for page in PAGES:
            has = bool(re.search(r'<script[^>]+src="[^"]*billing\.js"', read(page)))
            self.assertEqual(has, page in ("index.html", "fr/index.html", "ar/index.html"), page)
            self.assertNotIn("cdn.paddle.com", read(page), f"{page}: Paddle.js only through billing.js")
        js = (SITE / "billing.js").read_text(encoding="utf-8")
        self.assertIn("waitUntilNeeded: function (button) { return whenNeeded(document, window, button); }", js)


class NotFound(unittest.TestCase):
    def test_404(self):
        s = read("404.html")
        self.assertIn('<meta name="robots" content="noindex, follow">', s)
        hrefs = parse("404.html").hrefs
        for h in ("/#converter", "/fr/", "/ar/", "/scanned-pdf-to-word.html", "/how-to-convert-pdf-to-word.html"):
            self.assertIn(h, hrefs)
        self.assertTrue(all(h.startswith("/") or h.startswith("http") for h in hrefs), "root-relative links only")
        self.assertIn('href="/style.css"', s)
        self.assertNotIn("supabase", s)


if __name__ == "__main__":
    unittest.main()
