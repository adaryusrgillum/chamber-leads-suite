"""SQLite persistence layer for resumable WV/PA/OH Chamber scraping."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "chambers.db"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_url(url: str | None) -> str:
    if not url:
        return ""
    u = url.strip()
    if not u:
        return ""
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    parsed = urlparse(u)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/")
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path}"


def extract_domain(url: str | None) -> str:
    if not url:
        return ""
    try:
        u = url.strip()
        if not u.startswith(("http://", "https://")):
            u = "https://" + u
        host = urlparse(u).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def make_lead_key(
    business_name: str,
    state: str,
    domain: str = "",
    phone: str = "",
    city: str = "",
) -> str:
    slug = re.sub(r"[^a-z0-9]+", "", business_name.lower())
    st = (state or "").strip().upper()
    if domain:
        return f"{st}|{slug}|{domain.lower()}"
    digits = re.sub(r"\D+", "", phone or "")
    if len(digits) >= 7:
        return f"{st}|{slug}|{digits[-10:]}"
    city_slug = re.sub(r"[^a-z0-9]+", "", (city or "").lower())
    return f"{st}|{slug}|{city_slug}"


def compute_completeness(row: dict[str, Any]) -> int:
    score = 0
    if row.get("business_name"):
        score += 15
    if row.get("phone"):
        score += 20
    if row.get("email"):
        score += 20
    if row.get("website"):
        score += 15
    if row.get("address"):
        score += 10
    if row.get("niche") and row.get("niche") != "General Business":
        score += 10
    if any(
        row.get(k)
        for k in (
            "facebook_url",
            "instagram_url",
            "linkedin_url",
            "x_url",
            "youtube_url",
            "tiktok_url",
        )
    ):
        score += 5
    if (row.get("total_social_followers") or 0) > 0:
        score += 5
    return min(100, score)


def get_connection(db_path: Path | str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db(db_path: Path | str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = get_connection(db_path)
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS chambers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            state TEXT NOT NULL,
            county TEXT DEFAULT '',
            city TEXT DEFAULT '',
            name TEXT NOT NULL,
            url TEXT NOT NULL UNIQUE,
            domain TEXT DEFAULT '',
            directory_url TEXT DEFAULT '',
            platform TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            member_count INTEGER DEFAULT 0,
            source TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            email TEXT DEFAULT '',
            error TEXT DEFAULT '',
            discovered_at TEXT,
            scraped_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_chambers_state_status ON chambers(state, status);
        CREATE INDEX IF NOT EXISTS idx_chambers_domain ON chambers(domain);

        CREATE TABLE IF NOT EXISTS businesses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_key TEXT NOT NULL UNIQUE,
            business_name TEXT NOT NULL,
            state TEXT NOT NULL,
            county TEXT DEFAULT '',
            city TEXT DEFAULT '',
            address TEXT DEFAULT '',
            zip_code TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            phones_json TEXT DEFAULT '[]',
            email TEXT DEFAULT '',
            emails_json TEXT DEFAULT '[]',
            website TEXT DEFAULT '',
            domain TEXT DEFAULT '',
            niche TEXT DEFAULT 'General Business',
            raw_categories TEXT DEFAULT '',
            description TEXT DEFAULT '',
            chamber_name TEXT DEFAULT '',
            chamber_url TEXT DEFAULT '',
            profile_url TEXT DEFAULT '',
            directory_url TEXT DEFAULT '',
            platform TEXT DEFAULT '',
            facebook_url TEXT DEFAULT '',
            facebook_followers INTEGER,
            instagram_url TEXT DEFAULT '',
            instagram_followers INTEGER,
            linkedin_url TEXT DEFAULT '',
            linkedin_followers INTEGER,
            x_url TEXT DEFAULT '',
            x_followers INTEGER,
            youtube_url TEXT DEFAULT '',
            youtube_followers INTEGER,
            tiktok_url TEXT DEFAULT '',
            tiktok_followers INTEGER,
            total_social_followers INTEGER DEFAULT 0,
            social_status_json TEXT DEFAULT '{}',
            website_enriched INTEGER DEFAULT 0,
            social_enriched INTEGER DEFAULT 0,
            detail_enriched INTEGER DEFAULT 0,
            completeness_score INTEGER DEFAULT 0,
            scraped_at TEXT,
            updated_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_biz_state ON businesses(state);
        CREATE INDEX IF NOT EXISTS idx_biz_niche ON businesses(niche);
        CREATE INDEX IF NOT EXISTS idx_biz_city ON businesses(city);
        CREATE INDEX IF NOT EXISTS idx_biz_chamber ON businesses(chamber_name);
        CREATE INDEX IF NOT EXISTS idx_biz_followers ON businesses(total_social_followers);
        CREATE INDEX IF NOT EXISTS idx_biz_enrich ON businesses(website_enriched, social_enriched);
        """
    )
    conn.commit()
    return conn


