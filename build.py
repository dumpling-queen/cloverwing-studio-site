#!/usr/bin/env python3
"""
Cloverwing Studio — static site generator.

Reads content/ and writes the finished website to dist/.
Standard library only: no packages to install, nothing to maintain.

    python3 build.py            build into dist/
    python3 build.py --preview  build with the preview banner shown

Rules that matter:
  * Every URL goes through link(). Never write a path starting with "/".
  * No product is hardcoded into a page — collection and product pages are
    generated from content/products.json.
  * The typewriter face is reserved for the brand tagline.
"""

import hashlib
import json
import pathlib
import shutil
import sys
from urllib.parse import urlsplit

ROOT = pathlib.Path(__file__).parent
CONTENT = ROOT / "content"
ASSETS = ROOT / "assets"
DIST = ROOT / "dist"
WARNINGS = []

PREVIEW = "--preview" in sys.argv
# --staging builds the REAL site (no preview banner, no sample product, no legal
# review notes) but keeps search engines out, for the temporary GitHub Pages
# address used to test the contact form. Without this the test site could be
# indexed and compete with the live cloverwingstudio.net in search results.
STAGING = "--staging" in sys.argv

SITE = json.loads((CONTENT / "site.json").read_text(encoding="utf-8"))
CATALOGUE = json.loads((CONTENT / "products.json").read_text(encoding="utf-8"))

# Temporarily hidden collections keep their source data and CMS fields, but
# emit no public collection pages, product pages or discovery links.
HIDDEN_COLLECTIONS = set(SITE.get("hidden_collections", []))
NAV = [item for item in SITE["nav"] if item["slug"] not in HIDDEN_COLLECTIONS]
PAGES = SITE["pages"]
BACKGROUNDS = json.loads((CONTENT / "backgrounds.json").read_text(encoding="utf-8"))
for page_slug in ("art", "photography", "cute-finds", "about", "books-learning"):
    banner = BACKGROUNDS.get(f"{page_slug}_banner")
    if banner:
        PAGES[page_slug]["hero_image"] = banner
        PAGES[page_slug]["hero_alt"] = BACKGROUNDS.get(f"{page_slug}_banner_alt", "")
books_page = PAGES["books-learning"]
books_page.setdefault("hero_image", next(c["image"] for c in SITE["collections"] if c["slug"] == "books"))
books_page.setdefault("hero_alt", next(c["alt"] for c in SITE["collections"] if c["slug"] == "books"))

WEBSITE_TEXT = json.loads((CONTENT / "website-text.json").read_text(encoding="utf-8"))
INTRO_FIELDS = {
    "books-learning": "books_intro",
    "art": "art_intro",
    "photography": "photography_intro",
    "cute-finds": "cute_finds_intro",
}
for page_slug, field in INTRO_FIELDS.items():
    PAGES[page_slug]["intro"] = WEBSITE_TEXT[field]
TAGLINE = SITE["tagline"]
PHOTOGRAPHY = json.loads((CONTENT / "photography.json").read_text(encoding="utf-8"))


def photo_product(photo):
    product = dict(photo, collection="photography", type="photograph")
    availability = photo.get("availability")
    url = (photo.get("buy_url") or "").strip()
    try:
        parts = urlsplit(url)
        valid = (parts.scheme == "https" and parts.hostname and not parts.username
                 and not any(c.isspace() for c in url) and parts.port != 0)
    except ValueError:
        valid = False
    if availability == "Available" and valid:
        product["buy_url"] = url
        product["button_label"] = photo.get("button_label") or "Buy Print"
    else:
        product.pop("buy_url", None)
        product.pop("price", None)
    return product


PHOTO_PRODUCTS = [photo_product(photo) for photo in PHOTOGRAPHY]
PRODUCTS = [p for p in CATALOGUE["products"] + PHOTO_PRODUCTS
            if p.get("status") != "hidden"
            and p["collection"] not in HIDDEN_COLLECTIONS
            and (PREVIEW or not p.get("preview_only"))]
PRICE_NOTE = SITE.get("price_note", "")
PAGE_URLS = []

# A preview-only record is reachable at its own URL so the template can be
# reviewed, but it never appears in a collection listing or in search.
LISTED = [p for p in PRODUCTS if not p.get("preview_only")]


# --------------------------------------------------------------- helpers --

def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


BASE_TOKEN = "@@BASE@@"


def link(href):
    """Relative URL, so the site works wherever it is served from: the artifact
    preview (a sub-path), GitHub Pages, a subfolder, or the domain root."""
    if href.startswith(("http://", "https://", "mailto:", "#", "data:")):
        return href
    h = href.lstrip("/")
    if h == "" or h.endswith("/"):
        h += "index.html"
    return BASE_TOKEN + h


LEGAL = CONTENT / "legal"
CONFIRMATIONS = []


