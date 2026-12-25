"""Select public photographic examples from supplied Fuji X Weekly HTML.

No downloads or access to user files. Each candidate group ends in a direct
first-party JPEG URL, which also serves as the stable local cache identity.
"""
from __future__ import annotations

from html.parser import HTMLParser
import re

from ._text import POST, body

_IMAGE = re.compile(
    r"https://(?:i0\.wp\.com/)?fujixweekly\.com/wp-content/uploads/"
    r"20[0-9]{2}/(?:0[1-9]|1[0-2])/[a-zA-Z0-9][a-zA-Z0-9._-]{0,240}\.(?i:jpe?g)"
    r"(?:\?(?:w=[1-9][0-9]{0,4}|(?:resize|fit)=[1-9][0-9]{0,4}(?:%2[Cc]|,)[1-9][0-9]{0,4})(?:&ssl=1)?)?"
)
_AD = re.compile(
    r"logo|banner|app[-_ ]?store|shop|donate|patreon|download|promo|affiliate|"
    r"(?:^|[-_ ])qr(?:[-_ ]?code|[._ -])|screenshot|avatar|profile[-_ ]?pic|advertisement|"
    r"50557680816|img_5106|ae237535-", re.I
)
# These articles interleave several variants. Only use an attachment number
# when that photo is still present in the current article.
_INTERLEAVED = {
    "classic-chrome-ii": ("49413681073", "49417871226", "49418065612"),
    "classic-chrome-bayer": ("43106076230", "44234953014", "44532855212"),
    "kodaneg-vc-nc": ("52422374278", "52422142199", "52423755709", "52423712944"),
    "kodak-ektachrome-e100vs-v1-v2": ("52847237688", "52851546227"),
    "expired-slide-expired-slide-v2": ("51149908898", "51149678086"),
    "kodachrome-ii-kodachrome-ii-v2": ("51088876396", "51090713646"),
    "indoor-angouleme": ("52823742624", "52833257136", "52823623189", "52838291523"),
}
_REFERENCE = re.compile(
    r"defaultsettings|factorydefault|^defaultvelvia|norecipe|comparison|straightoutofcameraoriginal|"
    r"scannedfilm|scannedprint|unmodified|qrcode|appstore|scanfromprint|editedusingrnifilms|"
    r"^actual.{1,56}film|scanofoneoftheprints|scanofaprint"
)


def valid_url(url: str) -> bool:
    return isinstance(url, str) and ".." not in url and _IMAGE.fullmatch(url) is not None


def _original(value):
    if value.startswith("http://"):
        value = "https://" + value[7:]
    value = value.partition("?")[0].replace("https://i0.wp.com/", "https://", 1)
    return value if valid_url(value) else ""


def _key(url):
    filename = url.rsplit("/", 1)[-1].partition("?")[0]
    flickr = re.match(r"([0-9]{9,})_", filename)
    if flickr:
        return flickr[1]
    return re.sub(r"-\d+x\d+(?=\.jpe?g$)", "", filename.lower())


def _plain(text):
    return re.sub("[^a-z0-9]", "", text.lower())


def _urls(attrs, cover):
    src = attrs.get("src", "")
    # WordPress can leave stale data-orig-file metadata after replacing an image.
    direct = _original(src) or _original(attrs.get("data-orig-file", ""))
    if not direct:
        # Some old posts embed Flickr images. Never visit Flickr. A matching
        # directory cover is usable when it carries the exact same photo ID.
        if cover and re.match(r"https?://(?:i0\.wp\.com/)?live\.staticflickr\.com/\d+/\d{9,}_", src):
            if _key(src) == _key(cover[-1]):
                return cover
        return []
    if _AD.search(direct.rsplit("/", 1)[-1]) or _AD.search(attrs.get("alt", "")):
        return []
    dims = attrs.get("data-orig-size") or (attrs.get("width", "") + "," + attrs.get("height", ""))
    if re.fullmatch(r"[0-9]{1,6},[0-9]{1,6}", dims):
        w, h = map(int, dims.split(","))
        if min(w, h) < 280 or max(w, h) > min(w, h) * 2.6:
            return []
    sizes = [(int(w), u) for u, w in re.findall(
        r"(https://\S+)\s+([0-9]{1,5})w(?=\s*(?:,|$))", attrs.get("srcset", ""))]
    if re.fullmatch("[0-9]{1,5}", attrs.get("width", "")):
        sizes.append((int(attrs["width"]), src))
    for width, url in sorted(sizes, key=lambda p: abs(p[0]-800)):
        if 520 <= width <= 1024 and "?" in url and valid_url(url) and _original(url) == direct:
            return [url, direct]
    return [direct]


