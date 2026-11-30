"""CLI runner for resumable WV/PA/OH Chamber scraping, enrichment, and export."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from .chamber_scraper import scrape_single_chamber
from .db import DEFAULT_DB_PATH, get_connection, init_db, upsert_business, utc_now
from .discover_chambers import discover_all_chambers
from .enrichment import enrich_business_websites, enrich_public_social_followers
from .exporter import export_all
from .extractors import validate_phone
from .niche_classifier import normalize_niche

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger("chamber_runner")


async def run_chamber_scrape(
    db_path: Path | str = DEFAULT_DB_PATH,
    states: list[str] | None = None,
    concurrency: int = 8,
    limit: int | None = None,
    retry_empty: bool = False,
    max_subpages: int = 75,
    max_profile_fetches: int = 200,
) -> dict[str, Any]:
    init_db(db_path)
    conn = get_connection(db_path)
    statuses = ("'pending'", "'failed'", "'empty'") if retry_empty else ("'pending'", "'failed'")
    where = f"status IN ({','.join(statuses)})"
    params: list[Any] = []
    if states:
        placeholders = ",".join("?" for _ in states)
        where += f" AND state IN ({placeholders})"
        params.extend([s.upper() for s in states])

    q = f"SELECT * FROM chambers WHERE {where} ORDER BY state ASC, id ASC"
    if limit:
        q += f" LIMIT {int(limit)}"
    chambers = [dict(r) for r in conn.execute(q, params).fetchall()]
    conn.close()

    if not chambers:
        log.info("No pending chambers to scrape.")
        return {"chambers_processed": 0, "new_businesses": 0, "updated_businesses": 0}

    log.info("Starting chamber scrape for %d chambers (concurrency=%d)...", len(chambers), concurrency)
    sem = asyncio.Semaphore(concurrency)
    db_lock = asyncio.Lock()
    stats = {"chambers_processed": 0, "chambers_with_leads": 0, "new_businesses": 0, "updated_businesses": 0}

    async def _process(ch: dict[str, Any]) -> None:
        async with sem:
            try:
                res = await scrape_single_chamber(
                    ch,
                    max_subpages=max_subpages,
                    max_pagination=12,
                    enrich_profiles=True,
                    max_profile_fetches=max_profile_fetches,
                )
            except Exception as exc:
                res = {
                    "directory_url": "",
                    "platform": "",
                    "status": "failed",
                    "businesses": [],
                    "error": str(exc)[:300],
                }

        async with db_lock:
            c = get_connection(db_path)
            inserted = 0
            updated = 0
            for biz in res["businesses"]:
                if upsert_business(c, biz):
                    inserted += 1
                else:
                    updated += 1
            c.execute(
                """
                UPDATE chambers
                SET directory_url = ?, platform = ?, status = ?,
                    member_count = ?, error = ?, scraped_at = ?
                WHERE id = ?
                """,
                (
                    res["directory_url"],
                    res["platform"],
                    res["status"],
                    len(res["businesses"]),
                    res["error"],
                    utc_now(),
                    ch["id"],
                ),
            )
            c.commit()
            c.close()

            stats["chambers_processed"] += 1
            if res["businesses"]:
                stats["chambers_with_leads"] += 1
            stats["new_businesses"] += inserted
            stats["updated_businesses"] += updated

            if stats["chambers_processed"] % 10 == 0 or res["businesses"]:
                log.info(
                    "[%d/%d] %s | %s -> %d leads (%s, +%d new)",
                    stats["chambers_processed"],
                    len(chambers),
                    ch["state"],
                    ch["name"][:40],
                    len(res["businesses"]),
                    res["platform"] or res["status"],
                    inserted,
                )

    await asyncio.gather(*[_process(ch) for ch in chambers])
    return stats


def _strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", " ", BeautifulSoup(raw, "lxml").get_text(" ", strip=True)).strip()


def run_atlas_chambers(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, int]:
    """Run Playwright Atlas batch scraper for chambers flagged status='needs_browser'."""
    conn = get_connection(db_path)
    atlas_chambers = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM chambers WHERE status = 'needs_browser' ORDER BY state, id"
        ).fetchall()
    ]
    conn.close()

    if not atlas_chambers:
        return {"chambers": 0, "new_businesses": 0}

    script_path = Path(__file__).resolve().parent / "atlas_scraper.mjs"
    total_new = 0
    log.info("Running Atlas Playwright batch scraper for %d chambers...", len(atlas_chambers))

    with tempfile.NamedTemporaryFile(suffix="_in.json", delete=False) as tf_in:
        in_json = Path(tf_in.name)
    with tempfile.NamedTemporaryFile(suffix="_out.json", delete=False) as tf_out:
        out_json = Path(tf_out.name)

    try:
        in_json.write_text(
            json.dumps([{"id": c["id"], "state": c["state"], "name": c["name"], "directory_url": c["directory_url"]} for c in atlas_chambers]),
            encoding="utf-8",
        )
        subprocess.run(
            ["node", str(script_path), "--batch", str(in_json), str(out_json)],
            check=False,
            timeout=360,
        )
        batch_results = json.loads(out_json.read_text(encoding="utf-8")) if out_json.exists() and out_json.stat().st_size > 0 else []
    finally:
        in_json.unlink(missing_ok=True)
        out_json.unlink(missing_ok=True)

    by_id = {c["id"]: c for c in atlas_chambers}
    for idx, payload in enumerate(batch_results, 1):
        ch = by_id.get(payload.get("id"))
        if not ch:
            continue
        listings = payload.get("listings") or []
        inserted = 0
        c = get_connection(db_path)
        for item in listings:
            name = (item.get("DisplayName") or item.get("ProfileDba") or "").strip()
            if not name:
                continue
            raw_cats = ", ".join(
                dict.fromkeys(
                    x.strip()
                    for x in (item.get("ListingCategory"), item.get("ListingSubCategory"))
                    if isinstance(x, str) and x.strip()
                )
            )
            desc = _strip_html(item.get("ShortDescr") or item.get("Descr"))[:600]
            addr1 = (item.get("Address1") or "").strip()
            addr2 = (item.get("Address2") or "").strip()
            city = (item.get("City") or ch.get("city") or "").strip()
            st = (item.get("State") or ch.get("state") or "").strip().upper()
            if st not in ("WV", "PA", "OH"):
                st = ch["state"]
            zp = (item.get("Zip") or "").strip()
            address = ", ".join(p for p in (addr1, addr2, city, f"{st} {zp}".strip()) if p)

            phones = []
            for p_raw in (item.get("WorkPhone"), item.get("HomeOtherPhone")):
                vp = validate_phone(p_raw)
                if vp and vp not in phones:
                    phones.append(vp)
            emails = []
            for e_raw in (item.get("Email"), item.get("McEmail")):
                if isinstance(e_raw, str) and "@" in e_raw:
                    em = e_raw.strip().lower()
                    if em not in emails:
                        emails.append(em)
            website = (item.get("Website") or "").strip()
            if website and not website.startswith(("http://", "https://")):
                website = "https://" + website

            cat_slug = (item.get("CategoryUrlName") or "business").strip()
            list_slug = (item.get("ListingUrlName") or "").strip()
            base_atlas = ch["directory_url"].split("/atlas/")[0]
            prof_url = f"{base_atlas}/atlas/directory/{cat_slug}/{list_slug}" if list_slug else ch["directory_url"]

            biz = {
                "business_name": name,
                "state": st,
                "county": ch.get("county", ""),
                "city": city,
                "address": address,
                "zip_code": zp,
                "phone": phones[0] if phones else "",
                "phones": phones,
                "emails": emails,
                "website": website,
                "niche": normalize_niche(raw_cats, name, desc),
                "raw_categories": raw_cats,
                "description": desc,
                "chamber_name": ch["name"],
                "chamber_url": ch["url"],
                "profile_url": prof_url,
                "directory_url": ch["directory_url"],
                "platform": "atlas",
                "detail_enriched": 1,
            }
            if upsert_business(c, biz):
                inserted += 1

        new_status = "blocked_antibot" if payload.get("blocked") else ("scraped" if listings else "empty")
        c.execute(
            "UPDATE chambers SET status = ?, member_count = ?, error = ?, scraped_at = ? WHERE id = ?",
            (new_status, len(listings), payload.get("error", ""), utc_now(), ch["id"]),
        )
        c.commit()
        c.close()
        total_new += inserted
        log.info(
            "[Atlas %d/%d] %s | %s -> %d leads (+%d new)",
            idx, len(batch_results), ch["state"], ch["name"][:40], len(listings), inserted,
        )

    return {"chambers": len(batch_results), "new_businesses": total_new}


def print_db_status(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    conn = get_connection(db_path)
    ch_stats = [
        dict(r)
        for r in conn.execute(
            "SELECT state, status, COUNT(*) AS cnt, SUM(member_count) AS members FROM chambers GROUP BY state, status ORDER BY state, status"
        ).fetchall()
    ]
    biz_stats = [
        dict(r)
        for r in conn.execute(
            """
            SELECT state,
                   COUNT(*) AS total,
                   SUM(CASE WHEN phone != '' THEN 1 ELSE 0 END) AS with_phone,
                   SUM(CASE WHEN email != '' THEN 1 ELSE 0 END) AS with_email,
                   SUM(CASE WHEN website != '' THEN 1 ELSE 0 END) AS with_website,
                   SUM(CASE WHEN facebook_url != '' OR instagram_url != '' OR linkedin_url != '' OR x_url != '' OR youtube_url != '' OR tiktok_url != '' THEN 1 ELSE 0 END) AS with_social,
                   SUM(CASE WHEN total_social_followers > 0 THEN 1 ELSE 0 END) AS with_followers
            FROM businesses
            GROUP BY state
            ORDER BY state
            """
        ).fetchall()
    ]
    conn.close()
    print("=== CHAMBERS ===")
    print(json.dumps(ch_stats, indent=2))
    print("=== BUSINESSES ===")
    print(json.dumps(biz_stats, indent=2))


async def main_async(args: argparse.Namespace) -> None:
    db_path = Path(args.db)
    if args.command in ("discover", "all"):
        counts = discover_all_chambers(db_path)
        log.info("Discovery counts: %s", counts)

    if args.command in ("scrape", "all"):
        states = args.states.split(",") if args.states else None
        res = await run_chamber_scrape(
            db_path=db_path,
            states=states,
            concurrency=args.concurrency,
            limit=args.limit,
            retry_empty=args.retry_empty,
            max_subpages=args.max_subpages,
            max_profile_fetches=args.max_profile_fetches,
        )
        log.info("Scrape stats: %s", res)
        atlas_res = run_atlas_chambers(db_path=db_path)
        log.info("Atlas scrape stats: %s", atlas_res)

    if args.command in ("enrich", "all"):
        w_res = await enrich_business_websites(db_path=db_path, concurrency=55, limit=args.enrich_limit)
        log.info("Website enrichment: %s", w_res)
        s_res = await enrich_public_social_followers(db_path=db_path, concurrency=16, limit=args.social_limit)
        log.info("Social follower enrichment: %s", s_res)

    if args.command in ("export", "all"):
        exp = export_all(db_path=db_path)
        log.info("Exports written: %s", json.dumps(exp["summary"], indent=2))

    if args.command == "status":
        print_db_status(db_path)


def main() -> None:
    p = argparse.ArgumentParser(description="WV/PA/OH Chamber of Commerce scraper pipeline")
    p.add_argument("command", choices=["discover", "scrape", "enrich", "export", "all", "status"])
    p.add_argument("--db", default=str(DEFAULT_DB_PATH))
    p.add_argument("--states", default="", help="Comma-separated states e.g. WV,PA,OH")
    p.add_argument("--concurrency", type=int, default=8)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--retry-empty", action="store_true")
    p.add_argument("--max-subpages", type=int, default=75)
    p.add_argument("--max-profile-fetches", type=int, default=200)
    p.add_argument("--enrich-limit", type=int, default=None)
    p.add_argument("--social-limit", type=int, default=None)
    args = p.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