def inline_md(s):
    """Bold, italics and links — everything else is escaped. Bold runs first so
    its ** pairs are already consumed before single * is read as italics."""
    import re as _re
    s = esc(s)
    s = _re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = _re.sub(r"(?<![\w*])\*(?!\s)([^*]+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    def _link(m):
        text, url = m.group(1), m.group(2)
        # Same convention as every other outbound link on the site: open in a new
        # tab and sever the window.opener handle. Internal links are left alone.
        ext = (' rel="noopener" target="_blank"'
               if url.startswith("http://") or url.startswith("https://") else "")
        return f'<a href="{url}"{ext}>{text}</a>'

    s = _re.sub(r"\[(.+?)\]\((.+?)\)", _link, s)
    return s


def render_md(text, source=""):
    """A deliberately small Markdown subset: ## headings, paragraphs, - lists,
    **bold**, [links](url) and '> CONFIRM:' callouts. Enough for the legal
    pages, small enough to never surprise anyone."""
    out, para, bullets = [], [], []

    def flush():
        if bullets:
            out.append("<ul class=\"prose__list\">" +
                       "".join(f"<li>{inline_md(x)}</li>" for x in bullets) + "</ul>")
            bullets.clear()
        if para:
            out.append(f'<p>{inline_md(" ".join(para))}</p>')
            para.clear()

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            flush(); continue
        if line.startswith("# "):
            flush(); continue                      # page title comes from config
        if line.startswith("## "):
            flush(); out.append(f"<h2>{inline_md(line[3:])}</h2>"); continue
        if line.startswith("> CONFIRM:"):
            flush()
            body = line[len("> CONFIRM:"):].strip()
            CONFIRMATIONS.append((source, body))
            # Review notes are for Josh, never for visitors: preview only.
            if PREVIEW:
                out.append('<aside class="confirm"><span class="confirm__tag">Needs your '
                           f'confirmation</span><p>{inline_md(body)}</p></aside>')
            continue
        if line.startswith("- "):
            flush() if para else None
            bullets.append(line[2:]); continue
        if bullets:
            bullets[-1] += " " + line.strip(); continue
        para.append(line.strip())
    flush()
    return "\n".join(out)


def logo(size="sm"):
    """The original Cloverwing Studio mark. Never redrawn, only scaled."""
    return (f'<img class="logo logo--{size}" src="{link("/assets/img/cloverwing-logo.webp")}" '
            f'width="220" height="234" alt="Cloverwing Studio" '
            f'{"" if size == "sm" else "fetchpriority=\'high\'"}>')



def small_variant(rel, small_w, full_w):
    """Build a srcset that offers the smaller `-sm` file ONLY when that file is
    actually present, so replacing an image is a one-file job: drop the new
    picture over the old one and the page serves it at every screen size.

    Without this check a missing `-sm` file would be requested and fail, and a
    left-behind old one would keep showing on phones after the main image was
    replaced. Warn in both of those cases rather than failing silently."""
    sm = rel.replace(".webp", "-sm.webp")
    full_path, sm_path = ASSETS / rel, ASSETS / sm
    if not sm_path.exists():
        WARNINGS.append(f"no small variant for {rel} — phones will load the full-size file")
        return None
    if full_path.exists() and sm_path.stat().st_mtime < full_path.stat().st_mtime - 2:
        WARNINGS.append(f"{sm} is OLDER than {rel} — phones would show the previous "
                        f"picture; delete {sm} or regenerate it")
        return None
    return f'srcset="{link("/assets/" + sm)} {small_w}w, {link("/assets/" + rel)} {full_w}w" '

def collection_media(c, sizes="(max-width: 520px) 90vw, (max-width: 760px) 44vw, 33vw"):
    """The homepage tiles and the About circles both call this, so supplying
    an image in site.json updates both places at once."""
    if c.get("image"):
        image = c["image"]
        source = ASSETS / image
        ss = None
        if source.is_file():
            # Key the prepared tile images to the upload bytes so a replacement
            # in Pages CMS cannot accidentally serve the previous picture.
            with source.open("rb") as file:
                key = hashlib.file_digest(file, "sha256").hexdigest()[:16]
            prepared = f"img/collections/{key}.webp"
            if (ASSETS / prepared).is_file():
                image = prepared
        if pathlib.PurePosixPath(image).suffix == ".webp":
            ss = small_variant(image, 480, 900)
        return (f'<img src="{link("/assets/" + image)}" '
                + (ss or "")
                + (f'sizes="{sizes}" ' if ss else "")
                + f'width="900" height="900" loading="lazy" '
                f'alt="{esc(c.get("alt") or c["title"])}">')
    return placeholder(c["art"], c["title"])


def handdrawn_ring(seed):
    """An irregular, sketched sage outline — two passes, as a pen would."""
    import math
    def ring(r, wobble, phase, width):
        pts = []
        for i in range(37):
            a = i / 36 * 2 * math.pi
            rr = r + math.sin(a * 3 + phase) * wobble + math.sin(a * 7 + phase * 2) * (wobble * .4)
            pts.append(f"{50 + rr * math.cos(a):.2f},{50 + rr * math.sin(a):.2f}")
        return (f'<polyline points="{" ".join(pts)}" fill="none" stroke="#8fa995" '
                f'stroke-width="{width}" stroke-linecap="round" opacity=".85"/>')
    p = seed * 1.7
    return (f'<svg class="circle__ring" viewBox="0 0 100 100" aria-hidden="true" focusable="false">'
            f'{ring(47.0, 0.9, p, 0.7)}{ring(48.6, 1.1, p + 2.1, 0.5)}</svg>')


def products_in(collection, ptype=None):
    items = [p for p in LISTED if p["collection"] == collection
             and (ptype is None or p.get("type") == ptype)]
    # These galleries follow catalogue insertion order, with the newest first.
    # New CMS entries are appended; existing display-order fields remain
    # compatible with the catalogue but do not control these two galleries.
    if collection in ("photography", "cute-finds"):
        return list(reversed(items))
    return sorted(items, key=lambda p: p.get("order", 999))


# Soft placeholder panels. Replaced wholesale when real imagery is supplied.
PLACEHOLDER_ART = {
    "books": ("#eef1e2", "#e3e9d4", """
        <g stroke="#7d8f5e" stroke-width="2.1" fill="none" stroke-linejoin="round" stroke-linecap="round">
          <rect x="50" y="144" width="100" height="21" rx="3" fill="#dbe4c9"/>
          <rect x="57" y="123" width="86" height="21" rx="3" fill="#f1f4e8"/>
          <rect x="46" y="102" width="94" height="21" rx="3" fill="#e6ecda"/>
          <path d="M60 150v9M67 150v9"/><path d="M67 129v9M74 129v9"/><path d="M56 108v9M63 108v9"/>
        </g>"""),
    "art": ("#f6ecec", "#efe2e4", """
        <g fill="none" stroke="#7d8f5e" stroke-width="2.2" stroke-linecap="round">
          <path d="M100 176V118"/>
          <path d="M100 124c-16-14-34-14-44-2 12 14 30 16 44 2Z" fill="#dde5cd"/>
          <path d="M100 124c16-14 34-14 44-2-12 14-30 16-44 2Z" fill="#dde5cd"/>
        </g>
        <g>
          <ellipse cx="100" cy="92" rx="15" ry="26" fill="#efc9cf" stroke="#dcaeb6" stroke-width="1.4"/>
          <ellipse cx="100" cy="92" rx="26" ry="15" fill="#f2d3d8" stroke="#dcaeb6" stroke-width="1.4"/>
          <circle cx="100" cy="92" r="7" fill="#e8d9a8"/>
        </g>"""),
    "photo": ("#edf0ea", "#e1e8df", """
        <g fill="none" stroke="#7d8f5e" stroke-width="2.2" stroke-linejoin="round">
          <rect x="46" y="98" width="108" height="76" rx="8" fill="#e8ecdc"/>
          <path d="M74 98l10-16h32l10 16"/>
          <circle cx="100" cy="138" r="24" fill="#f7f3e9"/>
          <circle cx="100" cy="138" r="13" fill="#dde5cd"/>
          <circle cx="136" cy="114" r="4" fill="#e8d9a8" stroke="none"/>
        </g>"""),
    "finds": ("#f3efe4", "#ebe4d2", """
        <g fill="none" stroke="#7d8f5e" stroke-width="2.2" stroke-linejoin="round">
          <rect x="52" y="118" width="96" height="60" rx="5" fill="#f2ead9"/>
          <rect x="44" y="102" width="112" height="20" rx="5" fill="#e8ecdc"/>
          <path d="M100 102v76"/>
          <path d="M100 102c-18-2-30-10-28-20 2-9 18-6 28 20Z" fill="#dde5cd"/>
          <path d="M100 102c18-2 30-10 28-20-2-9-18-6-28 20Z" fill="#dde5cd"/>
        </g>"""),
}


def placeholder(kind, label, tag="image to come"):
    top, bottom, art = PLACEHOLDER_ART[kind]
    return (
        f'<svg class="ph" viewBox="0 0 200 200" preserveAspectRatio="xMidYMid slice" role="img" '
        f'aria-label="Placeholder artwork for {esc(label)}">'
        f'<defs><linearGradient id="g-{kind}-{abs(hash(label)) % 9999}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/>'
        f'</linearGradient></defs>'
        f'<rect width="200" height="200" fill="{bottom}"/>'
        f'<rect width="200" height="200" fill="url(#g-{kind}-{abs(hash(label)) % 9999})"/>'
        f'{art}</svg>'
        + (f'<span class="ph__tag">{esc(tag)}</span>' if tag else "")
    )


ICON_SEARCH = ('<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
               'stroke-width="1.6" stroke-linecap="round" aria-hidden="true">'
               '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>')
ICON_MENU = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
             'stroke-width="1.6" stroke-linecap="round" aria-hidden="true">'
             '<path d="M4 7h16M4 12h16M4 17h16"/></svg>')
