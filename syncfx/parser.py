"""Offline parsing of user-supplied public Fuji X Weekly index and article HTML.

No file access, downloads, photo selection or persistent catalog are done here.
Call directory(pages) before recipes(item, html) so that older-body aliases
and alternate generations receive stable, distinct identifiers.
"""
from datetime import date
from html import unescape
import re
import unicodedata
from urllib.parse import urljoin

from . import _legacy, _modern
from ._descriptions import describe
from ._profiles import EARLY_GFX, FAMILIES, menu_changes, supported
from ._text import BASE, EXTRA, PARAGRAPHS, POST, body, clean, paragraphs

SECTIONS = {
    k: BASE + "fujifilm-x-trans-" + k.lower() + "-recipes/"
    for k in ("IV", "V", "VI", "III", "II", "I")
}
SECTIONS.update(Bayer=BASE+"fujifilm-bayer-recipes/", GFX=BASE+"fujifilm-gfx-recipes/",
                EXR=BASE+"fujifilm-exr-cmos-film-simulation-recipes/",
                IR=BASE+"full-spectrum-recipes/", Video=BASE+"video-recipes/")

# Individually cited public posts not listed as large links by their sections.
SUPPLEMENT = {
    "provia-ii": ("II", "PROvia", "2024/08/07/provia-fujifilm-x70-x-trans-ii-film-simulation-recipe/"),
    "punchy-velvia": ("I", "Punchy Velvia", "2021/09/29/fujifilm-x-pro1-x-trans-i-film-simulation-recipe-punchy-velvia/"),
    "apocalyptic-glow": ("V", "Apocalyptic Glow", "2024/04/01/apocalyptic-glow-a-fujifilm-x-trans-v-film-simulation-recipe/"),
}
_LINK = re.compile(r"""<a\b[^>]*?\bhref=["']([^"']+)["'][^>]*>(.*?)</a>""", re.I | re.S)
_BYLINE = "Ritchie Roesch"


def _verify(html, expected):
    if not isinstance(html, str) or not html or len(html) > 6_000_000:
        raise ValueError("Missing or oversized HTML")
    canonical = []
    for tag in re.findall(r'<link\b[^>]+>', html, re.I):
        if re.search(r"""\brel\s*=\s*["']canonical["']""", tag, re.I):
            href = re.search(r"""\bhref\s*=\s*["']([^"']+)["']""", tag, re.I)
            if href:
                canonical.append(unescape(href[1]))
    if canonical != [expected]:
        raise ValueError("Wrong canonical URL for " + expected)


def _url(href):
    href = unescape(href.strip())
    if href.startswith("http://fujixweekly.com/"):
        href = "https://" + href[len("http://"):]
    return urljoin(BASE, href)


def _date(url):
    match = POST.fullmatch(url)
    if not match:
        raise ValueError("Invalid article URL")
    return date.fromisoformat(match[1].replace("/", "-")).isoformat()


def _title(text):
    value = clean(re.sub(r'<br\s*/?>', ' ', text, flags=re.I)).strip('“”').replace('Porta ', 'Portra ')
    if not value or len(value) > 180 or any(c in value for c in '<>'):
        raise ValueError("Malformed recipe name")
    return value


def _id(name, early=False):
    if not early:
        name = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode()
    result = re.sub('[^a-z0-9]+', '-', name.lower()).strip('-')
    if not result:
        raise ValueError("Cannot assign a stable article identifier")
    return result


def _section(group, html):
    _verify(html, SECTIONS[group])
    content = body(html)
    if group == "Video":
        for raw, _ in _LINK.findall(content):
            url = _url(raw)
            if POST.fullmatch(url):
                title = url.split('/')[-2].split('-a-')[0].replace('-', ' ').title()
                yield url, _title(title), "", ""
        return
    section = "modern" if group == "IV" else ""
    for attrs, fragment in PARAGRAPHS.findall(content):
        if group == "IV" and "for X-T3 & X-T30:" in clean(fragment):
            section = "early"
        large = 'has-huge-font-size' in attrs
        note = section == "early" and clean(fragment).startswith("Note:")
        if not large and not note:
            continue
        links = [(_url(s), t) for s, t in _LINK.findall(fragment)]
        if large and len({url for url, _ in links}) != 1:
            raise ValueError("Expected one article link per recipe")
        for url, inline in links:
            _date(url)
            legacy = "adapted" if note else group if group == "III" or section == "early" else ""
            yield url, _title(fragment if large else inline), section, legacy


