"""Stable references for early-body variants and extraction of public HTML."""
from html import unescape
import re

BASE = "https://fujixweekly.com/"
POST = re.compile(r"https://fujixweekly\.com/(\d{4}/\d{2}/\d{2})/[a-z0-9-]+/")
# Explicitly supported by the article but absent from the X-T3 and III lists.
EXTRA = {
    "monochrome-negative": (
        "adapted", "Monochrome Negative",
        BASE + "2021/08/25/fujifilm-x100v-x-trans-iii-x-trans-iv-film-simulation-recipe-monochrome-negative/",
    ),
    "kodacolor-part-2": (
        "IV", "Kodacolor, Part 2",
        BASE + "2020/03/16/kodacolor-film-simulation-recipe-part-2/",
    ),
    "spring-provia": (
        "adapted", "Spring Provia",
        BASE + "2026/05/27/fujifilm-recipe-provia-positive/",
    ),
    "atlantic-sunrise": (
        "adapted", "Atlantic Sunrise",
        BASE + "2026/11/06/atlantic-sunrise-a-fujifilm-film-simulation-recipe/",
    ),
    "reggies-portra": (
        "adapted", "Reggie’s Portra",
        BASE + "2022/06/11/fujifilm-x-trans-iv-film-simulation-recipe-reggies-portra/",
    ),
    "kodak-gold-v2": (
        "adapted", "Kodak Gold v2",
        BASE + "2022/01/18/fujifilm-x-trans-iv-film-simulation-recipe-kodak-gold-v2/",
    ),
    "kodak-brilliance": (
        "adapted", "Kodak Brilliance",
        BASE + "2022/03/29/fujifilm-x-trans-iv-film-simulation-recipe-kodak-brilliance/",
    ),
    "pure-negative": (
        "adapted", "Pure Negative",
        BASE + "2022/07/21/fujifilm-x-e4-x-trans-iv-film-simulation-recipe-pure-negative/",
    ),
    "timeless-negative": (
        "adapted", "Timeless Negative",
        BASE + "2022/12/15/fujifilm-x100v-x-trans-iv-film-simulation-recipe-timeless-negative/",
    ),
    "eterna-v2": (
        "adapted", "Eterna v2",
        BASE + "2021/04/27/fujifilm-x-trans-iv-film-simulation-recipe-eterna-v2/",
    ),
    "super-hg-astia": (
        "adapted", "Super HG Astia",
        BASE + "2021/07/26/fujifilm-x-trans-iv-film-simulation-recipe-super-hg-astia-part-3-of-3/",
    ),
    "serrs-500t": (
        "adapted", "Serr’s 500T",
        BASE + "2022/03/20/fujifilm-x-trans-iv-film-simulation-recipe-serrs-500t/",
    ),
    "ilford-hp5-plus-400": (
        "adapted", "Ilford HP5 Plus 400",
        BASE + "2022/03/23/fujifilm-x-trans-iv-film-simulation-recipe-ilford-hp5-plus-400/",
    ),
    "ilford-ortho-plus-80": (
        "adapted", "Ilford Ortho Plus 80",
        BASE + "2021/01/24/fujifilm-x100v-film-simulation-recipe-ilford-ortho-plus-80/",
    ),
}
PARAGRAPHS = re.compile(r"<p\b([^>]*)>(.*?)</p>", re.I|re.S)


def clean(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", "", html)).split())


def body(html):
    start = re.search(r"""<div\b[^>]*?class=["'][^"']*\bentry-content\b[^"']*["'][^>]*>""", html, re.I)
    if not start:
        raise ValueError("Missing public article body")
    post = html[start.end():]
    return re.split(r'<div class="sharedaddy|<!-- \.entry-content -->|</article>|<footer\b', post, maxsplit=1, flags=re.I)[0]


def paragraphs(html):
    for _, raw in PARAGRAPHS.findall(body(html)):
        lines = map(clean, re.split(r"<br\s*/?>", raw, flags=re.I))
        text = "\n".join(filter(None, lines))
        if text:
            yield text