ARR = '<span class="arr">&rarr;</span>'


# ------------------------------------------------------------ components --

def header(active):
    items = "".join(
        f'<li><a class="nav__link" href="{link(i["href"])}"'
        f'{" aria-current=\"page\"" if i["slug"] == active else ""}>{esc(i["label"])}</a></li>'
        for i in NAV)
    banner = ('<div class="preview-banner"><strong>Preview</strong> &mdash; work in progress. '
              'The live site at cloverwingstudio.net is unchanged.</div>') if PREVIEW else ""
    return f"""{banner}
<header class="site-header">
  <div class="wrap site-header__inner">
    <a class="brandmark" href="{link('/')}" aria-label="Cloverwing Studio, home">{logo('sm')}</a>
    <nav class="nav" id="site-nav" aria-label="Main">
      <ul class="nav__list">{items}</ul>
    </nav>
    <div class="header__actions">
      <a class="icon-btn" href="{link('/search/')}" aria-label="Search the site">{ICON_SEARCH}</a>
      <button class="icon-btn nav-toggle" type="button" aria-expanded="false"
              aria-controls="site-nav" aria-label="Menu">{ICON_MENU}</button>
    </div>
  </div>
</header>"""


def footer():
    collections = "".join(f'<li><a href="{link(i["href"])}">{esc(i["label"])}</a></li>'
                          for i in NAV if i["slug"] in ("books", "art", "photography", "finds"))
    explore = "".join(f'<li><a href="{link(h)}">{esc(l)}</a></li>'
                      for l, h in [("About & Contact", "/about/"), ("Search", "/search/")])
    social = "".join(f'<li><a href="{esc(u)}" rel="noopener">{esc(l)}</a></li>'
                     for l, u in SITE["social"].items())
    legal = "".join(f'<li><a href="{link(h)}">{esc(l)}</a></li>'
                    for l, h in [("Privacy Policy", "/privacy/"), ("Terms of Use", "/terms/"),
                                 ("Affiliate Disclosure", "/affiliate-disclosure/")])
    return f"""
<footer class="site-footer">
  <div class="wrap">
    <div class="footer__grid">
      <div class="footer__brand">
        {logo('sm')}
        <p class="footer__brandname">{esc(SITE['name'])}</p>
        <p class="footer__tagline">{esc(TAGLINE)}</p>
      </div>
      <div>
        <h2 class="footer__heading">Collections</h2>
        <ul class="footer__list">{collections}</ul>
      </div>
      <div>
        <h2 class="footer__heading">Explore</h2>
        <ul class="footer__list">{explore}{social}</ul>
      </div>
      <div>
        <h2 class="footer__heading">The Small Print</h2>
        <ul class="footer__list">{legal}</ul>
      </div>
    </div>
    <div class="footer__bottom">
      <span>&copy; {SITE['year']} {esc(SITE['name'])}. All rights reserved.</span>
      <span>{esc(SITE['location'])}</span>
    </div>
  </div>
</footer>"""


# Each decorative wash can be replaced by a real painted texture. Drop a file
# named after the slot into assets/img/washes/ and that wash uses the picture
# instead of the CSS gradients; delete it and the gradients come back. Nothing
# is rendered for a slot with no file, so there are never placeholders.
WASH_SLOTS = {
    "ribbon": (".ribbon.wash::before", "cover", "center"),
    "closing": (".closing.wash::before", "cover", "center"),
    "footer": (".site-footer::before", "cover", "center top"),
    "title": (".page-title--wash::before", "100% 100%", "center"),
}
WASH_EXTS = (".webp", ".png", ".jpg", ".jpeg")


def wash_overrides():
    """CSS for whichever painted washes Josh has supplied. Empty until he does."""
    rules = []
    folder = ASSETS / "img" / "washes"
    for slot, (sel, size, pos) in WASH_SLOTS.items():
        found = next((folder / f"{slot}{e}" for e in WASH_EXTS
                      if (folder / f"{slot}{e}").exists()), None)
        image = BACKGROUNDS.get(slot)
        if not image and found:
            image = "img/washes/" + found.name
        if not image:
            continue
        from urllib.parse import quote
        url = link("/assets/" + quote(image, safe="/"))
        rules.append(
            f"{sel}{{background:url('{url}') no-repeat {pos}/{size};"
            # a real painted texture brings its own edges, so the gradient
            # filter and its blur must come off or they would smear it
            f"filter:none;opacity:1;}}"
        )
        if slot == "ribbon":
            rules.append(".wash::after{display:none;}")
    # One replaceable watercolour swipe for collection navigation and contact.
    # An empty or missing image restores the original button styles.
    button_image = BACKGROUNDS.get("explore_button")
    if button_image and (ASSETS / button_image).is_file():
        from urllib.parse import quote
        url = link("/assets/" + quote(button_image, safe="/"))
        rules.append(
            ".btn--explore,.btn--explore:hover,.btn--explore:focus-visible{"
            f"background:transparent url('{url}') no-repeat center/100% 100%;"
            "color:#211e19;border-color:transparent;border-radius:0;"
            "width:min(100%,20rem);min-height:5.75rem;"
            "justify-content:center;text-align:center;padding:.6em 1.1em;}"
            ".tile__cta .btn--explore,.ribbon__body .btn--explore{"
            "width:min(100%,14rem);min-height:4.5rem;padding:.45em .8em;}"
            ".contactform .btn--explore{"
            "width:min(100%,16rem);min-height:5.25rem;}"
            ".btn--explore:disabled{opacity:.55;cursor:not-allowed;transform:none;}"
        )
    if not rules:
        return ""
    return ("\n<style>/* painted washes supplied in assets/img/washes/ */\n"
            + "\n".join(rules) + "\n</style>")

