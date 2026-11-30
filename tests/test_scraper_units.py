"""Unit tests for extractors, niche classifier, and SQLite upsert/dedupe."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scraper.db import init_db, make_lead_key, upsert_business
from scraper.extractors import (
    classify_social_url,
    extract_follower_count_from_html,
    extract_from_html,
    parse_address_parts,
    unwrap_redirect_url,
    validate_phone,
)
from scraper.niche_classifier import normalize_niche


class ScraperUnitTests(unittest.TestCase):
    def test_phone_and_email_and_social_extraction(self) -> None:
        html = """
        <html><head>
        <meta name="description" content="Family pizza and Italian dining in Morgantown WV">
        </head><body>
        <a href="tel:3045550199">Call</a>
        <a href="mailto:hello@mountainpizza.com">Email</a>
        <a href="https://www.facebook.com/MountainPizzaWV/">FB</a>
        <a href="https://instagram.com/mountainpizzawv">IG</a>
        <a href="https://www.youtube.com/@MountainPizzaWV">YT</a>
        <a href="https://www.facebook.com/sharer.php?u=https://mountainpizza.com">Share</a>
        </body></html>
        """
        out = extract_from_html(html, "https://mountainpizza.com")
        self.assertIn("(304) 555-0199", out["phones"])
        self.assertIn("hello@mountainpizza.com", out["emails"])
        self.assertEqual(out["socials"]["facebook"], "https://www.facebook.com/MountainPizzaWV")
        self.assertEqual(out["socials"]["instagram"], "https://www.instagram.com/mountainpizzawv/")
        self.assertEqual(out["socials"]["youtube"], "https://www.youtube.com/@MountainPizzaWV")

    def test_redirect_unwrap(self) -> None:
        wrapped = "https://business.chamber.org/Redirect?url=https%3A%2F%2Facme-hvac.com%2Fabout"
        self.assertEqual(unwrap_redirect_url(wrapped), "https://acme-hvac.com/about")

    def test_address_parts(self) -> None:
        city, st, z = parse_address_parts("123 High St, Morgantown, WV 26505")
        self.assertEqual((city, st, z), ("Morgantown", "WV", "26505"))
        city2, st2, z2 = parse_address_parts("500 Grant St. Pittsburgh, PA 15219-1234")
        self.assertEqual((city2, st2, z2), ("Pittsburgh", "PA", "15219-1234"))

    def test_niche_classifier(self) -> None:
        self.assertEqual(normalize_niche("Heating & Cooling, Contractors", "Bob Co"), "Home Services & Contractors")
        self.assertEqual(normalize_niche("", "Apex Dental Studio"), "Healthcare & Medical")
        self.assertEqual(normalize_niche("", "Cornerstone Law Firm"), "Legal Services")
        self.assertEqual(
            normalize_niche("Marketing & Public Relations, Printing & Publishing", "440 Marketing"),
            "Marketing, Media & IT",
        )
        self.assertEqual(normalize_niche("Bakeries, Pubs, Restaurants", "Main Street Pub"), "Restaurants & Dining")

    def test_follower_parser(self) -> None:
        yt_html = '<script>var ytInitialData = {"subscriberCountText":{"simpleText":"14.2K subscribers"}};</script>'
        cnt, status = extract_follower_count_from_html("youtube", yt_html)
        self.assertEqual((cnt, status), (14200, "ok"))

        ig_html = '<meta property="og:description" content="3,450 Followers, 210 Following, 89 Posts">'
        cnt2, status2 = extract_follower_count_from_html("instagram", ig_html)
        self.assertEqual((cnt2, status2), (3450, "ok"))

        fb_wall = "<html><title>Log in to Facebook</title><body>You must log in to continue.</body></html>"
        cnt3, status3 = extract_follower_count_from_html("facebook", fb_wall)
        self.assertEqual((cnt3, status3), (None, "login_wall"))

    def test_db_dedupe_merge(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "test.db"
            conn = init_db(db_path)
            inserted1 = upsert_business(
                conn,
                {
                    "business_name": "Mountaineer Electric LLC",
                    "state": "WV",
                    "city": "Morgantown",
                    "phone": "(304) 555-0100",
                    "website": "https://mountaineerelectric.com",
                    "niche": "General Business",
                },
            )
            inserted2 = upsert_business(
                conn,
                {
                    "business_name": "Mountaineer Electric LLC",
                    "state": "WV",
                    "city": "Morgantown",
                    "website": "https://www.mountaineerelectric.com/",
                    "emails": ["info@mountaineerelectric.com"],
                    "niche": "Home Services & Contractors",
                    "socials": {"facebook": "https://www.facebook.com/MountaineerElectric"},
                },
            )
            conn.commit()
            rows = conn.execute("SELECT * FROM businesses").fetchall()
            conn.close()
            self.assertTrue(inserted1)
            self.assertFalse(inserted2)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["email"], "info@mountaineerelectric.com")
            self.assertEqual(rows[0]["niche"], "Home Services & Contractors")
            self.assertEqual(rows[0]["facebook_url"], "https://www.facebook.com/MountaineerElectric")


if __name__ == "__main__":
    unittest.main()