def upsert_chamber(conn: sqlite3.Connection, chamber: dict[str, Any]) -> None:
    url = normalize_url(chamber.get("url"))
    if not url:
        return
    domain = extract_domain(url)
    now = utc_now()
    existing = conn.execute(
        "SELECT id, url, county, city, phone, email, directory_url FROM chambers WHERE domain = ? OR url = ?",
        (domain, url),
    ).fetchone()
    if existing:
        conn.execute(
            """
            UPDATE chambers
            SET county = CASE WHEN county = '' THEN ? ELSE county END,
                city = CASE WHEN city = '' THEN ? ELSE city END,
                phone = CASE WHEN phone = '' THEN ? ELSE phone END,
                email = CASE WHEN email = '' THEN ? ELSE email END,
                directory_url = CASE WHEN directory_url = '' THEN ? ELSE directory_url END
            WHERE id = ?
            """,
            (
                chamber.get("county", ""),
                chamber.get("city", ""),
                chamber.get("phone", ""),
                chamber.get("email", ""),
                chamber.get("directory_url", ""),
                existing["id"],
            ),
        )
        return

    conn.execute(
        """
        INSERT INTO chambers (
            state, county, city, name, url, domain, directory_url, platform,
            status, source, phone, email, discovered_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            (chamber.get("state") or "").upper(),
            chamber.get("county", ""),
            chamber.get("city", ""),
            chamber.get("name", domain),
            url,
            domain,
            chamber.get("directory_url", ""),
            chamber.get("platform", ""),
            chamber.get("status", "pending"),
            chamber.get("source", ""),
            chamber.get("phone", ""),
            chamber.get("email", ""),
            now,
        ),
    )


def _merge_json_list(existing_json: str, new_items: list[str], limit: int = 8) -> list[str]:
    try:
        cur = json.loads(existing_json or "[]")
        if not isinstance(cur, list):
            cur = []
    except Exception:
        cur = []
    seen = {str(x).strip().lower() for x in cur if str(x).strip()}
    merged = [str(x).strip() for x in cur if str(x).strip()]
    for item in new_items:
        s = str(item or "").strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            merged.append(s)
    return merged[:limit]


def upsert_business(conn: sqlite3.Connection, biz: dict[str, Any]) -> bool:
    """Insert or merge a business record. Returns True if newly inserted."""
    name = (biz.get("business_name") or "").strip()
    state = (biz.get("state") or "").strip().upper()
    if not name or not state:
        return False

    website = (biz.get("website") or "").strip()
    domain = extract_domain(website)
    phones = [p.strip() for p in (biz.get("phones") or []) if str(p).strip()]
    if biz.get("phone") and str(biz["phone"]).strip() not in phones:
        phones.insert(0, str(biz["phone"]).strip())
    emails = [e.strip().lower() for e in (biz.get("emails") or []) if str(e).strip()]
    if biz.get("email") and str(biz["email"]).strip().lower() not in emails:
        emails.insert(0, str(biz["email"]).strip().lower())

    primary_phone = phones[0] if phones else ""
    primary_email = emails[0] if emails else ""
    city = (biz.get("city") or "").strip()

    lead_key = biz.get("lead_key") or make_lead_key(
        name, state, domain=domain, phone=primary_phone, city=city
    )
    now = utc_now()

    existing = conn.execute(
        "SELECT * FROM businesses WHERE lead_key = ?", (lead_key,)
    ).fetchone()

    socials = biz.get("socials") or {}
    fb_url = (biz.get("facebook_url") or socials.get("facebook") or "").strip()
    ig_url = (biz.get("instagram_url") or socials.get("instagram") or "").strip()
    li_url = (biz.get("linkedin_url") or socials.get("linkedin") or "").strip()
    x_url = (biz.get("x_url") or socials.get("twitter") or socials.get("x") or "").strip()
    yt_url = (biz.get("youtube_url") or socials.get("youtube") or "").strip()
    tt_url = (biz.get("tiktok_url") or socials.get("tiktok") or "").strip()

    if existing:
        ex = dict(existing)
        merged_phones = _merge_json_list(ex.get("phones_json", "[]"), phones, 6)
        merged_emails = _merge_json_list(ex.get("emails_json", "[]"), emails, 6)

        raw_cats = sorted(
            {
                c.strip()
                for c in (
                    (ex.get("raw_categories") or "").split(",")
                    + (biz.get("raw_categories") or "").split(",")
                )
                if c.strip()
            }
        )
        niche = ex.get("niche") or "General Business"
        if niche == "General Business" and biz.get("niche") and biz.get("niche") != "General Business":
            niche = biz["niche"]

        updated = {
            "county": ex.get("county") or biz.get("county", ""),
            "city": ex.get("city") or city,
            "address": ex.get("address") or (biz.get("address") or "").strip(),
            "zip_code": ex.get("zip_code") or (biz.get("zip_code") or "").strip(),
            "phone": merged_phones[0] if merged_phones else "",
            "phones_json": json.dumps(merged_phones),
            "email": merged_emails[0] if merged_emails else "",
            "emails_json": json.dumps(merged_emails),
            "website": ex.get("website") or website,
            "domain": ex.get("domain") or domain,
            "niche": niche,
            "raw_categories": ", ".join(raw_cats),
            "description": ex.get("description") or (biz.get("description") or "").strip(),
            "facebook_url": ex.get("facebook_url") or fb_url,
            "instagram_url": ex.get("instagram_url") or ig_url,
            "linkedin_url": ex.get("linkedin_url") or li_url,
            "x_url": ex.get("x_url") or x_url,
            "youtube_url": ex.get("youtube_url") or yt_url,
            "tiktok_url": ex.get("tiktok_url") or tt_url,
            "detail_enriched": max(int(ex.get("detail_enriched") or 0), int(biz.get("detail_enriched") or 0)),
        }
        merged_for_score = {**ex, **updated}
        score = compute_completeness(merged_for_score)
        conn.execute(
            """
            UPDATE businesses SET
                county = ?, city = ?, address = ?, zip_code = ?,
                phone = ?, phones_json = ?, email = ?, emails_json = ?,
                website = ?, domain = ?, niche = ?, raw_categories = ?,
                description = ?, facebook_url = ?, instagram_url = ?,
                linkedin_url = ?, x_url = ?, youtube_url = ?, tiktok_url = ?,
                detail_enriched = ?, completeness_score = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                updated["county"],
                updated["city"],
                updated["address"],
                updated["zip_code"],
                updated["phone"],
                updated["phones_json"],
                updated["email"],
                updated["emails_json"],
                updated["website"],
                updated["domain"],
                updated["niche"],
                updated["raw_categories"],
                updated["description"],
                updated["facebook_url"],
                updated["instagram_url"],
                updated["linkedin_url"],
                updated["x_url"],
                updated["youtube_url"],
                updated["tiktok_url"],
                updated["detail_enriched"],
                score,
                now,
                ex["id"],
            ),
        )
        return False

    row_data = {
        "lead_key": lead_key,
        "business_name": name,
        "state": state,
        "county": (biz.get("county") or "").strip(),
        "city": city,
        "address": (biz.get("address") or "").strip(),
        "zip_code": (biz.get("zip_code") or "").strip(),
        "phone": primary_phone,
        "phones_json": json.dumps(phones[:6]),
        "email": primary_email,
        "emails_json": json.dumps(emails[:6]),
        "website": website,
        "domain": domain,
        "niche": (biz.get("niche") or "General Business").strip() or "General Business",
        "raw_categories": (biz.get("raw_categories") or "").strip(),
        "description": (biz.get("description") or "").strip()[:800],
        "chamber_name": (biz.get("chamber_name") or "").strip(),
        "chamber_url": (biz.get("chamber_url") or "").strip(),
        "profile_url": (biz.get("profile_url") or "").strip(),
        "directory_url": (biz.get("directory_url") or "").strip(),
        "platform": (biz.get("platform") or "").strip(),
        "facebook_url": fb_url,
        "instagram_url": ig_url,
        "linkedin_url": li_url,
        "x_url": x_url,
        "youtube_url": yt_url,
        "tiktok_url": tt_url,
        "detail_enriched": int(biz.get("detail_enriched") or 0),
        "total_social_followers": 0,
    }
    row_data["completeness_score"] = compute_completeness(row_data)

    conn.execute(
        """
        INSERT INTO businesses (
            lead_key, business_name, state, county, city, address, zip_code,
            phone, phones_json, email, emails_json, website, domain,
            niche, raw_categories, description, chamber_name, chamber_url,
            profile_url, directory_url, platform,
            facebook_url, instagram_url, linkedin_url, x_url, youtube_url, tiktok_url,
            detail_enriched, completeness_score, scraped_at, updated_at
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?,
            ?, ?, ?,
            ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?
        )
        """,
        (
            row_data["lead_key"],
            row_data["business_name"],
            row_data["state"],
            row_data["county"],
            row_data["city"],
            row_data["address"],
            row_data["zip_code"],
            row_data["phone"],
            row_data["phones_json"],
            row_data["email"],
            row_data["emails_json"],
            row_data["website"],
            row_data["domain"],
            row_data["niche"],
            row_data["raw_categories"],
            row_data["description"],
            row_data["chamber_name"],
            row_data["chamber_url"],
            row_data["profile_url"],
            row_data["directory_url"],
            row_data["platform"],
            row_data["facebook_url"],
            row_data["instagram_url"],
            row_data["linkedin_url"],
            row_data["x_url"],
            row_data["youtube_url"],
            row_data["tiktok_url"],
            row_data["detail_enriched"],
            row_data["completeness_score"],
            now,
            now,
        ),
    )
    return True