def page(*, slug, active, title, description, body, path):
    # A belt-and-braces noindex on every preview and staging page: robots.txt
    # alone does not stop a page someone has linked to from being indexed.
    NOINDEX = ('\n<meta name="robots" content="noindex, nofollow">'
               if (PREVIEW or STAGING) else "")
    full_title = title if slug == "home" else f"{title} — {SITE['name']}"

    # Absolute URLs only in a production build: a preview must never claim to
    # be the live site, or search engines would index the wrong address.
    url_path = "/" + str(path).replace("index.html", "")
    social = (f'<meta property="og:image" content="{link("/assets/img/share-default.jpg")}">\n'
              f'<meta name="twitter:image" content="{link("/assets/img/share-default.jpg")}">')
    if not PREVIEW:
        abs_url = SITE["url"].rstrip("/") + url_path
        abs_img = SITE["url"].rstrip("/") + "/assets/img/share-default.jpg"
        social = (f'<link rel="canonical" href="{esc(abs_url)}">\n'
                  f'<meta property="og:url" content="{esc(abs_url)}">\n'
                  f'<meta property="og:image" content="{esc(abs_img)}">\n'
                  f'<meta property="og:image:width" content="1200">\n'
                  f'<meta property="og:image:height" content="630">\n'
                  f'<meta name="twitter:image" content="{esc(abs_img)}">')
    PAGE_URLS.append((url_path, path))
    html = f"""<!DOCTYPE html>
<html lang="en-AU">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">{NOINDEX}
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(description)}">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(SITE['name'])}">
<meta property="og:locale" content="en_AU">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(full_title)}">
<meta name="twitter:description" content="{esc(description)}">
{social}
<link rel="icon" href="{link('/assets/img/favicon.png')}" type="image/png">
<link rel="apple-touch-icon" href="{link('/assets/img/favicon.png')}">
<link rel="stylesheet" href="{link('/assets/css/site.css')}">{wash_overrides()}
</head>
<body>
<svg class="svg-defs" aria-hidden="true" focusable="false"><defs>
<filter id="wc" x="-25%" y="-25%" width="150%" height="150%" color-interpolation-filters="sRGB">
  <feTurbulence type="fractalNoise" baseFrequency="0.011 0.016" numOctaves="4" seed="7" result="noise"/>
  <feDisplacementMap in="SourceGraphic" in2="noise" scale="44"
                     xChannelSelector="R" yChannelSelector="G"/>
</filter>
</defs></svg>
<a class="skip-link" href="#main">Skip to content</a>
{header(active)}
<main id="main">
{body}
</main>
{footer()}
<script src="{link('/assets/js/site.js')}" defer></script>
</body>
</html>
"""
    html = html.replace(BASE_TOKEN, "../" * str(path).count("/"))
    out = DIST / path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


def brandblock(heading, intro, cta=None, cta_href="#gallery", align="center"):
    """Logo, wordmark, tagline, page heading, intro — shared by every page hero."""
    button = (f'<p class="hero__act"><a class="btn btn--explore" href="{cta_href}">{esc(cta)} {ARR}</a></p>'
              if cta else "")
    return f"""
    {logo('lg')}
    <p class="brandline">{esc(SITE['name'])}</p>
    <p class="tagline">{esc(TAGLINE)}</p>
    <h1 class="page-title">{esc(heading)}</h1>
    <p class="hero__lede">{esc(intro)}</p>
    {button}"""


# ------------------------------------------------------------------ pages --

def collection_tiles():
    collections = [dict(collection) for collection in SITE["collections"]
                   if collection["slug"] not in HIDDEN_COLLECTIONS]
    for collection in collections:
        tile_key = f"{collection['slug']}_tile"
        image = BACKGROUNDS.get(tile_key)
        if image:
            collection["image"] = image
            collection["alt"] = BACKGROUNDS.get(f"{tile_key}_alt", "")
    return collections
   

    
def build_home():
    from urllib.parse import quote

    flowers = []
    for side in ("left", "right"):
        image = BACKGROUNDS.get(f"home_flowers_{side}")
        if image:
            src = link("/assets/" + quote(image, safe="/"))
            flowers.append(f'<img class="home-flowers home-flowers--{side}" src="{src}" alt="">')

    tiles = "".join(f"""
      <article class="tile">
        <a class="tile__media" href="{link(t['href'])}" aria-hidden="true" tabindex="-1">{collection_media(t)}</a>
        <h3 class="tile__title"><a href="{link(t['href'])}">{esc(t['title'])}</a></h3>
        <p class="tile__text">{esc(t['text'])}</p>
        <p class="tile__cta"><a class="btn btn--ghost btn--explore" href="{link(t['href'])}">{esc(t['cta'])} {ARR}</a></p>
      </article>""" for t in collection_tiles())

    body = f"""
<section class="hero">
  {"".join(flowers)}
  <div class="wrap hero__inner">
    {logo('lg')}
    <h1 class="wordmark">{esc(SITE['name'])}</h1>
    <p class="tagline">{esc(TAGLINE)}</p>
    <p class="hero__lede">{'<br>'.join(esc(line) for line in WEBSITE_TEXT["home_intro"].splitlines())}</p>
    <p><a class="btn btn--explore" href="#collections">Explore the Collections {ARR}</a></p>
  </div>
</section>

<section class="section section--tight" id="collections" aria-labelledby="collections-heading">
  <div class="wrap">
    <h2 id="collections-heading" class="sr-only">Our collections</h2>
    <div class="tiles">{tiles}
    </div>
  </div>
</section>

<section class="ribbon wash">
  <div class="wrap ribbon__grid">
    <h2 class="ribbon__title">A creative studio for<br>curious hearts.</h2>
    <div class="ribbon__body">
      <p>Cloverwing Studio is a home for our books, photography and delightfully
      unnecessary things &mdash; all created and curated to bring a little more beauty,
      creativity and wonder into everyday life.</p>
      <p><a class="btn btn--ghost btn--explore" href="{link('/about/')}">Our Story {ARR}</a></p>
    </div>
  </div>
</section>
"""
    page(slug="home", active="home", path="index.html",
         title=f"{SITE['name']} — {TAGLINE}",
         description=("Books, photography and little treasures for a more beautiful "
                      "everyday, from Cloverwing Studio."),
         body=body)


