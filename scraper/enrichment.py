"""Business website contact/social enricher and public social follower extractor."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from .db import DEFAULT_DB_PATH, compute_completeness, get_connection, utc_now
from .extractors import extract_follower_count_from_html, extract_from_html
from .niche_classifier import normalize_niche

log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

CONTACT_SUBPATHS = ["/contact", "/contact-us"]


async def _fetch_text(client: httpx.AsyncClient, url: str, timeout: float = 6.0) -> tuple[int, str]:
    try:
        t = httpx.Timeout(timeout, connect=4.0, read=timeout)
        r = await client.get(url, headers=HEADERS, timeout=t, follow_redirects=True)
        ctype = r.headers.get("content-type", "").lower()
        if len(r.content) > 1_500_000:
            return r.status_code, ""
        if "html" in ctype or "text" in ctype or not ctype:
            return r.status_code, r.text
        return r.status_code, ""
    except Exception:
        return 0, ""


async def enrich_business_websites(
    db_path: Path | str = DEFAULT_DB_PATH,
    concurrency: int = 55,
    limit: int | None = None,
    batch_size: int = 250,
) -> dict[str, int]:
    """
    For businesses with a website URL that haven't been website-enriched yet,
    fetch homepage + contact pages in checkpointed batches with strict per-task timeouts.
    """
    conn = get_connection(db_path)
    q = """
        SELECT id, business_name, website, domain, phone, phones_json, email, emails_json,
               niche, raw_categories, description,
               facebook_url, instagram_url, linkedin_url, x_url, youtube_url, tiktok_url,
               total_social_followers, address
        FROM businesses
        WHERE website != '' AND website_enriched = 0
        ORDER BY
            CASE state WHEN 'WV' THEN 0 WHEN 'PA' THEN 1 ELSE 2 END,
            completeness_score ASC,
            id ASC
    """
    if limit:
        q += f" LIMIT {int(limit)}"
    all_rows = [dict(r) for r in conn.execute(q).fetchall()]
    conn.close()

    if not all_rows:
        return {"processed": 0, "emails_added": 0, "socials_added": 0}

    total_processed = 0
    emails_added = 0
    socials_added = 0
    sem = asyncio.Semaphore(concurrency)

    limits = httpx.Limits(max_connections=concurrency + 20, max_keepalive_connections=30)
    async with httpx.AsyncClient(follow_redirects=True, limits=limits) as client:
        for start in range(0, len(all_rows), batch_size):
            chunk = all_rows[start : start + batch_size]
            updates: list[tuple[Any, ...]] = []

            async def _do_row(row: dict[str, Any]) -> None:
                nonlocal emails_added, socials_added
                base = row["website"].strip()
                if not base.startswith(("http://", "https://")):
                    base = "https://" + base
                parsed = urlparse(base)
                origin = f"{parsed.scheme}://{parsed.netloc}"

                st_home, html_home = await _fetch_text(client, base, timeout=6.0)
                htmls = [html_home] if st_home == 200 and html_home else []
                ext_home = (
                    extract_from_html(html_home, base)
                    if htmls
                    else {"emails": [], "phones": [], "socials": {}, "description": "", "ld_categories": []}
                )
                if html_home and (not ext_home["emails"] or not ext_home["socials"]):
                    sub_res = await asyncio.gather(
                        *[_fetch_text(client, urljoin(origin, p), timeout=5.0) for p in CONTACT_SUBPATHS],
                        return_exceptions=True,
                    )
                    for item in sub_res:
                        if isinstance(item, tuple) and item[0] == 200 and item[1]:
                            htmls.append(item[1])

                merged_emails = json.loads(row.get("emails_json") or "[]")
                merged_phones = json.loads(row.get("phones_json") or "[]")
                socials = {
                    "facebook": row.get("facebook_url") or "",
                    "instagram": row.get("instagram_url") or "",
                    "linkedin": row.get("linkedin_url") or "",
                    "twitter": row.get("x_url") or "",
                    "youtube": row.get("youtube_url") or "",
                    "tiktok": row.get("tiktok_url") or "",
                }
                desc = row.get("description") or ""
                ld_cats: list[str] = []

                for html in htmls:
                    ext = extract_from_html(html, base)
                    for e in ext["emails"]:
                        if e not in merged_emails:
                            merged_emails.append(e)
                    for p in ext["phones"]:
                        if p not in merged_phones:
                            merged_phones.append(p)
                    for plat, url in ext["socials"].items():
                        if not socials.get(plat):
                            socials[plat] = url
                    if not desc and ext.get("description"):
                        desc = ext["description"]
                    ld_cats.extend(ext.get("ld_categories") or [])

                if not row.get("email") and merged_emails:
                    emails_added += 1
                if not any(
                    row.get(k)
                    for k in ("facebook_url", "instagram_url", "linkedin_url", "x_url", "youtube_url", "tiktok_url")
                ) and any(socials.values()):
                    socials_added += 1

                niche = row.get("niche") or "General Business"
                if niche == "General Business":
                    niche = normalize_niche(
                        row.get("raw_categories") or ", ".join(ld_cats),
                        row["business_name"],
                        desc,
                    )

                primary_email = merged_emails[0] if merged_emails else ""
                primary_phone = merged_phones[0] if merged_phones else ""
                candidate_row = {
                    **row,
                    "phone": primary_phone,
                    "email": primary_email,
                    "niche": niche,
                    "facebook_url": socials["facebook"],
                    "instagram_url": socials["instagram"],
                    "linkedin_url": socials["linkedin"],
                    "x_url": socials["twitter"],
                    "youtube_url": socials["youtube"],
                    "tiktok_url": socials["tiktok"],
                }
                score = compute_completeness(candidate_row)
                updates.append(
                    (
                        primary_phone,
                        json.dumps(merged_phones[:6]),
                        primary_email,
                        json.dumps(merged_emails[:6]),
                        niche,
                        desc[:800],
                        socials["facebook"],
                        socials["instagram"],
                        socials["linkedin"],
                        socials["twitter"],
                        socials["youtube"],
                        socials["tiktok"],
                        score,
                        utc_now(),
                        row["id"],
                    )
                )

            async def _worker(row: dict[str, Any]) -> None:
                async with sem:
                    try:
                        await asyncio.wait_for(_do_row(row), timeout=14.0)
                    except Exception:
                        # Mark website_enriched=1 even on timeout so batch never stalls or re-retries hung hosts
                        updates.append(
                            (
                                row.get("phone") or "",
                                row.get("phones_json") or "[]",
                                row.get("email") or "",
                                row.get("emails_json") or "[]",
                                row.get("niche") or "General Business",
                                (row.get("description") or "")[:800],
                                row.get("facebook_url") or "",
                                row.get("instagram_url") or "",
                                row.get("linkedin_url") or "",
                                row.get("x_url") or "",
                                row.get("youtube_url") or "",
                                row.get("tiktok_url") or "",
                                compute_completeness(row),
                                utc_now(),
                                row["id"],
                            )
                        )

            await asyncio.gather(*[_worker(r) for r in chunk], return_exceptions=True)

            conn = get_connection(db_path)
            conn.executemany(
                """
                UPDATE businesses SET
                    phone = ?, phones_json = ?, email = ?, emails_json = ?,
                    niche = ?, description = ?,
                    facebook_url = ?, instagram_url = ?, linkedin_url = ?,
                    x_url = ?, youtube_url = ?, tiktok_url = ?,
                    website_enriched = 1, completeness_score = ?, updated_at = ?
                WHERE id = ?
                """,
                updates,
            )
            conn.commit()
            conn.close()
            total_processed += len(updates)
            log.info(
                "[WebEnrich %d/%d] +emails=%d +socials=%d",
                total_processed,
                len(all_rows),
                emails_added,
                socials_added,
            )

    return {
        "processed": total_processed,
        "emails_added": emails_added,
        "socials_added": socials_added,
    }


async def enrich_public_social_followers(
    db_path: Path | str = DEFAULT_DB_PATH,
    concurrency: int = 16,
    limit: int | None = None,
    batch_size: int = 250,
) -> dict[str, Any]:
    """
    Politely check public social profile URLs in checkpointed batches to capture
    follower/subscriber counts where publicly exposed without login walls or bot gates.
    """
    conn = get_connection(db_path)
    q = """
        SELECT id, business_name, phone, email, website, address, niche,
               facebook_url, instagram_url, linkedin_url, x_url, youtube_url, tiktok_url
        FROM businesses
        WHERE social_enriched = 0
          AND (youtube_url != '' OR instagram_url != '' OR facebook_url != ''
               OR tiktok_url != '' OR linkedin_url != '' OR x_url != '')
        ORDER BY
            CASE WHEN youtube_url != '' THEN 0 ELSE 1 END,
            completeness_score DESC,
            id ASC
    """
    if limit:
        q += f" LIMIT {int(limit)}"
    all_rows = [dict(r) for r in conn.execute(q).fetchall()]
    conn.close()

    if not all_rows:
        return {"processed": 0, "with_followers": 0, "platform_hits": {}}

    plat_sems = {
        "youtube": asyncio.Semaphore(12),
        "instagram": asyncio.Semaphore(5),
        "facebook": asyncio.Semaphore(5),
        "tiktok": asyncio.Semaphore(5),
        "linkedin": asyncio.Semaphore(4),
        "twitter": asyncio.Semaphore(4),
    }
    global_sem = asyncio.Semaphore(concurrency)
    platform_hits: dict[str, int] = {}
    with_followers = 0
    total_processed = 0
    blocked_counts: dict[str, int] = {p: 0 for p in plat_sems}

    async with httpx.AsyncClient(follow_redirects=True) as client:
        async def _check_one_url(platform: str, url: str) -> tuple[int | None, str]:
            if not url:
                return None, "none"
            if blocked_counts[platform] >= 25 and platform != "youtube":
                return None, "skipped_platform_gate"
            async with global_sem:
                async with plat_sems[platform]:
                    st, html = await _fetch_text(client, url, timeout=6.0)
                    if st in (401, 403, 429):
                        blocked_counts[platform] += 1
                        return None, f"http_{st}"
                    if st != 200 or not html:
                        return None, f"http_{st}"
                    cnt, reason = extract_follower_count_from_html(platform, html)
                    if reason in ("login_wall", "empty"):
                        blocked_counts[platform] += 1
                    elif cnt is not None:
                        blocked_counts[platform] = 0
                    return cnt, reason

        for start in range(0, len(all_rows), batch_size):
            chunk = all_rows[start : start + batch_size]
            updates: list[tuple[Any, ...]] = []

            async def _do_row(row: dict[str, Any]) -> None:
                nonlocal with_followers
                url_map = {
                    "youtube": row.get("youtube_url") or "",
                    "instagram": row.get("instagram_url") or "",
                    "facebook": row.get("facebook_url") or "",
                    "tiktok": row.get("tiktok_url") or "",
                    "linkedin": row.get("linkedin_url") or "",
                    "twitter": row.get("x_url") or "",
                }
                active_plats = [p for p, u in url_map.items() if u]
                checks = await asyncio.gather(
                    *[_check_one_url(p, url_map[p]) for p in active_plats],
                    return_exceptions=True,
                )
                counts: dict[str, int | None] = {}
                statuses: dict[str, str] = {}
                for plat, res in zip(active_plats, checks):
                    if isinstance(res, tuple):
                        cnt, st_msg = res
                        counts[plat] = cnt
                        statuses[plat] = st_msg
                        if cnt is not None:
                            platform_hits[plat] = platform_hits.get(plat, 0) + 1
                    else:
                        counts[plat] = None
                        statuses[plat] = "error"

                total = sum(v for v in counts.values() if isinstance(v, int))
                if total > 0:
                    with_followers += 1

                score = compute_completeness({**row, "total_social_followers": total})
                updates.append(
                    (
                        counts.get("facebook"),
                        counts.get("instagram"),
                        counts.get("linkedin"),
                        counts.get("twitter"),
                        counts.get("youtube"),
                        counts.get("tiktok"),
                        total,
                        json.dumps(statuses),
                        score,
                        utc_now(),
                        row["id"],
                    )
                )

            async def _worker(row: dict[str, Any]) -> None:
                try:
                    await asyncio.wait_for(_do_row(row), timeout=14.0)
                except Exception:
                    updates.append(
                        (
                            None, None, None, None, None, None, 0,
                            json.dumps({"status": "timeout"}),
                            compute_completeness(row), utc_now(), row["id"],
                        )
                    )

            await asyncio.gather(*[_worker(r) for r in chunk], return_exceptions=True)

            conn = get_connection(db_path)
            conn.executemany(
                """
                UPDATE businesses SET
                    facebook_followers = ?, instagram_followers = ?, linkedin_followers = ?,
                    x_followers = ?, youtube_followers = ?, tiktok_followers = ?,
                    total_social_followers = ?, social_status_json = ?,
                    social_enriched = 1, completeness_score = ?, updated_at = ?
                WHERE id = ?
                """,
                updates,
            )
            conn.commit()
            conn.close()
            total_processed += len(updates)
            log.info(
                "[SocialEnrich %d/%d] with_followers=%d hits=%s",
                total_processed,
                len(all_rows),
                with_followers,
                platform_hits,
            )

    return {
        "processed": total_processed,
        "with_followers": with_followers,
        "platform_hits": platform_hits,
    }
