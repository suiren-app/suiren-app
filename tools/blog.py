#!/usr/bin/env python3
"""Build the Suiren blog.

Write a post as a Markdown file in blog/posts/ (copy blog/posts/_template.md),
then run from the repo root:

    python3 tools/blog.py

It writes:
  blog/<slug>/index.html   one page per post
  blog/index.html          the blog home, newest first
  blog/feed.xml            RSS feed
  sitemap.xml              every page on the site, for search engines

Only the Python standard library is needed. Commit the generated files too:
GitHub Pages serves them as they are.

Front matter (between the --- lines at the top of a post):
  title        the headline (also the browser tab and search result title)
  description  one or two sentences, ~150 characters, shown in Google and link previews
  date         YYYY-MM-DD
  slug         the URL: suirenapp.com/blog/<slug>/ (lowercase-with-dashes; never change once live)
  image        optional, path from the site root, e.g. /img/shots/01-pond.jpg (link preview + top of post)
  image_alt    optional, describes the image
  updated      optional, YYYY-MM-DD when you change a live post
  draft        optional, "true" keeps the post off the site
               (python3 tools/blog.py --drafts builds drafts too, for a local preview only: don't commit that)

A section headed "## Questions people ask" with "### Question?" lines and short
answers becomes FAQ structured data, which can show up right in Google results.

Markdown supported: ## and ### headings, | tables |, paragraphs, - and 1. lists, > quotes,
**bold**, *italic*, [links](url), ![images](src), and a line with only --- for a divider.
Raw HTML lines (starting with <) pass through untouched.
"""
import datetime as dt
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://suirenapp.com"
POSTS_DIR = os.path.join(ROOT, "blog", "posts")
APP_STORE = "https://apps.apple.com/app/apple-store/id6826411943?pt=129100918&amp;ct=site-blog&amp;mt=8"
DEFAULT_IMAGE = "/img/og.jpg"

# Pages listed in sitemap.xml besides the blog. Keep in step with the site.
STATIC_PAGES = ["/", "/whats-new/", "/community/", "/support/", "/accessibility/", "/privacy/", "/terms/"]


# ---------- tiny Markdown ----------

def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)",
                  lambda m: f'<img src="{m.group(2)}" alt="{html.escape(m.group(1))}" loading="lazy">', text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    return text


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def markdown(src):
    out, para, lst, quote = [], [], None, []

    def flush():
        nonlocal para, lst, quote
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para = []
        if lst:
            tag, items = lst
            out.append(f"<{tag}>" + "".join(f"<li>{inline(i)}</li>" for i in items) + f"</{tag}>")
            lst = None
        if quote:
            out.append("<blockquote><p>" + inline(" ".join(quote)) + "</p></blockquote>")
            quote = []

    table = []

    def flush_table():
        nonlocal table
        rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in table
                if not re.fullmatch(r"\|?[\s:|-]+\|?", r.strip())]
        table = []
        if not rows:
            return
        head, body = rows[0], rows[1:]
        out.append('<div class="table-wrap"><table><thead><tr>' + "".join(f"<th>{inline(c)}</th>" for c in head)
                   + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
                   + "</tbody></table></div>")

    for raw in src.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if s.startswith("|"):
            flush(); table.append(s); continue
        if table:
            flush_table()
        if not s:
            flush(); continue
        m = re.match(r"^(#{2,3})\s+(.*)$", s)
        if m:
            flush()
            n = len(m.group(1))
            out.append(f'<h{n} id="{slugify(m.group(2))}">{inline(m.group(2))}</h{n}>')
            continue
        if s == "---":
            flush(); out.append("<hr>"); continue
        if s.startswith("<"):
            flush(); out.append(s); continue
        m = re.match(r"^([-*]|\d+\.)\s+(.*)$", s)
        if m:
            tag = "ol" if m.group(1)[0].isdigit() else "ul"
            if para or quote or (lst and lst[0] != tag):
                flush()
            if not lst:
                lst = (tag, [])
            lst[1].append(m.group(2)); continue
        if s.startswith(">"):
            if para or lst:
                flush()
            quote.append(s.lstrip("> ").strip()); continue
        if lst and raw.startswith((" ", "\t")):
            lst[1][-1] += " " + s; continue
        if lst or quote:
            flush()
        para.append(s)
    flush()
    if table:
        flush_table()
    return "\n".join(out)