def build_books():
    cfg = PAGES["books-learning"]
    photo = cfg.get("shelf_image")
    tops = cfg.get("shelf_tops") or []
    shelves = ""
    for n, shelf in enumerate(cfg["shelves"]):
        items = products_in("books-learning", shelf["type"])
        if items:
            contents = "".join(f"""
          <a class="book" href="{link('/p/' + p['slug'] + '/')}">
            <img class="book__cover" src="{link('/assets/' + p['image'])}"
                 srcset="{link('/assets/' + p['thumb'])} 480w, {link('/assets/' + p['image'])} 900w"
                 sizes="(max-width: 700px) 42vw, 260px"
                 width="900" height="900" loading="lazy" alt="{esc(p['alt'])}">
            <span class="book__name">{esc(p['name'])}</span>
          </a>""" for p in items)
        else:
            # Two elements on purpose: the outer one casts the shadow, the inner
            # one is the sheet of paper. A drop-shadow filter follows the paper's
            # clipped, slightly irregular edge, which a box-shadow cannot do, and
            # the clip would otherwise cut the shadow off.
            contents = f"""
          <div class="shelf__empty"><span class="note"><span class="note__ink">{esc(shelf['empty'])}</span></span></div>"""
        # With a photograph behind, each shelf is positioned so its contents
        # rest on the real plank; without one, the drawn plank is used.
        pos = ""
        if photo and n < len(tops):
            top = 0 if n == 0 else tops[n - 1]
            band_h = tops[n] - top
            style = f"top:{top}%;height:{band_h}%"
            # The name plaque is fixed to the front face of the plank BELOW the
            # books, like a museum label, so it reads as part of the furniture
            # rather than a sticker floating over the photograph. Its position is
            # worked out from the measured face, then expressed relative to this
            # shelf's own band so one rule serves both shelves.
            faces = cfg.get("plank_faces") or []
            if n < len(faces):
                f_top, f_bot = faces[n]
                f_h = f_bot - f_top
                plaque_h = f_h * 0.72                      # equal timber showing above and below
                plaque_top = f_top + (f_h - plaque_h) / 2  # centred on the face
                style += (f";--face-top:{(plaque_top - top) / band_h * 100:.2f}%"
                          f";--face-h:{plaque_h / band_h * 100:.2f}%")
            pos = f' style="{style}"'
        shelves += f"""
      <div class="shelf"{pos}>
        <p class="shelf__label"><span>{esc(shelf['label'])}</span></p>
        <div class="shelf__items">{contents}
        </div>
        <div class="shelf__plank" aria-hidden="true"></div>
      </div>"""

    body = f"""
{wide_hero("books-learning", cfg, brandblock(cfg["title"], cfg["intro"]))}

<section class="section section--tight" aria-label="The Cloverwing bookshelf">
  <div class="wrap">
    <div class="{'shelving shelving--photo' if photo else 'shelving'}"
         {f'style="--shelf-ratio:{cfg["shelf_ratio"]}"' if photo else ''}>
      {f'<img class="shelving__bg" src="{link("/assets/" + photo)}" width="2000" height="1131" alt="{esc(cfg.get("shelf_alt",""))}">' if photo
        else '<span class="ph__tag ph__tag--corner">bookshelf photograph to come</span>'}{shelves}
    </div>
  </div>
</section>
"""
    page(slug="books-learning", active="books", path="books-learning/index.html",
         title=cfg["title"], description=cfg["meta"], body=body)


PLACEHOLDER_HERO = {
    "art": ('<div class="flatlay"><div class="flatlay__paper"></div>'
            '<div class="flatlay__brush"></div><div class="flatlay__palette"></div></div>'
            '<span class="ph__tag ph__tag--corner">watercolour flat lay to come</span>'),
    "photography": ('<div class="prints"><div class="print print--a"></div>'
                    '<div class="print print--b"></div><div class="print print--c"></div></div>'
                    '<span class="ph__tag ph__tag--corner">photographs to come</span>'),
    "cute-finds": ('<div class="lifestyle"><div class="lifestyle__a"></div>'
                   '<div class="lifestyle__b"></div><div class="lifestyle__c"></div></div>'
                   '<span class="ph__tag ph__tag--corner">lifestyle photograph to come</span>'),
    "about": ('<div class="flatlay flatlay--about"><div class="flatlay__book"></div>'
              '<div class="flatlay__paper"></div><div class="flatlay__photo"></div>'
              '<div class="flatlay__brush"></div></div>'
              '<span class="ph__tag ph__tag--corner">creative flat lay to come</span>'),
}


def wide_hero(slug, cfg, copy):
    image = cfg["hero_image"]
    srcset = small_variant(image, 900, 1600) or ""
    sizes = 'sizes="100vw" ' if srcset else ""
    return f"""
<section class="hero hero--wide hero--wide-{slug}">
  <img class="hero__wide-image" src="{link('/assets/' + image)}" {srcset}{sizes}
       alt="{esc(cfg.get('hero_alt', ''))}" fetchpriority="high">
  <div class="wrap hero__wide-inner">
    <div class="hero__wide-copy">{copy}</div>
  </div>
</section>
"""


def build_collection(slug, active, art_key):
    cfg = PAGES[slug]
    items = products_in(slug)

    if items:
        cards = "".join(f"""
        <article class="card">
          <a class="card__media" href="{link('/p/' + p['slug'] + '/')}">
            <img src="{link('/assets/' + p['image'])}" width="900" height="900"
                 loading="lazy" alt="{esc(p['alt'])}">
          </a>
          <h3 class="card__title"><a href="{link('/p/' + p['slug'] + '/')}">{esc(p['name'])}</a></h3>
          {f'<p class="card__text">{esc(p["short_description"])}</p>' if p.get("short_description") else ""}
        </article>""" for p in items)
        gallery = f'<div class="cards">{cards}\n      </div>'
    else:
        gallery = f"""
      <div class="empty">
        <p class="empty__title">{esc(cfg['empty_title'])}</p>
        <p class="empty__note">{esc(cfg['empty_note'])}</p>
      </div>"""

    disclosure = ""
    if cfg.get("disclosure"):
        disclosure = f"""
      <p class="disclosure"><strong>Affiliate disclosure.</strong> {esc(cfg['disclosure'])}
      <a href="{link('/affiliate-disclosure/')}">Read more</a>.</p>"""

    body = f"""
{wide_hero(slug, cfg, brandblock(cfg["title"], cfg["intro"], cfg["cta"], "#gallery"))}

<section class="section section--gallery" id="gallery" aria-labelledby="gallery-heading">
  <div class="wrap">
    <div class="section__head">
      <h2 id="gallery-heading" class="rule-head">{esc(cfg['gallery_heading'])}</h2>
    </div>{disclosure}{gallery}
  </div>
</section>
"""
    page(slug=slug, active=active, path=f"{slug}/index.html",
         title=cfg["title"], description=cfg["meta"], body=body)


