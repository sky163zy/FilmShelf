"""Offline checks for public image selection. No photos or HTTP required."""
import json
from pathlib import Path
import unittest

from syncfx import images, parser

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/.cache"
INDEX = ROOT / "data/full_catalog.json"
POST = "https://fujixweekly.com/2026/12/20/shore-test/"
BASE = "https://fujixweekly.com/wp-content/uploads/2026/12/"
PROXY = BASE.replace("https://", "https://i0.wp.com/")
ITEM = {"id": "shore", "name": "Morning Shore", "source": POST}


def photo(name, **attrs):
    tags = " ".join(f'{k}="{v}"' for k, v in attrs.items())
    return f'<img src="{BASE}{name}.jpg" {tags}/>'


class ImageTests(unittest.TestCase):
    def test_url_allowlist(self):
        for prefix in (BASE, PROXY):
            for suffix in ("file.jpeg", "X-12.JPG?w=800", "a_b.jpg?w=768&ssl=1",
                           "1234.jpg?fit=768,512", "a.jpg?resize=768%2C512&ssl=1"):
                self.assertTrue(images.valid_url(prefix + suffix), suffix)
            for suffix in ("../image.jpg", "%2e%2e%2fimage.jpg", "a\\b.jpg", "x..jpg", "x/y.jpg",
                           "x.gif", "x.svg", "x.jpg#foo", "x.jpg?", "x.jpg?w=800&r=1",
                           "x.jpg?w=600%0A", "x.jpg?w=0", "x.jpg\n", "x.jpg?ssl=1",
                           "x.jpg?resize=512%2F768", "x.jpg?resize=512&amp;ssl=1"):
                self.assertFalse(images.valid_url(prefix + suffix), suffix)
        for address in (None, 1, "", "file:///camera.jpg", "https://i0.wp.com/other.com/file.jpg",
                        BASE.replace("https:", "http:") + "a.jpg",
                        BASE.replace("com/", "com.evil.com/") + "a.jpg",
                        BASE.replace("com/", "com@evil.com/") + "a.jpg"):
            self.assertFalse(images.valid_url(address))

    def test_directory_and_match_rendered_src(self):
        html = (f'<div class="entry-content"><div class="wp-block-cover aligncenter">'
                f'<img data-orig-file="{BASE}wrong.jpg" src="{PROXY}shore.jpg?resize=600%2C400&amp;ssl=1" '
                f'srcset="{PROXY}shore.jpg?w=512 512w, {PROXY}wrong.jpg?w=800 800w, '
                f'{PROXY}shore.jpg?w=768&amp;ssl=1 768w, {PROXY}shore.jpg?w=1000 1000w">'
                f'<div><p><a href="{POST.replace("https:", "http:")}">Shore</a></p>'
                f'<a href="https://other.com/">other</a></div></div></div>')
        self.assertEqual(images.covers({"V": html}), {
            POST: [PROXY + "shore.jpg?w=768&ssl=1", BASE + "shore.jpg"]})

    def test_article_excludes_clutter_and_keeps_order(self):
        html = (photo("outside") + '<div class="entry-content">' + photo("qr_code")
                + photo("logo") + photo("promo") + photo("small", width=100, height=120)
                + photo("ad", **{"data-orig-size": "1600,300"}) + photo("first")
                + photo("reference") + "<figcaption>Factory default Classic Chrome</figcaption>"
                + photo("second") + "<figcaption><b>Morning</b> Shore</figcaption>" + photo("first")
                + '<div class="sharedaddy">' + photo("after"))
        lookup, gallery = images.choices(ITEM, html, [ITEM])
        self.assertEqual(gallery, [[BASE + "first.jpg"], [BASE + "second.jpg"]])
        self.assertEqual(lookup["shore"], gallery[::-1])
        self.assertEqual(images.choices(ITEM, html, [ITEM], gallery[0])[0]["shore"], gallery)

    def test_cover_needs_matching_article_photo(self):
        group = [BASE + "12345678901_aa_c.jpg"]
        flickr = '<img src="https://i0.wp.com/live.staticflickr.com/12/12345678901_aa_z.jpg">'
        self.assertEqual(images.choices(ITEM, flickr, [ITEM], group)[1], [group])
        self.assertEqual(images.choices(ITEM, flickr, [ITEM], [BASE + "unrelated.jpg"])[1], [])
        self.assertEqual(images.choices(ITEM, flickr, [ITEM], ["https://untrusted.example/a", *group])[1], [])
        html = flickr + photo("12345678901_aa_z") + photo("12345678901_aa_c")
        self.assertEqual(images.choices(ITEM, html, [ITEM], group)[1], [group])

    def test_variants_never_fall_back_to_other_sections(self):
        rows = [ITEM, {"id": "late", "name": "Late Light"}, {"id": "empty", "name": "No Images"}]
        html = (photo("intro") + '<p>Provia – “Morning Shore”</p>' + photo("intro") + photo("day")
                + '<h2>No Images</h2><h3>Late Light</h3>' + photo("night"))
        lookup, gallery = images.choices(ITEM, html, rows, [BASE + "night.jpg"])
        self.assertEqual(gallery, [[BASE + f"{s}.jpg"] for s in ("intro", "day", "night")])
        self.assertEqual(lookup, {"shore": gallery[:2], "empty": [], "late": gallery[2:]})

    @unittest.skipUnless(INDEX.is_file() and CACHE.is_dir(), "Optional local reference snapshot")
    def test_public_examples_from_local_snapshot(self):
        pages = {}
        for group, url in parser.SECTIONS.items():
            path = CACHE / "full" / ("index-" + url.split("/")[-2] + ".html")
            if not path.exists():
                path = CACHE / ("index-" + group.lower() + ".html")
            pages[group] = path.read_text(encoding="utf-8")
        files = {r["source"]: ROOT / r["file"] for r in json.loads(INDEX.read_text(encoding="utf-8"))}
        covers = images.covers(pages)
        primary = {}
        for item in parser.directory(pages):
            html = files[item["source"]].read_text(encoding="utf-8")
            rows = parser.recipes(item, html)
            if not rows:
                continue
            options, gallery = images.choices(item, html, rows, covers.get(item["source"]))
            self.assertEqual(set(options), {r["id"] for r in rows})
            for group in gallery:
                self.assertTrue(all(images.valid_url(url) for url in group))
                self.assertRegex(group[-1], r"^https://fujixweekly\.com/wp-content/uploads/[^?]+$")
            for key, groups in options.items():
                self.assertTrue(groups, key)
                self.assertIn(groups[0], gallery)
                primary[key] = groups[0][-1]
        self.assertEqual((len(primary), len(set(primary.values()))), (459, 425))


if __name__ == "__main__":
    unittest.main()
