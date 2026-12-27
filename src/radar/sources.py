"""Read arXiv, Hugging Face daily papers and RSS feeds. No AWS calls here."""
import datetime as dt
import email.utils
import gzip
import hashlib
import html
import html.parser
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

USER_AGENT = "research-radar/1.0"
MAX_BYTES = 15_000_000
ARXIV_DELAY_SECONDS = 3
ATOM = "{http://www.w3.org/2005/Atom}"

_last_arxiv_request = 0.0


def fetch(url):
    """Download a URL, leaving 3 seconds between two arXiv requests as arXiv asks."""
    global _last_arxiv_request
    if urllib.parse.urlsplit(url).hostname in ("arxiv.org", "export.arxiv.org"):
        wait = _last_arxiv_request + ARXIV_DELAY_SECONDS - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_arxiv_request = time.monotonic()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read(MAX_BYTES)
    # Some feeds are compressed even though we did not ask for it.
    if body[:2] == b"\x1f\x8b":
        body = gzip.GzipFile(fileobj=io.BytesIO(body)).read(MAX_BYTES)
    return body


def clean(text):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    return re.sub(r"\s+", " ", text).strip()


# --- arXiv -----------------------------------------------------------------

def arxiv_item(arxiv_id, title, summary, published):
    number = re.sub(r"v\d+$", "", arxiv_id)
    return {
        "id": "arxiv-" + number.replace("/", "_"),
        "source": "arxiv",
        "url": f"https://arxiv.org/abs/{number}",
        "title": clean(title),
        "published": published[:10],
        "text": clean(summary),
    }


def search_arxiv(query, start, end, limit, sort="submittedDate"):
    """Search arXiv for papers submitted between two dates (inclusive)."""
    dates = f"submittedDate:[{start:%Y%m%d}0000 TO {end:%Y%m%d}2359]"
    params = urllib.parse.urlencode({
        "search_query": f"({query}) AND {dates}",
        "max_results": limit,
        "sortBy": sort,
        "sortOrder": "descending",
    })
    root = ET.fromstring(fetch(f"https://export.arxiv.org/api/query?{params}"))
    items = []
    for entry in root.iter(f"{ATOM}entry"):
        link = entry.findtext(f"{ATOM}id", "")
        if "/abs/" in link:
            items.append(arxiv_item(link.split("/abs/")[1], entry.findtext(f"{ATOM}title"),
                                    entry.findtext(f"{ATOM}summary"), entry.findtext(f"{ATOM}published")))
    return items


class SectionParser(html.parser.HTMLParser):
    """Keep the text of the sections where authors usually state limitations."""

    WANTED = re.compile(r"limitation|discussion|conclu|future|threats to validity|open (problem|question)", re.I)
    SKIPPED = {"script", "style", "math", "nav", "button", "table", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.heading = None      # text of the heading being read
        self.kept_level = None   # level of the wanted heading we are under
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIPPED:
            self.skip_depth += 1
        elif re.fullmatch(r"h[1-6]", tag):
            self.heading = ""

    def handle_endtag(self, tag):
        if tag in self.SKIPPED:
            self.skip_depth = max(0, self.skip_depth - 1)
        elif re.fullmatch(r"h[1-6]", tag) and self.heading is not None:
            level, title, self.heading = int(tag[1]), clean(self.heading), None
            if self.kept_level is None or level <= self.kept_level:
                self.kept_level = level if self.WANTED.search(title) else None
            if self.kept_level is not None:
                self.parts.append(f"\n\n{title}\n")

    def handle_data(self, data):
        if self.skip_depth:
            return
        if self.heading is not None:
            self.heading += data
        elif self.kept_level is not None:
            self.parts.append(data)

    def text(self):
        text = re.sub(r"[ \t\r\f\v]*\n\s*", "\n", "".join(self.parts))
        return re.sub(r"[ \t]+", " ", text).strip()


def fetch_limitation_sections(item):
    """Return the relevant sections of a paper, or "" when arXiv has no HTML version."""
    number = item["url"].rsplit("/abs/", 1)[1]
    try:
        page = fetch(f"https://arxiv.org/html/{number}")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return ""
        raise
    parser = SectionParser()
    parser.feed(page.decode("utf-8", "replace"))
    return parser.text()


# --- Hugging Face ----------------------------------------------------------

def huggingface_daily(day):
    papers = json.loads(fetch(f"https://huggingface.co/api/daily_papers?date={day:%Y-%m-%d}&limit=100"))
    return [arxiv_item(p["paper"]["id"], p["paper"]["title"], p["paper"].get("summary"),
                       p["paper"]["publishedAt"]) for p in papers]


# --- RSS and Atom ----------------------------------------------------------

def parse_date(value):
    value = (value or "").strip()
    try:
        return email.utils.parsedate_to_datetime(value).date()
    except (TypeError, ValueError):
        pass
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def read_feed(name, url):
    """Return the dated posts of a feed, using only the text the feed itself contains."""
    items = []
    for node in ET.fromstring(fetch(url).lstrip()).iter():
        if node.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        fields, link = {}, ""
        for child in node:
            key = child.tag.rsplit("}", 1)[-1]
            if key == "link" and child.get("rel", "alternate") == "alternate":
                link = link or child.get("href") or (child.text or "").strip()
            elif child.text:
                fields.setdefault(key, child.text)
        published = parse_date(fields.get("pubDate") or fields.get("published")
                               or fields.get("updated") or fields.get("date"))
        if not published or not link.startswith(("https://", "http://")):
            continue
        bodies = [clean(fields.get(k)) for k in ("encoded", "content", "description", "summary")]
        items.append({
            "id": "blog-" + hashlib.sha256(link.encode()).hexdigest()[:16],
            "source": name,
            "url": link,
            "title": clean(fields.get("title")),
            "published": published.isoformat(),
            "text": max(bodies, key=len),
        })
    return items