ICON_EXT = ('<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<path d="M14 4h6v6"/><path d="M20 4 11 13"/>'
            '<path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>')
ICON_TICK = ('<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
             'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
             '<path d="m4 12.5 5 5L20 6.5"/></svg>')
ICON_HEART = ('<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
              'stroke-width="1.6" aria-hidden="true"><path d="M12 20s-7-4.5-7-9.5A3.8 3.8 0 0 1 12 8a3.8 '
              '3.8 0 0 1 7 2.5C19 15.5 12 20 12 20Z"/></svg>')

ICON_HEART_LG = ('<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                 'stroke-width="1.3" aria-hidden="true"><path d="M12 20s-7-4.5-7-9.5A3.8 3.8 0 0 1 12 8a3.8 '
                 '3.8 0 0 1 7 2.5C19 15.5 12 20 12 20Z"/></svg>')

CURRENCY = {"AUD": "AU$", "USD": "US$", "GBP": "£", "EUR": "€", "NZD": "NZ$"}


def collection_label(slug):
    for i in NAV:
        if i["href"].strip("/") == slug:
            return i["label"]
    return slug.replace("-", " ").title()


def build_product_pages():
    """One template for every collection. Every block below is optional and
    appears only when the catalogue record carries it."""
    for p in PRODUCTS:
        photo = p.get("type") == "photograph"
        coming = (p.get("availability") == "Coming Soon" if photo
                  else p.get("status") == "coming-soon")

        # --- image gallery: primary plus optional thumbnails -----------------
        shots = [p["image"]] + list(p.get("images") or [])
        thumbs = ""
        if len(shots) > 1:
            buttons = "".join(
                f'<button class="thumb{" is-current" if n == 0 else ""}" type="button" '
                f'data-full="{link("/assets/" + s)}" aria-label="Show image {n + 1}"'
                f'{" aria-current=\'true\'" if n == 0 else ""}>'
                f'<img src="{link("/assets/" + s)}" width="200" height="200" loading="lazy" alt=""></button>'
                for n, s in enumerate(shots))
            thumbs = f'<div class="thumbs" role="group" aria-label="More images">{buttons}</div>'

        # --- price: a figure, or Check current price, or nothing -------------
        price_html, price_note = "", ""
        if p.get("price"):
            sym = CURRENCY.get(p.get("currency") or "AUD", "")
            price_html = (f'<p class="product__price">{esc(sym)}{esc(p["price"])}'
                          f'<sup aria-hidden="true">*</sup></p>')
            price_note = f'<p class="product__note">*{esc(PRICE_NOTE)}</p>'
        elif p.get("buy_url") and p.get("is_affiliate"):
            # Amazon and similar forbid stale prices, so never carry one by hand.
            price_html = '<p class="product__price product__price--check">Check current price</p>'

        # --- purchase buttons, or an honest pending state --------------------
        # `retailers` is a list, so another shop, another country or an affiliate
        # link is a data edit, never a template change. Each entry carries its own
        # label and URL, editable independently. A record with no `retailers` falls
        # back to the single `buy_url` + `button_label` pair, so older records and
        # anything a future dashboard writes both keep working.
        def retailer_button(label, url, affiliate):
            rel = "noopener" + (" sponsored" if affiliate else "")
            ext = "" if url.startswith("#") else ' target="_blank"'
            return (f'<a class="btn btn--lg" href="{esc(url)}" rel="{rel}"{ext}>'
                    f'{esc(label)} {ICON_EXT}</a>')

        shops = [r for r in (p.get("retailers") or [])
                 if r.get("url") and r.get("label") and r.get("status", "published") == "published"]
        shops.sort(key=lambda r: r.get("order", 99))

        if coming:
            act = '<p class="pending">Coming soon.</p>'
        elif photo and not p.get("buy_url"):
            act = ""
        elif shops:
            buttons = "".join(retailer_button(r["label"], r["url"], r.get("is_affiliate"))
                              for r in shops)
            act = (f'<div class="product__act product__act--multi">{buttons}</div>'
                   '<p class="product__shopnote">Prices and delivery times are set by each '
                   'retailer — follow a link above for the current details.</p>')
        elif p.get("buy_url"):
            act = (f'<p class="product__act">'
                   f'{retailer_button(p["button_label"], p["buy_url"], p.get("is_affiliate"))}</p>')
        else:
            act = '<p class="pending">A purchase link for this title is being confirmed.</p>'

        bits = []
        if p.get("badge"):
            bits.append(f'<p class="badge">{esc(p["badge"])} {ICON_HEART}</p>')
        bits.append(f'<h1 class="product__name">{esc(p["name"])}</h1>')
        # Optional subtitle. The main title is never replaced — this sits under it.
        if p.get("subtitle"):
            bits.append(f'<p class="product__subtitle">{esc(p["subtitle"])}</p>')
        if p.get("tagline"):
            bits.append(f'<p class="product__tagline">{esc(p["tagline"])}</p>')
        bits.append(price_html)
        # Optional one-line product facts ("32-page paperback"). Any product may
        # carry it or leave it out; nothing is assumed about a product's format.
        if p.get("product_info"):
            bits.append(f'<p class="product__spec">{esc(p["product_info"])}</p>')
        # Buying comes first: the buttons and their pricing note sit directly under
        # the product facts, so a reader who already knows the book never has to
        # scroll past the description to reach them.
        bits.append(act)
        bits.append(price_note)
        if p.get("is_affiliate"):
            bits.append(f'<p class="disclosure disclosure--inline">'
                        f'<span class="disclosure__label">Affiliate link</span> '
                        f'Cloverwing Studio may earn a small commission at no extra cost to you. '
                        f'<a href="{link("/affiliate-disclosure/")}">Read more</a>.</p>')
        for field in ("short_description", "full_description"):
            if p.get(field):
                # Descriptions are Markdown in the catalogue, so a blurb keeps its
                # paragraph breaks, **bold**, *italics* and - bullet lists exactly
                # as written, and a dashboard can edit the same plain text later.
                bits.append(f'<div class="product__prose">{render_md(p[field])}</div>')
        if p.get("features"):
            lis = "".join(f'<li>{ICON_TICK}<span>{esc(f)}</span></li>' for f in p["features"])
            bits.append(f'<ul class="features">{lis}</ul>')

        sample = ('<p class="sample-flag">Sample entry &mdash; this shows how a product page looks. '
                  'It is not a recommendation and never appears on the live site.</p>'
                  if p.get("preview_only") else "")

        crumb_cat = (f' <span aria-hidden="true">&rsaquo;</span> <span>{esc(p["category"])}</span>'
                     if p.get("category") else "")

        body = f"""
<section class="section section--tight">
  <div class="wrap">
    {sample}
    <nav class="crumbs" aria-label="Breadcrumb">
      <a href="{link('/' + p['collection'] + '/')}">{esc(collection_label(p['collection']))}</a>{crumb_cat}
    </nav>
    <div class="product">
      <div class="product__media">
        <img id="product-image" src="{link('/assets/' + p['image'])}" width="900" height="900"
             alt="{esc(p['alt'])}" fetchpriority="high">
        {thumbs}
      </div>
      <div class="product__detail">
        {"".join(x for x in bits if x)}
      </div>
    </div>
  </div>
</section>
"""
        page(slug=p["slug"],
             active="books" if p["collection"] == "books-learning" else p["collection"],
             path=f"p/{p['slug']}/index.html", title=p["name"],
             description=(p.get("short_description") or p.get("tagline")
                          or f"{p['name']} from {SITE['name']}."),
             body=body)