def directory(pages):
    """Parse one or more named section pages. Use all sections for the full index."""
    if not pages or set(pages) - SECTIONS.keys():
        raise ValueError("Expected named Fuji X Weekly directory pages")
    records, early, reserved = {}, {}, set()
    for group in SECTIONS:
        if group not in pages:
            continue
        listed = 0
        for source, name, section, legacy in _section(group, pages[group]):
            listed += 1
            row = records.setdefault(source, dict(name=name, source=source, groups=[]))
            if group not in row["groups"]:
                row["groups"].append(group)
            if name != row["name"] and name not in row.get("aliases", []):
                row.setdefault("aliases", []).append(name)
            if section:
                row["ivClass"] = section
            if legacy and source not in early:
                key = _id(name, early=True)
                if key == "eterna" and "x100f" in source:
                    key += "-x100f"
                if key in reserved:
                    key += "-" + group.lower()
                if key in reserved:
                    key += "-" + _date(source).replace("-", "")
                early[source] = key, legacy, name
                reserved.add(key)
        if not listed:
            raise ValueError("No recipe links in " + group)
    # Some source articles use a newer generation in the directory and
    # mention the X-T3 alternative only in an inline note.
    for key, (group, name, source) in EXTRA.items():
        if source in records or len(pages) == len(SECTIONS):
            records.setdefault(source, dict(name=name, source=source, groups=["IV"], ivClass="supplement"))
            early.setdefault(source, (key, group, name))
            reserved.add(key)
    if len(pages) == len(SECTIONS):
        for key, (group, name, path) in SUPPLEMENT.items():
            source = BASE + path
            records.setdefault(source, dict(id=key, name=name, source=source, groups=[group]))
            reserved.add(key)
    reserved.update(("kodachrome-25", "kodak-tri-x-400-high", "kodak-tri-x-400-low"))
    for key in _legacy.PRO_SERIES:
        for suffix in _legacy.PRO_VARIANTS[1:]:
            reserved.add(key + "-" + _id(suffix))
    used = set()
    for source, row in records.items():
        row.update(author=_BYLINE, date=_date(source))
        if source in early:
            key, row["legacyGroup"], row["legacyName"] = early[source]
        elif "id" in row:
            key = row["id"]
        else:
            key = _id(row["name"])
            if key in reserved:
                key += "-" + row["groups"][0].lower()
            if key in reserved:
                key += "-" + row["date"].replace("-", "")
        if key in used:
            raise ValueError("Duplicate article ID " + key)
        used.add(key)
        reserved.add(key)
        row["id"] = key
    return list(records.values())


def _modern_rows(item, html, old, chunks, text):
    for index, lines in enumerate(chunks):
        row = _modern.make_recipe(item, index, lines, len(chunks), old)
        if row is None:
            continue
        for entry in _modern.variants(row, html):
            if entry["id"] == "faded-monochrome-ii":
                a, b = _legacy.required(r"first exposure[^.]*?(\d/\d) to (\d/\d) stop", text).groups()
                low, high = _legacy.required(r"second exposure[^.]*at least (\d+) stop[^.]*as many as (\d+) stops", text).groups()
                entry["settings"]["exposureCompensation"] = f"+{a} to +{b}"
                entry["secondSettings"] = dict(entry["settings"], exposureCompensation=f"-{high} to -{low}")
            entry.update(group=entry["groups"][0], approximate=False, usbXT3=entry["id"] in EARLY_GFX)
            yield entry


