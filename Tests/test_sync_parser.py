"""Offline parser checks. Fresh public checkouts need no article cache."""
import json
from pathlib import Path
import re
import sqlite3
import unittest
from unittest.mock import patch

from syncfx import parser

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/.cache"
INDEX = ROOT / "data/full_catalog.json"
DATABASE = ROOT / "Library/recipes.sqlite"
POST = "https://fujixweekly.com/2026/12/20/shore-test/"
TABLE = ("Film Simulation: Provia<br>Dynamic Range: DR100<br>White Balance: Daylight, +1 Red &amp; -1 Blue"
         "<br>Highlight: -1<br>Shadow: +1<br>Color: 0<br>Sharpness: +1<br>Noise Reduction: -2")


def document(url, body, author="Ritchie Roesch"):
    return (f'<link rel="canonical" href="{url}"><article><header class="entry-header">'
            f'<span class="byline">by {author}</span></header>'
            f'<div class="entry-content">{body}</div></article>')


def page(group, url=POST, title="Morning Shore", prefix=""):
    return document(parser.SECTIONS[group], prefix + f'<p class="has-huge-font-size"><a href="{url}">{title}</a></p>')


class OfflineParserTests(unittest.TestCase):
    def test_directory_deduplicates_and_normalizes(self):
        pages = {"V": page("V"), "IV": page("IV", url=POST.replace("https:", "http:"), title="Morning &amp; Shore")}
        entries = parser.directory(pages)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries, parser.directory(dict(reversed(list(pages.items())))))
        row = entries[0]
        self.assertEqual((row["id"], row["source"], row["name"]), ("morning-shore", POST, "Morning & Shore"))
        self.assertEqual(row["groups"], ["IV", "V"])
        self.assertEqual(row["aliases"], ["Morning Shore"])
        self.assertEqual(len(parser.SECTIONS), 11)
        self.assertEqual(len({m for values in parser.FAMILIES.values() for m in values}), 62)

    def test_new_post_early_body_generation_and_local_text(self):
        early = '<p>For testing for X-T3 &amp; X-T30:</p>'
        entry, = parser.directory({"IV": page("IV", prefix=early)})
        html = document(POST, f"<p>Unrelated article text, never returned.</p><p>{TABLE}</p>") + f"<p>{TABLE}</p>"
        with patch("socket.create_connection", side_effect=AssertionError("offline")):
            row, = parser.recipes(entry, html)
        self.assertTrue({"X-T2", "X-T20", "X-T3"}.issubset(row["models"]))
        self.assertTrue(row["usbXT3"])
        self.assertEqual(row["settings"]["wbBlue"], "-1")
        self.assertEqual(row["author"], "Ritchie Roesch")
        self.assertNotIn("Unrelated article", json.dumps(row))
        self.assertTrue(row["generatedDescription"])
        self.assertRegex(row["zh"], "[一-龥]")
        self.assertIn("Provia", row["enText"])
        self.assertIn("日光", row["zhText"])
        self.assertNotIn("photoID", row)
        self.assertNotIn("photoURL", row)

    def test_generation_and_menu_changes(self):
        entry, = parser.directory({"IV": page("IV")})
        row, = parser.recipes(entry, document(POST, f"<p>{TABLE}</p>"))
        self.assertNotIn("X-T3", row["models"])
        self.assertIn("X-T5", row["models"])
        self.assertEqual(row["modelSettings"]["GFX 50S II"]["shadow"], "+1.5")
        self.assertEqual(row["settings"]["shadow"], "+1")

    def test_subscriber_and_broken_pages_are_distinct(self):
        entry, = parser.directory({"V": page("V")})
        self.assertEqual(parser.recipes(entry, document(POST, "<p>Currently only available to App Patrons.</p>")), [])
        for html in ["", "<article>unavailable</article>", document(POST, "<p>No parameters</p>"),
                     document(POST, f"<p>{TABLE}</p>", "Different author"),
                     document(POST.replace("shore", "wrong"), f"<p>{TABLE}</p>"),
                     document(POST, f"<p>{TABLE}</p><p>{TABLE}</p>"),
                     document(POST, f"<p>{TABLE}<br>Extra control: Strong</p>"),
                     document(POST, f"<p>{TABLE.replace('Provia', 'Unconfirmed')}</p>"),
                     document(POST, f"<p>{TABLE.replace('+1 Red', '+13 Red')}</p>"),
                     document(POST, f"<p>{TABLE.replace('Provia', 'Acros+Unconfirmed')}</p>"),
                     document(POST, f"<p>{TABLE.replace('Highlight: -1', 'Highlight: -5')}</p>")]:
            with self.subTest(html=html[-80:]), self.assertRaises(ValueError):
                parser.recipes(entry, html)

    def test_reject_non_article_directory_links_and_wrong_sections(self):
        for pages in [{}, {"unknown": ""}, {"V": page("IV")}, {"V": page("V", title="")},
                      {"V": page("V", url="//example.invalid/post/")}, {"IV": page("IV", url="file:///etc/passwd")},
                      {"IV": page("IV", url=POST + "?source=other")}, {"IV": page("IV", url=POST.replace("12/", "16/"))},
                      {"III": document(parser.SECTIONS["III"], "<p>Unexpected contents</p>")}]:
            with self.subTest(groups=list(pages)), self.assertRaises(ValueError):
                parser.directory(pages)

    @unittest.skipUnless(INDEX.is_file() and DATABASE.is_file() and CACHE.is_dir(), "Optional local reference snapshot")
    def test_all_available_reference_articles_against_previous_catalog(self):
        pages = {}
        for group, url in parser.SECTIONS.items():
            path = CACHE / "full" / ("index-" + url.split("/")[-2] + ".html")
            if not path.exists():
                path = CACHE / ("index-" + group.lower() + ".html")
            pages[group] = path.read_text(encoding="utf-8")
        expected = {r["source"]: r for r in json.loads(INDEX.read_text(encoding="utf-8"))}
        db = sqlite3.connect(DATABASE.as_uri() + "?mode=ro&immutable=1", uri=True)
        self.addCleanup(db.close)
        old = {key: json.loads(row) for key, row in db.execute("SELECT id,json FROM recipes")}
        fields = ("name", "author", "articleAuthor", "date", "source", "groups", "group", "settings",
                  "secondSettings", "models", "modelSettings", "usbXT3", "approximate", "variant", "parentID", "ivClass")
        articles = parser.directory(pages)
        self.assertEqual({r["source"]:r["id"] for r in articles}, {k:r["id"] for k,r in expected.items()})
        seen = set()
        public = 0
        for item in articles:
            path = ROOT / expected[item["source"]]["file"]
            rows = parser.recipes(item, path.read_text(encoding="utf-8"))
            public += bool(rows)
            for row in rows:
                key = row["id"]
                self.assertNotIn(key, seen)
                seen.add(key)
                self.assertTrue(re.search(r"[一-龥]", row["zh"]))
                self.assertEqual(len(row["notes"]), len(row["notesZH"]))
                self.assertFalse("photoID" in row or "photoURL" in row or "file" in row)
                for field in fields:
                    self.assertEqual(row.get(field), old[key].get(field), (key, field))
        self.assertEqual(seen, set(old))
        self.assertEqual((len(articles), public, len(seen)), (376, 374, 459))


if __name__ == "__main__":
    unittest.main()