# ------------------------------------------------------------------ search --

SEARCHABLE_PAGES = [
    ("Home", "/", "home", "books art photography cute finds treasures"),
    ("Books & Learning", "/books-learning/", "collection", "picture books workbooks children reading learning"),
    ("Art", "/art/", "collection", "original watercolour artwork prints painting"),
    ("Art & Photography", "/photography/", "collection", "photographs prints fine art decorative"),
    ("Cute Finds", "/cute-finds/", "collection", "gifts treasures homewares discoveries"),
    ("About & Contact", "/about/", "page", "about story contact email enquiry"),
    ("Privacy Policy", "/privacy/", "page", "privacy data information"),
    ("Terms of Use", "/terms/", "page", "terms conditions use"),
    ("Affiliate Disclosure", "/affiliate-disclosure/", "page", "affiliate commission links disclosure"),
]


def build_search_index():
    import json as _json
    entries = []
    for p in LISTED:
        entries.append({
            "title": p["name"],
            "url": f"p/{p['slug']}/index.html",
            "kind": collection_label(p["collection"]),
            "text": " ".join(filter(None, [p.get("short_description"), p.get("tagline"),
                                           p.get("category"), p.get("type", "").replace("-", " ")])),
            "image": "assets/" + p["image"],
        })
    for title, href, kind, words in SEARCHABLE_PAGES:
        if href.strip("/") in HIDDEN_COLLECTIONS:
            continue
        entries.append({"title": title, "url": href.lstrip("/") or "index.html",
                        "kind": "Page" if kind == "page" else "Collection",
                        "text": words, "image": None})
    (DIST / "search-index.json").write_text(
        _json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    return len(entries)


def build_search():
    cfg = PAGES["search"]
    body = f"""
<section class="hero hero--page">
  <div class="wrap hero__inner">{brandblock(cfg['title'], cfg['intro'])}
  </div>
</section>

<section class="section section--tight">
  <div class="wrap searchwrap">
    <form class="searchbar" role="search" action="" method="get"
          data-index="{link('/search-index.json')}" data-base="{BASE_TOKEN}">
      <label class="sr-only" for="q">Search Cloverwing Studio</label>
      <input id="q" name="q" type="search" autocomplete="off"
             placeholder="{esc(cfg['placeholder'])}">
      <button class="btn" type="submit">Search</button>
    </form>
    <p class="searchstatus" id="search-status" role="status">{esc(cfg['empty'])}</p>
    <div class="results" id="search-results"></div>
    <template id="tpl-none">
      <div class="empty">
        <p class="empty__title">{esc(cfg['none_title'])}</p>
        <p class="empty__note">{esc(cfg['none_note'])}</p>
      </div>
    </template>
  </div>
</section>
"""
    page(slug="search", active="", path="search/index.html",
         title=cfg["title"], description=cfg["meta"], body=body)



def contact_form():
    cfg = PAGES["about"]
    f = cfg["fields"]
    key = (SITE["contact"].get("web3forms_key") or "").strip()
    connected = bool(key)

    if not connected:
        notice = (f'<p class="formnotice">{esc(cfg["not_connected"])}</p>')
        attrs = ' data-connected="false"'
        hidden = ""
        dis = " disabled"
    else:
        notice = ""
        attrs = ' data-connected="true"'
        # No hidden subject: the visitor's own subject becomes the email subject,
        # so the inbox is scannable. JS fills a default if they leave it blank.
        hidden = (f'<input type="hidden" name="access_key" value="{esc(key)}">'
                  f'<input type="hidden" name="from_name" value="{esc(SITE["name"])} website">')
        dis = ""

    return f"""
    <form class="contactform" id="contact-form" method="POST"
          action="{esc(SITE['contact']['endpoint'])}"{attrs}
          data-success="{esc(cfg['success'])}" data-error="{esc(cfg['error'])}"
          data-sending="{esc(cfg['sending'])}"
          data-default-subject="{esc(SITE['contact']['subject_prefix'])}">
      {hidden}
      <div class="hp" aria-hidden="true">
        <label>Leave this field empty
          <input type="checkbox" name="botcheck" tabindex="-1" autocomplete="off"></label>
      </div>
      {notice}
      <div class="field">
        <label for="cf-name">{esc(f['name'])}</label>
        <input id="cf-name" name="name" type="text" autocomplete="name" required{dis}>
      </div>
      <div class="field">
        <label for="cf-email">{esc(f['email'])}</label>
        <input id="cf-email" name="email" type="email" autocomplete="email" required{dis}>
      </div>
      <div class="field">
        <label for="cf-subject">{esc(f['subject'])}</label>
        <input id="cf-subject" name="subject" type="text"{dis}>
      </div>
      <div class="field">
        <label for="cf-message">{esc(f['message'])}</label>
        <textarea id="cf-message" name="message" rows="6" required{dis}></textarea>
      </div>
      <p class="field__act">
        <button class="btn btn--lg btn--explore" type="submit"{dis}>{esc(cfg['submit'])}</button>
      </p>
      <p class="formstatus" id="form-status" role="status" aria-live="polite"></p>
    </form>"""


def build_about():
    cfg = PAGES["about"]
    paras = "".join(
        f'<p class="{"about__emph" if i == cfg.get("emphasis_index") else "about__p"}">{esc(x)}</p>'
        for i, x in enumerate(cfg["paragraphs"]))

    circles = "".join(f"""
        <a class="circle" href="{link(c['href'])}">
          <span class="circle__media">{collection_media(c, sizes="200px")}{handdrawn_ring(n)}</span>
          <span class="circle__label">{esc(c['title'])}</span>
        </a>""" for n, c in enumerate(collection_tiles()))

    intro = f"""
      {logo('lg')}
      <p class="brandline">{esc(SITE['name'])}</p>
      <p class="tagline">{esc(TAGLINE)}</p>
      <h1 class="page-title page-title--wash">{esc(cfg['title'])}</h1>
      <div class="about__text">{paras}</div>"""
    body = f"""
{wide_hero("about", cfg, intro)}

<section class="section section--tight circles-band" aria-label="Our collections">
  <div class="wrap circles">{circles}
  </div>
</section>

<section class="closing wash">
  <div class="wrap">
    <p class="closing__text">{ICON_HEART_LG}{esc(cfg['closing'])}</p>
  </div>
</section>

<section class="section" id="contact" aria-labelledby="contact-heading">
  <div class="wrap contactwrap">
    <div class="section__head">
      <h2 id="contact-heading" class="rule-head">{esc(cfg['contact_heading'])}</h2>
      <p class="contact__intro">{esc(cfg['contact_intro'])}</p>
    </div>
    {contact_form()}
  </div>
</section>
"""
    page(slug="about", active="about", path="about/index.html",
         title="About & Contact", description=cfg["meta"], body=body)


# Search engines rewrite a description that is only a few words long, so each
# legal page says what is actually on it.
LEGAL_META = {
    "privacy": ("How Cloverwing Studio handles the information you send through "
                "the contact form, what is stored, and how to ask for it to be removed."),
    "terms": ("The terms for using the Cloverwing Studio website, including links "
              "to outside retailers, copyright in our books and artwork, and how to reach us."),
    "affiliate-disclosure": ("Where Cloverwing Studio may earn a commission on a "
                             "recommendation, how those links are marked, and what it means for you."),
}

def build_legal():
    for fname, slug, title in [("privacy.md", "privacy", "Privacy Policy"),
                               ("terms.md", "terms", "Terms of Use"),
                               ("affiliate-disclosure.md", "affiliate-disclosure",
                                "Affiliate Disclosure")]:
        src = (LEGAL / fname).read_text(encoding="utf-8")
        # Dates live in site.json, so updating one is a data edit rather than
        # a hunt through the prose. A page with no date simply shows none.
        when = (SITE.get("legal_updated") or {}).get(slug)
        updated = (f'<p class="page-updated">Last updated {esc(when)}</p>'
                   if when else "")
        draft = ('<p class="draftnote"><strong>Draft for your review.</strong> This page was '
                 'written for an Australian creative business that sends customers to external '
                 'retailers. It is not legal advice and nothing here claims compliance with any '
                 'law. Please read it, fill in the items marked below, and have it checked if '
                 'you want certainty.</p>') if PREVIEW else ""
        body = f"""
<section class="hero hero--page hero--legal">
  <div class="wrap hero__inner">
    {logo('lg')}
    <p class="brandline">{esc(SITE['name'])}</p>
    <p class="tagline">{esc(TAGLINE)}</p>
    <h1 class="page-title">{esc(title)}</h1>
    {updated}
  </div>
</section>
<section class="section section--tight">
  <div class="wrap prose">
    {draft}
    {render_md(src, source=title)}
  </div>
</section>
"""
        page(slug=slug, active="", path=f"{slug}/index.html", title=title,
             description=LEGAL_META.get(slug, f"{title} for {SITE['name']}."),
             body=body)


def build_404():
    body = f"""
<section class="hero">
  <div class="wrap hero__inner">
    {logo('lg')}
    <h1 class="wordmark wordmark--sm">A little lost amongst&nbsp;the&nbsp;clovers?</h1>
    <p class="hero__lede">This page seems to have wandered off.</p>
    <p><a class="btn" href="{link('/')}">Return Home {ARR}</a></p>
  </div>
</section>
"""
    page(slug="404", active="", path="404.html", title="Page not found",
         description="That page could not be found. Browse the Cloverwing Studio collections of picture books, workbooks, art and photography, and cute finds instead.", body=body)



def build_sitemap_and_robots():
    base = SITE["url"].rstrip("/")
    urls = sorted({u for u, p in PAGE_URLS if not str(p).endswith("404.html")})
    entries = "".join(f"  <url><loc>{esc(base + u)}</loc></url>\n" for u in urls)
    (DIST / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + entries + "</urlset>\n", encoding="utf-8")

    if PREVIEW or STAGING:
        # Neither the preview nor the temporary test address may be indexed.
        robots = "User-agent: *\nDisallow: /\n"
    else:
        robots = f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n"
    (DIST / "robots.txt").write_text(robots, encoding="utf-8")
    return len(urls)


def main():
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    shutil.copytree(ASSETS, DIST / "assets")

    build_home()
    build_books()
    if "art" not in HIDDEN_COLLECTIONS:
        build_collection("art", "art", "art")
    build_collection("photography", "photography", "photo")
    build_collection("cute-finds", "finds", "finds")
    build_product_pages()
    build_search()
    build_about()
    build_legal()
    build_404()

    n = build_search_index()
    pages_in_sitemap = build_sitemap_and_robots()
    files = sorted(p.relative_to(DIST) for p in DIST.rglob("*.html"))
    print(f"Built {len(files)} pages, a {n}-entry search index and a "
          f"{pages_in_sitemap}-URL sitemap into {DIST}:")
    if CONFIRMATIONS:
        where = "shown on the preview" if PREVIEW else "HIDDEN from the live pages"
        print(f"\n  {len(CONFIRMATIONS)} item(s) still need Josh's confirmation ({where}):")
        for src, msg in CONFIRMATIONS:
            print(f"    - {src}: {msg[:72]}...")
        if not PREVIEW:
            print("\n  *** The legal pages are not ready to publish while these are open. ***")
    if WARNINGS:
        print(f"\n  {len(set(WARNINGS))} image warning(s):")
        for w in sorted(set(WARNINGS)):
            print(f"    ! {w}")
    for f in files:
        print(f"  /{f}")


if __name__ == "__main__":
    main()