class _Page(HTMLParser):
    def __init__(self, html, cover=None):
        super().__init__()
        self.cover = cover
        self.images = []
        self.headings = {}
        self.covers = {}
        self.depth = 0
        self.block = None
        self.tag = ""
        self.caption = False
        self.text = []
        self.previous = None
        try:
            html = body(html)
        except ValueError:
            # Also accept a standalone excerpt without the surrounding article.
            if "<html" in html.lower():
                return
        self.feed(re.split(r"""<div\b[^>]*class=["'](?:jetpack-simple-payments-|sharedaddy)""",
                           html, maxsplit=1, flags=re.I)[0])
        self.close()

    def handle_starttag(self, tag, pairs):
        attrs = {k: v or "" for k, v in pairs}
        classes = attrs.get("class", "").split()
        if tag == "div":
            self.depth += 1
            if "wp-block-cover" in classes:
                self.block = self.depth
                self.links = []
                self.picture = []
        elif tag == "a" and self.block:
            href = attrs.get("href", "").replace("http://", "https://", 1)
            if POST.fullmatch(href):
                self.links.append(href)
        elif tag == "img":
            self.previous = None
            group = _urls(attrs, self.cover)
            if group:
                if self.block and not self.picture:
                    self.picture = group
                self.previous = [group, attrs.get("alt", "")]
                self.images.append(self.previous)
        elif tag in ("figcaption", "p", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.tag = tag
            self.caption = tag == "figcaption" or "wp-caption-text" in classes
            self.text = []

    def handle_data(self, data):
        if self.tag:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "div":
            if self.depth == self.block:
                if self.picture:
                    self.covers.update(dict.fromkeys(self.links, self.picture))
                self.block = None
            self.depth = max(0, self.depth-1)
        elif tag == self.tag:
            text = " ".join("".join(self.text).split())
            if self.caption:
                if self.previous:
                    self.previous[1] = text
            elif 0 < len(text) <= 130:
                title = re.fullmatch(r'.{1,80} [–—] [“"]([^”"]+)[”"]', text)
                self.headings[_plain(title[1] if title else text)] = len(self.images)
            self.tag = ""


def covers(pages: dict[str, str]) -> dict[str, list[str]]:
    result = {}
    for html in pages.values():
        result.update(_Page(html).covers)
    return result


def _ranked(pictures, title, cover):
    name = _plain(title)

    def score(pic):
        key, (_, caption, _) = pic
        return (100 * (key == cover) + 35 * bool(name and name in caption)
                + 8 * ("fujifilm" in caption) + 5 * key.isdigit())
    return [p[0] for _, p in sorted(pictures.items(), key=score, reverse=True)]


def choices(item: dict, html: str, rows: list[dict], cover: list[str] | None = None
            ) -> tuple[dict[str, list[list[str]]], list[list[str]]]:
    """Return per-recipe options and a deduplicated article-order gallery."""
    if cover and (not all(valid_url(u) for u in cover) or
                  any(_original(u) != cover[-1] for u in cover)):
        cover = None
    page = _Page(html, cover)
    candidates = []
    for index, (group, text) in enumerate(page.images):
        caption = _plain(text)
        if not _REFERENCE.search(caption):
            candidates.append((_key(group[-1]), (group, caption, index)))
    # Deduplicate within each selection. Photos can appear both in the
    # introduction and again under a recipe heading.
    pictures = {}
    for key, picture in candidates:
        pictures.setdefault(key, picture)
    gallery = [p[0] for p in pictures.values()]
    anchors = _INTERLEAVED.get(item.get("id"), ())
    names = {_plain(r.get("name", "")) for r in rows}
    cuts = [(name, pos) for name, pos in page.headings.items() if name in names]
    sections = {}
    if len(cuts) >= 2:
        for i, (name, start) in enumerate(cuts):
            end = cuts[i+1][1] if i+1 < len(cuts) else len(page.images)
            section = sections[name] = {}
            for key, picture in candidates:
                if start <= picture[2] < end:
                    # Two Fujicolor posts end in a box-speed comparison
                    # immediately after the +4 section.
                    if "boxspeed" in picture[1] and "pushed4" in name:
                        continue
                    section.setdefault(key, picture)
    fallback = _ranked(pictures, item.get("name", ""), _key(cover[-1]) if cover else "")
    by_id = {}
    for row in rows:
        name = _plain(row.get("name", ""))
        selected = _ranked(sections[name], row["name"], "") if name in sections else []
        if anchors:
            suffix = re.search(r"-version-([0-9]{1,3})$", row["id"])
            n = int(suffix[1])-1 if suffix else 0
            key = anchors[n] if 0 <= n < len(anchors) else ""
            if key in pictures:
                selected = [pictures[key][0]] + [g for g in selected if _key(g[-1]) != key]
        elif not sections:
            selected = fallback
        by_id[row["id"]] = selected
    return by_id, gallery