# ---------- posts ----------

def read_post(path):
    text = open(path, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        sys.exit(f"{path}: missing front matter")
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"')
    for k in ("title", "description", "date", "slug"):
        if not meta.get(k):
            sys.exit(f"{path}: front matter needs {k}")
    meta["body"] = m.group(2)
    meta["day"] = dt.date.fromisoformat(meta["date"])
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", meta["slug"]):
        sys.exit(f"{path}: slug should be lowercase-with-dashes")
    if len(meta["description"]) > 170:
        print(f"note: {meta['slug']} description is {len(meta['description'])} characters; Google shows about 155")
    return meta


def faqs(body):
    """Questions under a '## Questions people ask' (or '## FAQ') heading, each a ### line + its answer."""
    m = re.search(r"^##\s+(Questions people ask|FAQ|Frequently asked questions)\s*$(.*?)(?=^##\s|\Z)", body, re.M | re.S | re.I)
    if not m:
        return []
    pairs = []
    for q, a in re.findall(r"^###\s+(.+?)\s*$(.*?)(?=^###\s|\Z)", m.group(2), re.M | re.S):
        text = re.sub(r"<[^>]+>", "", inline(" ".join(a.split())))
        text = re.sub(r"\*\*|\*", "", html.unescape(text))
        if text:
            pairs.append((q.strip(), text))
    return pairs


def nice(day):
    return f"{day:%B} {day.day}, {day.year}"


def minutes(body):
    words = len(re.findall(r"\w+", re.sub(r"<[^>]+>", " ", body)))
    return max(1, round(words / 220))


def esc(s):
    return html.escape(s, quote=True)


HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<meta name="apple-itunes-app" content="app-id=6826411943">
<link rel="canonical" href="{url}">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="Suiren">
<meta property="og:title" content="{og_title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{image}">
<meta name="twitter:card" content="summary_large_image">
{extra_meta}<link rel="alternate" type="application/rss+xml" title="The Suiren blog" href="{site}/blog/feed.xml">
<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Shippori+Mincho:wght@500;700;800&family=Zen+Kaku+Gothic+New:wght@400;500;700&display=swap">
<link rel="stylesheet" href="/style.css">
<script type="application/ld+json">
{ld}
</script>
<script data-goatcounter="https://suirenapp.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
</head>
<body>
<header class="site">
  <div class="wrap">
    <a class="brand" href="/"><img src="/img/icon-64.png" alt="" width="28" height="28">Suiren<span>睡蓮</span></a>
    <nav>
      <a href="/whats-new/">What's new</a>
      <a href="/blog/" aria-current="page">Blog</a>
      <a href="/community/">Community</a>
      <a href="/support/">Support</a>
      <a href="/privacy/">Privacy</a>
      <a href="/terms/">Terms</a>
    </nav>
  </div>
</header>
<main>
  <div class="wrap">
"""

FOOT = """  </div>
</main>
<footer class="site">
  <div class="wrap">
    <a href="/whats-new/">What's new</a><a href="/blog/">Blog</a><a href="/community/">Community</a><a href="/support/">Support</a><a href="/accessibility/">Accessibility</a><a href="/privacy/">Privacy Policy</a><a href="/terms/">Terms of Use</a><a href="/blog/feed.xml">RSS</a><a href="{app}">App Store</a>
    <p>Suiren: Koi Pond Habit Tracker, for iPhone. Made by Marcin Knara.</p>
    <p class="legal">Apple, the Apple logo, iPhone and App Store are trademarks of Apple Inc., registered in the U.S. and other countries.</p>
  </div>
</footer>
</body>
</html>
""".replace("{app}", APP_STORE)

CTA = f"""    <aside class="card get-card blog-cta">
      <img class="cta-icon" src="/img/icon-64.png" alt="" width="56" height="56">
      <div>
        <h2>Raise a koi, keep a habit!</h2>
        <p>Suiren turns every habit into a koi that grows a little each day you keep it. Free on iPhone.</p>
      </div>
      <a class="badge" href="{APP_STORE}"><img src="/img/app-store-badge.svg" alt="Download on the App Store" width="150" height="50"></a>
    </aside>
"""

PUBLISHER = {"@type": "Organization", "name": "Suiren", "url": SITE + "/",
             "logo": {"@type": "ImageObject", "url": SITE + "/img/icon-512.png"}}


def ld(obj):
    return json.dumps(obj, ensure_ascii=False, indent=None).replace("</", "<\\/")


def card(p, level="h2"):
    return (f'    <article class="post-card">\n'
            f'      <p class="meta"><time datetime="{p["date"]}">{nice(p["day"])}</time> · {minutes(p["body"])} min read</p>\n'
            f'      <{level}><a href="/blog/{p["slug"]}/">{esc(p["title"])}</a></{level}>\n'
            f'      <p>{esc(p["description"])}</p>\n'
            f'      <p class="more-link" aria-hidden="true">Read the post →</p>\n'
            f'    </article>\n')


def post_page(p, others):
    url = f"{SITE}/blog/{p['slug']}/"
    image = SITE + (p.get("image") or DEFAULT_IMAGE)
    modified = p.get("updated") or p["date"]
    data = [{
        "@context": "https://schema.org", "@type": "BlogPosting",
        "headline": p["title"], "description": p["description"],
        "datePublished": p["date"], "dateModified": modified,
        "image": image, "url": url, "mainEntityOfPage": url,
        "author": {"@type": "Person", "name": "Marcin Knara", "url": SITE + "/"},
        "publisher": PUBLISHER,
    }, {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Suiren", "item": SITE + "/"},
            {"@type": "ListItem", "position": 2, "name": "Blog", "item": SITE + "/blog/"},
            {"@type": "ListItem", "position": 3, "name": p["title"], "item": url},
        ],
    }]
    faq = faqs(p["body"])
    if faq:
        data.append({"@context": "https://schema.org", "@type": "FAQPage",
                     "mainEntity": [{"@type": "Question", "name": q,
                                     "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]})
    extra = (f'<meta property="article:published_time" content="{p["date"]}">\n'
             f'<meta property="article:modified_time" content="{modified}">\n'
             f'<meta property="article:author" content="Marcin Knara">\n')
    out = HEAD.format(title=esc(p["title"]) + " · Suiren", description=esc(p["description"]),
                      url=url, og_type="article", og_title=esc(p["title"]), image=image,
                      extra_meta=extra, site=SITE, ld=ld(data))
    out += '    <p class="crumbs"><a href="/blog/">← The Suiren blog</a></p>\n'
    out += '    <article class="post">\n'
    out += f'      <h1>{esc(p["title"])}</h1>\n'
    out += (f'      <p class="meta">By Marcin, who makes Suiren · <time datetime="{p["date"]}">{nice(p["day"])}</time>'
            f' · {minutes(p["body"])} min read</p>\n')
    if p.get("image"):
        out += (f'      <figure class="post-hero"><img src="{esc(p["image"])}" alt="{esc(p.get("image_alt", ""))}"></figure>\n')
    out += "      <div class=\"post-body\">\n" + markdown(p["body"]) + "\n      </div>\n"
    out += "    </article>\n"
    out += CTA
    if others:
        out += '    <section class="more">\n      <h2>More from the pond</h2>\n'
        out += '      <div class="post-list">\n' + "".join(card(o, "h3") for o in others[:3]) + "      </div>\n"
        out += '      <p><a href="/blog/">See every post →</a></p>\n    </section>\n'
    return out + FOOT


def index_page(posts):
    url = SITE + "/blog/"
    data = {"@context": "https://schema.org", "@type": "Blog", "name": "The Suiren blog",
            "url": url, "publisher": PUBLISHER,
            "blogPost": [{"@type": "BlogPosting", "headline": p["title"],
                          "url": f"{SITE}/blog/{p['slug']}/", "datePublished": p["date"]} for p in posts]}
    desc = "Stories from the pond: habit tips, koi, cozy routines and behind-the-scenes notes from the maker of Suiren, the koi pond habit tracker for iPhone."
    out = HEAD.format(title="The Suiren blog · Habits, koi and calm", description=esc(desc), url=url,
                      og_type="website", og_title="The Suiren blog", image=SITE + DEFAULT_IMAGE,
                      extra_meta="", site=SITE, ld=ld(data))
    out += "    <h1>The Suiren blog</h1>\n"
    out += ('    <p class="lede">Stories from the pond! Habit tips, koi facts, cozy routines, '
            'and peeks behind the scenes of Suiren.</p>\n')
    out += ('    <div class="post-list">\n' + "".join(card(p) for p in posts) + "    </div>\n") if posts else "    <p>The first post is on its way!</p>\n"
    out += CTA
    return out + FOOT


def rss(posts):
    items = []
    for p in posts[:20]:
        url = f"{SITE}/blog/{p['slug']}/"
        when = dt.datetime.combine(p["day"], dt.time(12)).strftime("%a, %d %b %Y %H:%M:%S +0000")
        items.append(f"""  <item>
    <title>{esc(p['title'])}</title>
    <link>{url}</link>
    <guid>{url}</guid>
    <pubDate>{when}</pubDate>
    <description>{esc(p['description'])}</description>
  </item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
  <title>The Suiren blog</title>
  <link>{SITE}/blog/</link>
  <atom:link href="{SITE}/blog/feed.xml" rel="self" type="application/rss+xml"/>
  <description>Stories from the pond, from the maker of Suiren: Koi Pond Habit Tracker.</description>
  <language>en-us</language>
{chr(10).join(items)}
</channel>
</rss>
"""


def sitemap(posts):
    urls = [(SITE + path, None) for path in STATIC_PAGES]
    urls.append((SITE + "/blog/", posts[0].get("updated") or posts[0]["date"] if posts else None))
    urls += [(f"{SITE}/blog/{p['slug']}/", p.get("updated") or p["date"]) for p in posts]
    rows = []
    for loc, mod in urls:
        rows.append(f"  <url><loc>{loc}</loc>" + (f"<lastmod>{mod}</lastmod>" if mod else "") + "</url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(rows) + "\n</urlset>\n")


def write(rel, text):
    path = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote", rel)


def main():
    with_drafts = "--drafts" in sys.argv
    posts = []
    for name in sorted(os.listdir(POSTS_DIR)):
        if name.endswith(".md") and not name.startswith("_"):
            p = read_post(os.path.join(POSTS_DIR, name))
            if with_drafts or p.get("draft", "").lower() != "true":
                posts.append(p)
    slugs = [p["slug"] for p in posts]
    if len(slugs) != len(set(slugs)):
        sys.exit("two posts share a slug")
    posts.sort(key=lambda p: p["date"], reverse=True)
    live = set(slugs)
    for p in posts:
        for target in re.findall(r"\]\(/blog/([a-z0-9-]+)/?\)", p["body"]):
            if target not in live:
                print(f"note: {p['slug']} links to /blog/{target}/, which isn't published yet")
    for p in posts:
        write(f"blog/{p['slug']}/index.html", post_page(p, [o for o in posts if o is not p]))
    blog_dir = os.path.join(ROOT, "blog")
    for name in os.listdir(blog_dir):
        page = os.path.join(blog_dir, name, "index.html")
        if name != "posts" and name not in live and os.path.isfile(page):
            os.remove(page)
            os.rmdir(os.path.join(blog_dir, name))
            print("removed", f"blog/{name}/ (no longer published)")
    write("blog/index.html", index_page(posts))
    write("blog/feed.xml", rss(posts))
    write("sitemap.xml", sitemap(posts))


if __name__ == "__main__":
    main()