def _frames(item, html):
    text = " ".join(paragraphs(html))
    chunks = list(_modern.blocks(html))
    if not chunks:
        if re.search(r"only available to (?:App )?Patrons\b|only available (?:for|to) subscribers\b", text, re.I):
            return []
        raise ValueError("Unrecognized article layout")
    key = item["id"]
    old = {key} if item.get("legacyGroup") else set()
    modern = list(_modern_rows(item, html, old, chunks, text))
    legacy = []
    if old:
        raw = dict(id=key, source=item["source"], name=item["legacyName"],
                   group=item["legacyGroup"], author=item["author"], date=item["date"])
        for row in _legacy.article(raw, html):
            row.update(groups=["III" if row["group"] == "III" else "IV"],
                       usbXT3=True, approximate=key in _legacy.APPROXIMATE)
            legacy.append(row)
    names = {r["name"] for r in modern if "IV" in r["groups"]}
    results = legacy + modern
    if not results:
        raise ValueError("No recognized settings in article")
    for r in results:
        _check(r["settings"])
        if r.get("secondSettings"):
            _check(r["secondSettings"])
        r["models"] = supported(r, modern_version=r["name"] in names)
        r["modelSettings"] = menu_changes(r)
        r["usbXT3"] = r["usbXT3"] and "X-T3" in r["models"]
        describe(r)
    return results


def recipes(item, html):
    """Return validated settings or [] for a post restricted to subscribers."""
    try:
        url = item["source"]
        if not re.fullmatch("[a-z0-9-]+", item["id"]) or not item["groups"] or set(item["groups"]) - SECTIONS.keys():
            raise ValueError("Invalid article metadata")
        _verify(html, url)
        header = re.search(r"""<header\b[^>]*class=["'][^"']*\bentry-header\b[^"']*["'][^>]*>(.*?)</header>""",
                           html, re.I | re.S)
        if not header or _BYLINE not in clean(header[1]):
            raise ValueError("Review the article byline")
        current = dict(item, date=_date(url), author=_BYLINE)
        return _frames(current, html)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("Unrecognized recipe structure") from exc


def _check(settings):
    if not settings.get("filmSimulation") or _modern.simulation(settings["filmSimulation"]) != settings["filmSimulation"]:
        raise ValueError("Unknown film simulation")
    if "other" in settings or "sharpness" not in settings or "noiseReduction" not in settings:
        raise ValueError("Incomplete camera settings or an unknown field")
    if any(not isinstance(v, str) or not 0 < len(v) <= 300 for v in settings.values()):
        raise ValueError("Invalid setting size")
    limits = {"noiseReduction": (-4, 4), "sharpness": (-4, 4), "color": (-4, 4), "highlight": (-2, 4),
              "shadow": (-2, 4), "wbRed": (-9, 9), "wbBlue": (-9, 9), "clarity": (-5, 5),
              "monochromaticColor": (-9, 9), "monochromaticMG": (-9, 9)}
    for field in settings.keys() & limits.keys():
        lo, hi = limits[field]
        n = float(settings[field])
        if not lo <= n <= hi or not (n * (2 if field in ("shadow", "highlight") else 1)).is_integer():
            raise ValueError("Invalid " + field)
    for name in ("grain", "colorChrome", "colorChromeBlue"):
        if name in settings and settings[name] not in ("Off", "Weak", "Strong"):
            raise ValueError("Unknown " + name)
    if settings.get("dynamicRange") not in (None, "DR100", "DR200", "DR400", "DR-Auto", "N/A"):
        raise ValueError("Unknown dynamic range")
    if settings.get("dynamicRangePriority") not in (None, "Off", "Auto", "Weak", "Strong"):
        raise ValueError("Unknown DR priority")
    if ("wbRed" in settings) != ("wbBlue" in settings):
        raise ValueError("Incomplete white-balance shift")
    wb = settings.get("whiteBalance")
    if wb and wb not in ("Daylight", "Shade", "Auto", "Auto Ambience Priority", "Auto White Priority", "Underwater",
                         "Custom", "Incandescent", "Fluorescent 1", "Fluorescent 2", "Fluorescent 3"):
        if not re.fullmatch(r"\d{4,5}K", wb) or not 2500 <= int(wb[:-1]) <= 10000:
            raise ValueError("Unknown white-balance mode")
