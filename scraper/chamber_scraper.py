"""Multi-platform Chamber of Commerce directory detector and scraper."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from .extractors import (
    classify_social_url,
    extract_from_html,
    parse_address_parts,
    unwrap_redirect_url,
    validate_phone,
)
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

DIRECTORY_PATHS = [
    "/list/",
    "/list/ql/",
    "/directory/",
    "/member-directory/",
    "/business-directory/",
    "/members/",
    "/member-list/",
    "/our-members/",
    "/find-a-business/",
    "/find-a-member/",
    "/search-members/",
    "/chamber-directory/",
    "/allcategories",
]

SUBDOMAIN_CANDIDATES = [
    ("business", "/list"),
    ("business", "/list/ql"),
    ("business", "/directory"),
    ("business", "/member-directory"),
    ("members", "/list"),
    ("members", "/directory"),
    ("members", "/atlas/directory/search"),
    ("web", "/allcategories"),
    ("web", "/atlas/directory/search"),
    ("web", "/search"),
    ("web", "/directory"),
]

NAV_DIRECTORY_KEYWORDS = [
    "business directory",
    "member directory",
    "chamber directory",
    "investor directory",
    "find a member",
    "find a business",
    "our members",
    "member list",
    "online directory",
    "directory",
]

WP_DEMO_PLACEHOLDERS = {
    "grubber hub",
    "cheerful rhino",
    "lonesome dove",
    "heavenly creations",
    "golden palace",
    "delicious donuts",
    "hungry dog",
}

BOILERPLATE_NAME_RE = re.compile(
    r"^(home|about|contact|events|calendar|news|blog|join|membership|login|"
    r"member login|sign in|register|privacy policy|terms|search|directory|"
    r"business directory|member directory|all categories|back to top|"
    r"view all|learn more|read more|click here|sponsored|advertisement|"
    r"advanced search|new members|coupons and discounts|chamber event calendar)$",
    re.IGNORECASE,
)

NON_BIZ_EXTERNAL_HOSTS = (
    "growthzoneapp.com",
    "growthzonecms.com",
    "chambermaster.com",
    "wliinc",
    "weblinkconnect.com",
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "tiktok.com",
    "google.com",
    "maps.google",
    "goo.gl",
    "apple.com",
    "issuu.com",
    "constantcontact.com",
    "conta.cc",
    "mailchi.mp",
    "eventbrite.com",
    "zoom.us",
    "adobe.com",
    "microsoft.com",
    "wordpress.org",
    "userway.org",
)


async def fetch_html(
    client: httpx.AsyncClient, url: str, timeout: float = 14.0
) -> tuple[int, str, str]:
    try:
        r = await client.get(url, headers=HEADERS, timeout=timeout, follow_redirects=True)
        ctype = r.headers.get("content-type", "").lower()
        if r.status_code == 200 and ("html" in ctype or "xml" in ctype or "text" in ctype or not ctype):
            return r.status_code, str(r.url), r.text
        return r.status_code, str(r.url), ""
    except Exception:
        return 0, url, ""


def detect_platform(html: str, url: str) -> str:
    h = (html or "").lower()
    u = (url or "").lower()
    if "/atlas/" in u or "weblinkconnect.com" in h:
        return "atlas"
    if "listingresults_all_container" in h or "wliinc" in h or "/allcategories" in u:
        return "weblink"
    if "chambermaster.com" in u or "mn-listing" in h or "mn-title" in h or "chambermaster" in h:
        if "gz-card" in h or "gz-directory-card" in h or "gz-results-card" in h:
            return "growthzone"
        return "chambermaster"
    if "growthzone" in h or "growthzoneapp.com" in u or "gz-card" in h or "gz-directory-card" in h or "gz-results-card" in h:
        return "growthzone"
    if "locable.com" in h or "locable.com" in u:
        return "locable"
    if "memberclicks" in h or "memberclicks" in u:
        return "memberclicks"
    if "directorist" in h or "wpbdp" in h or "geodir" in h or "wp-content" in h:
        return "wordpress"
    if "civicplus" in h:
        return "civicplus"
    return "generic"


def _root_host(netloc: str) -> str:
    h = netloc.lower().split(":")[0]
    for prefix in ("www.", "business.", "members.", "web."):
        if h.startswith(prefix):
            return h[len(prefix):]
    return h


def _is_external_site(href: str, chamber_url: str) -> bool:
    if not href or not href.startswith(("http://", "https://")):
        return False
    h = urlparse(href).netloc.lower()
    if not h:
        return False
    if any(bad in h for bad in NON_BIZ_EXTERNAL_HOSTS):
        return False
    return _root_host(h) != _root_host(urlparse(chamber_url).netloc)


def _clean_text(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def _valid_biz_name(name: str, chamber_name: str = "") -> bool:
    n = _clean_text(name)
    if len(n) < 2 or len(n) > 130:
        return False
    if BOILERPLATE_NAME_RE.match(n):
        return False
    if chamber_name and n.lower() == chamber_name.lower():
        return False
    return True


def _strip_page_chrome(html: str) -> str:
    """Remove header/footer/nav chrome before scanning detail HTML for contacts/socials."""
    soup = BeautifulSoup(html, "lxml")
    for sel in (
        "header", "footer", "nav",
        "#header", ".header", ".site-header", "#site-header",
        "#footer", ".footer", ".site-footer", "#site-footer",
        ".navbar", ".menu", ".breadcrumb", ".breadcrumbs",
    ):
        for tag in soup.select(sel):
            tag.decompose()
    # Prefer dedicated member detail container if present
    for container_sel in (
        ".mn-content",
        ".gz-member-details",
        "#gz-info",
        ".gz-wrapper",
        ".ListingDetails_All_CONTAINER",
        "[class*='ListingDetails_Level']",
        "main",
        "#main",
        "article",
    ):
        found = soup.select(container_sel)
        if found:
            return "".join(str(el) for el in found)
    return str(soup)


def _filter_chamber_socials(socials: dict[str, str], chamber_socials: dict[str, str]) -> dict[str, str]:
    if not chamber_socials:
        return socials
    chamber_urls = {v.rstrip("/").lower() for v in chamber_socials.values() if v}
    return {
        k: v
        for k, v in socials.items()
        if v and v.rstrip("/").lower() not in chamber_urls
    }


def _parse_weblink_classic(
    html: str,
    page_url: str,
    chamber: dict[str, Any],
    category_hint: str = "",
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    results: list[dict[str, Any]] = []
    seen_local: set[str] = set()
    chamber_url = chamber["url"]
    chamber_name = chamber["name"]
    state = chamber["state"]

    for card in soup.select(".ListingResults_All_CONTAINER"):
        name_el = card.select_one("span[itemprop='name'] a, span[itemprop='name'], .ListingResults_All_ENTRYTITLELEFT a")
        if not name_el:
            continue
        name = _clean_text(name_el.get_text(" ", strip=True))
        if not _valid_biz_name(name, chamber_name) or name.lower() in seen_local:
            continue
        seen_local.add(name.lower())

        st_el = card.select_one("span[itemprop='street-address']")
        street = _clean_text(st_el.get_text(" ", strip=True)) if st_el else ""
        city_el = card.select_one("span[itemprop='locality']")
        city = _clean_text(city_el.get_text(" ", strip=True)) if city_el else ""
        reg_el = card.select_one("span[itemprop='region']")
        region = _clean_text(reg_el.get_text(" ", strip=True)) if reg_el else ""
        zip_el = card.select_one("span[itemprop='postal-code']")
        postal = _clean_text(zip_el.get_text(" ", strip=True)) if zip_el else ""
        addr = ", ".join([p for p in (street, city, f"{region} {postal}".strip()) if p])

        extracted = extract_from_html(str(card), page_url)
        phone = extracted["phones"][0] if extracted["phones"] else ""
        if not phone:
            ph_el = card.select_one("[class*='PHONE']")
            if ph_el:
                phone = validate_phone(ph_el.get_text(" ", strip=True)) or ""

        desc_el = card.select_one("[class*='DESCRIPTIONBOX'], [class*='DESCRIPTION']")
        desc = _clean_text(desc_el.get_text(" ", strip=True)) if desc_el else ""

        profile_a = card.select_one("span[itemprop='name'] a[href], .ListingResults_All_ENTRYTITLELEFT a[href]")
        profile_url = urljoin(page_url, profile_a["href"]) if profile_a else ""

        website = ""
        socials = dict(extracted["socials"])
        for a in card.select("a[href]"):
            href = a.get("href", "").strip()
            if not href or href.startswith(("#", "javascript:", "tel:", "mailto:")):
                continue
            abs_u = urljoin(page_url, href)
            unwrapped = unwrap_redirect_url(abs_u)
            soc = classify_social_url(unwrapped)
            if soc:
                socials.setdefault(soc[0], soc[1])
                continue
            if _is_external_site(unwrapped, chamber_url) and _is_external_site(unwrapped, page_url):
                if not website:
                    website = unwrapped

        st_code = region.upper() if region.upper() in ("WV", "PA", "OH") else state
        raw_cats = category_hint.strip()
        niche = normalize_niche(raw_cats, name, desc)
        results.append(
            {
                "business_name": name,
                "state": st_code,
                "county": chamber.get("county", ""),
                "city": city or chamber.get("city", ""),
                "address": addr,
                "zip_code": postal,
                "phone": phone,
                "phones": extracted["phones"] or ([phone] if phone else []),
                "emails": extracted["emails"],
                "website": website,
                "niche": niche,
                "raw_categories": raw_cats,
                "description": desc[:600],
                "chamber_name": chamber_name,
                "chamber_url": chamber_url,
                "profile_url": profile_url,
                "directory_url": page_url,
                "platform": "weblink",
                "socials": socials,
            }
        )
    return results


def _parse_growthzone_or_micronet(
    html: str,
    page_url: str,
    chamber: dict[str, Any],
    category_hint: str = "",
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    results: list[dict[str, Any]] = []
    seen_local: set[str] = set()
    chamber_url = chamber["url"]
    chamber_name = chamber["name"]
    state = chamber["state"]

    card_selectors = [
        ".card.gz-directory-card",
        ".card.gz-results-card",
        ".gz-list-card-wrapper .card",
        ".gz-card",
        ".gz-business-card",
        ".mn-listing",
        "[class*='gz-member']",
    ]

    for sel in card_selectors:
        cards = soup.select(sel)
        if not cards:
            continue
        for card in cards:
            name_el = card.select_one(
                ".gz-card-title, .card-header, .mn-title a, .mn-title, .gz-member-name, h3 a, h4 a, h3, h4"
            )
            if not name_el:
                continue
            name = _clean_text(name_el.get_text(" ", strip=True))
            if not _valid_biz_name(name, chamber_name) or name.lower() in seen_local:
                continue
            seen_local.add(name.lower())

            extracted = extract_from_html(str(card), page_url)
            addr_el = card.select_one(".gz-card-address, .mn-address, [class*='address'], address")
            address = _clean_text(addr_el.get_text(" ", strip=True)) if addr_el else ""
            if not address:
                csz = card.select_one(".mn-citystatezip, .gz-card-city")
                if csz:
                    address = _clean_text(csz.get_text(" ", strip=True))
            city, addr_state, zip_code = parse_address_parts(address)

            cat_els = card.select(".gz-cat, .gz-card-cat, .mn-cats, .mn-cat, [class*='category']")
            raw_cats = ", ".join(
                dict.fromkeys(
                    _clean_text(c.get_text(" ", strip=True))
                    for c in cat_els
                    if _clean_text(c.get_text(" ", strip=True))
                )
            )
            if category_hint and category_hint.lower() not in raw_cats.lower():
                raw_cats = f"{category_hint}, {raw_cats}".strip(", ")

            website = ""
            profile_url = ""
            socials = dict(extracted["socials"])
            for a in card.select("a[href]"):
                raw_href = a.get("href", "").strip()
                if not raw_href or raw_href.startswith(("#", "javascript:", "tel:", "mailto:")):
                    continue
                abs_href = urljoin(page_url, raw_href)
                unwrapped = unwrap_redirect_url(abs_href)

                soc = classify_social_url(unwrapped)
                if soc:
                    socials.setdefault(soc[0], soc[1])
                    continue

                if any(
                    pat in abs_href.lower()
                    for pat in ("/list/member/", "/details/", "/member/", "memberid=", "/directory/member/")
                ) and not profile_url:
                    profile_url = abs_href
                    continue

                cls = " ".join(a.get("class") or []).lower()
                txt = _clean_text(a.get_text(" ", strip=True)).lower()
                if (
                    "website" in cls
                    or "mn-website" in cls
                    or "visit website" in txt
                    or txt == "website"
                    or _is_external_site(unwrapped, chamber_url)
                ) and _is_external_site(unwrapped, page_url):
                    if not website:
                        website = unwrapped

            if not profile_url:
                name_a = card.select_one(".gz-card-title a[href], .mn-title a[href], h3 a[href], h4 a[href]")
                if name_a:
                    cand = urljoin(page_url, name_a["href"])
                    if not _is_external_site(cand, page_url):
                        profile_url = cand

            phone = extracted["phones"][0] if extracted["phones"] else ""
            if not phone:
                ph_el = card.select_one(".gz-card-phone, .mn-phone, [class*='phone']")
                if ph_el:
                    phone = validate_phone(ph_el.get_text(" ", strip=True)) or ""

            niche = normalize_niche(raw_cats, name, extracted.get("description", ""))
            results.append(
                {
                    "business_name": name,
                    "state": addr_state or state,
                    "county": chamber.get("county", ""),
                    "city": city or chamber.get("city", ""),
                    "address": address,
                    "zip_code": zip_code,
                    "phone": phone,
                    "phones": extracted["phones"],
                    "emails": extracted["emails"],
                    "website": website,
                    "niche": niche,
                    "raw_categories": raw_cats,
                    "description": extracted.get("description", ""),
                    "chamber_name": chamber_name,
                    "chamber_url": chamber_url,
                    "profile_url": profile_url,
                    "directory_url": page_url,
                    "platform": detect_platform(html, page_url),
                    "socials": socials,
                }
            )
        if results:
            break

    return results


def _parse_generic_cards(
    html: str,
    page_url: str,
    chamber: dict[str, Any],
    category_hint: str = "",
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    results: list[dict[str, Any]] = []
    seen_local: set[str] = set()
    chamber_url = chamber["url"]
    chamber_name = chamber["name"]
    state = chamber["state"]
    platform = detect_platform(html, page_url)

    card_selectors = [
        ".directorist-listing-single",
        ".wpbdp-listing",
        ".geodir-category-list-view > li",
        ".cn-list-row",
        ".member-card",
        ".business-card",
        ".member-listing",
        ".member-item",
        ".business-item",
        ".directory-listing",
        ".listing-item",
        ".views-row",
        ".rt-article-bg",
        ".business-box .business-card",
        "article.member",
        "article[class*='listing']",
        "table tr",
    ]
    name_selectors = [
        ".directorist-listing-title a",
        ".listing-title a",
        ".member-name",
        ".business-name",
        ".company-name",
        ".entry-title a",
        ".entry-title",
        "h2.title a",
        "h2 a",
        "h3 a",
        "h4 a",
        "h2",
        "h3",
        "h4",
        "strong a",
        "td:first-child a",
        "td:first-child",
    ]

    for csel in card_selectors:
        cards = soup.select(csel)
        if len(cards) < 2 and csel == "table tr":
            continue
        if not cards:
            continue

        batch: list[dict[str, Any]] = []
        for card in cards:
            name = ""
            for nsel in name_selectors:
                el = card.select_one(nsel)
                if el:
                    cand = _clean_text(el.get_text(" ", strip=True))
                    if cand:
                        name = cand
                        break
            if not _valid_biz_name(name, chamber_name) or name.lower() in seen_local:
                continue

            extracted = extract_from_html(str(card), page_url)
            phone = extracted["phones"][0] if extracted["phones"] else ""
            addr_el = card.select_one("[class*='address'], [class*='addr'], address, .location")
            address = _clean_text(addr_el.get_text(" ", strip=True)) if addr_el else ""
            city, addr_state, zip_code = parse_address_parts(address)

            website = ""
            profile_url = ""
            socials = dict(extracted["socials"])
            for a in card.select("a[href]"):
                href = a.get("href", "").strip()
                if not href or href.startswith(("#", "javascript:", "tel:", "mailto:")):
                    continue
                abs_href = urljoin(page_url, href)
                unwrapped = unwrap_redirect_url(abs_href)
                soc = classify_social_url(unwrapped)
                if soc:
                    socials.setdefault(soc[0], soc[1])
                    continue
                if _is_external_site(unwrapped, chamber_url) and _is_external_site(unwrapped, page_url):
                    if not website:
                        website = unwrapped
                elif not profile_url and abs_href.rstrip("/") != page_url.rstrip("/"):
                    profile_url = abs_href

            if not (phone or extracted["emails"] or website or address or profile_url):
                continue

            seen_local.add(name.lower())
            cat_el = card.select_one("[class*='category'], .cat, .badge, .tag")
            raw_cats = _clean_text(cat_el.get_text(" ", strip=True)) if cat_el else ""
            if category_hint and category_hint.lower() not in raw_cats.lower():
                raw_cats = f"{category_hint}, {raw_cats}".strip(", ")

            batch.append(
                {
                    "business_name": name,
                    "state": addr_state or state,
                    "county": chamber.get("county", ""),
                    "city": city or chamber.get("city", ""),
                    "address": address,
                    "zip_code": zip_code,
                    "phone": phone,
                    "phones": extracted["phones"],
                    "emails": extracted["emails"],
                    "website": website,
                    "niche": normalize_niche(raw_cats, name, extracted.get("description", "")),
                    "raw_categories": raw_cats,
                    "description": extracted.get("description", ""),
                    "chamber_name": chamber_name,
                    "chamber_url": chamber_url,
                    "profile_url": profile_url,
                    "directory_url": page_url,
                    "platform": platform,
                    "socials": socials,
                }
            )
        if len(batch) >= 2:
            results = batch
            break

    return results


def _parse_nextjs_rsc_members(
    html: str, page_url: str, chamber: dict[str, Any]
) -> list[dict[str, Any]]:
    if '\\"members\\":[{' not in html and '"members":[{' not in html:
        return []
    results: list[dict[str, Any]] = []
    seen_local: set[str] = set()
    # Unescape Next.js RSC escaped JSON payload
    for raw_m in re.finditer(r'(?:\\?"members\\?"\s*:\s*\[)', html):
        start = raw_m.end() - 1
        snippet = html[start : start + 500000]
        if '\\"' in snippet[:200]:
            snippet = snippet.replace('\\"', '"').replace("\\\\", "\\")
        # Find balanced JSON array
        depth = 0
        in_str = False
        esc = False
        end_idx = -1
        for i, ch in enumerate(snippet):
            if esc:
                esc = False
                continue
            if ch == "\\" and in_str:
                esc = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if not in_str:
                if ch == "[":
                    depth += 1
                elif ch == "]":
                    depth -= 1
                    if depth == 0:
                        end_idx = i + 1
                        break
        if end_idx <= 0:
            continue
        try:
            arr = json.loads(snippet[:end_idx])
        except Exception:
            continue
        if not isinstance(arr, list):
            continue
        for item in arr:
            if not isinstance(item, dict):
                continue
            name = _clean_text(item.get("name"))
            if not _valid_biz_name(name, chamber["name"]) or name.lower() in seen_local:
                continue
            seen_local.add(name.lower())
            address = _clean_text(item.get("address"))
            city, addr_state, zp = parse_address_parts(address)
            city = city or _clean_text(item.get("city")) or chamber.get("city", "")
            phone = validate_phone(item.get("phone")) or ""
            website = _clean_text(item.get("website"))
            cats = item.get("categories") or []
            raw_cats = ", ".join(str(c).strip() for c in cats if str(c).strip())
            desc = _clean_text(item.get("description"))
            socials: dict[str, str] = {}
            if isinstance(item.get("social"), dict):
                for k, v in item["social"].items():
                    if isinstance(v, str) and v.startswith("http"):
                        sc = classify_social_url(v)
                        if sc:
                            socials[sc[0]] = sc[1]
            results.append(
                {
                    "business_name": name,
                    "state": addr_state or chamber["state"],
                    "county": chamber.get("county", ""),
                    "city": city,
                    "address": address,
                    "zip_code": zp,
                    "phone": phone,
                    "phones": [phone] if phone else [],
                    "emails": [item["email"].strip().lower()] if item.get("email") and "@" in str(item["email"]) else [],
                    "website": website,
                    "niche": normalize_niche(raw_cats, name, desc),
                    "raw_categories": raw_cats,
                    "description": desc[:600],
                    "chamber_name": chamber["name"],
                    "chamber_url": chamber["url"],
                    "profile_url": page_url,
                    "directory_url": page_url,
                    "platform": "nextjs_rsc",
                    "socials": socials,
                    "detail_enriched": 1,
                }
            )
    return results


def _parse_directory_page(
    html: str,
    page_url: str,
    chamber: dict[str, Any],
    category_hint: str = "",
) -> list[dict[str, Any]]:
    rsc_items = _parse_nextjs_rsc_members(html, page_url, chamber)
    if rsc_items:
        return rsc_items
    platform = detect_platform(html, page_url)
    if platform == "weblink":
        items = _parse_weblink_classic(html, page_url, chamber, category_hint)
        if items:
            return items
    if platform in ("growthzone", "chambermaster"):
        items = _parse_growthzone_or_micronet(html, page_url, chamber, category_hint)
        if items:
            return items
    items = _parse_generic_cards(html, page_url, chamber, category_hint)
    # Guard against unconfigured WordPress directory demo theme listings
    if items and sum(1 for b in items if b["business_name"].lower() in WP_DEMO_PLACEHOLDERS) >= 3:
        return []
    return items


def _discover_category_or_alpha_urls(html: str, dir_url: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(html, "lxml")
    cat_links: list[tuple[str, str]] = []
    alpha_links: list[tuple[str, str]] = []
    seen_u: set[str] = set()
    dir_parsed = urlparse(dir_url)
    is_weblink = "/allcategories" in dir_url.lower() or "listingresults" in html.lower() or "weblink" in html.lower()

    for a in soup.select("a[href]"):
        href = a.get("href", "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        abs_u = urljoin(dir_url, href)
        txt = _clean_text(a.get_text(" ", strip=True))
        low_u = abs_u.lower()
        if abs_u in seen_u:
            continue

        if (
            "/list/ql/" in low_u
            or "/directory/ql/" in low_u
            or "/list/category/" in low_u
            or "wpbdp_category/" in low_u
            or "wpbdp_view=all_listings" in low_u
            or re.search(r"/directory/\d+-[a-z0-9\-]+/?$", low_u)
        ) and txt:
            if txt.lower() not in ("all categories", "all", "back", "quick links", "view all"):
                seen_u.add(abs_u)
                cat_links.append((abs_u, "" if "all_listings" in low_u else txt))
                continue

        if (
            "/searchalpha/" in low_u
            or "findstartswith?term=" in low_u
            or re.search(r"[?&](?:alpha|letter|term)=[a-z0-9]$", low_u)
        ):
            seen_u.add(abs_u)
            alpha_links.append((abs_u, ""))
            continue

        if is_weblink and urlparse(abs_u).netloc == dir_parsed.netloc and txt:
            path = urlparse(abs_u).path.strip("/")
            if (
                path
                and "/" not in path
                and path.lower() not in ("search", "advancedsearch", "allcategories", "portal", "events", "coupons", "login", "join", "atlas")
                and not path.lower().endswith((".aspx", ".html", ".php", ".pdf"))
                and len(txt) > 2
            ):
                seen_u.add(abs_u)
                cat_links.append((abs_u, txt))

    combined: list[tuple[str, str]] = []
    seen_c: set[str] = set()
    # Keep top category pages (for exact niche tagging) + all A-Z alpha pages (for 100% member coverage)
    for u, cat in cat_links[:30] + alpha_links:
        if u not in seen_c:
            seen_c.add(u)
            combined.append((u, cat))
    return combined


def _next_page_url(html: str, current_url: str) -> str | None:
    soup = BeautifulSoup(html, "lxml")
    for sel in [
        "a[rel='next']",
        "a.next",
        "a.page-numbers.next",
        ".pagination a.next",
        ".pager-next a",
        "a[aria-label='Next page']",
        "a[aria-label='Next']",
        "a[title='Next']",
        "li.next a",
        ".gz-pager [aria-label='Next page']",
    ]:
        el = soup.select_one(sel)
        if el and el.get("href"):
            nxt = urljoin(current_url, el["href"])
            if nxt != current_url and not nxt.endswith("#"):
                return nxt
    return None


def _score_directory_candidate(
    url: str, html: str, chamber: dict[str, Any], chamber_root: str
) -> tuple[int, str, list[dict[str, Any]], list[tuple[str, str]]]:
    plat = detect_platform(html, url)
    items = _parse_directory_page(html, url, chamber)
    if items and items[0].get("platform"):
        plat = items[0]["platform"]
    sub_links = _discover_category_or_alpha_urls(html, url)
    if not items and not sub_links and plat != "atlas":
        return 0, plat, items, sub_links

    score = len(items) * 5 + min(len(sub_links), 50) * 2
    if plat in ("growthzone", "chambermaster", "weblink", "locable", "atlas", "nextjs_rsc"):
        score += 20
    if "/allcategories" in url.lower() and sub_links:
        score += 40
    if "/list" in url.lower() and sub_links:
        score += 30

    cand_root = _root_host(urlparse(url).netloc)
    if cand_root == chamber_root:
        score += 120
    elif any(h in cand_root for h in ("growthzoneapp.com", "chambermaster.com", "locable.com", "wliinc")):
        score += 90
    else:
        score -= 80
    return score, plat, items, sub_links


async def find_directory_entry(
    client: httpx.AsyncClient, chamber: dict[str, Any]
) -> tuple[str | None, str, str, dict[str, str], bool]:
    """
    Returns (directory_url, html, platform, chamber_own_socials, antibot_blocked).
    """
    base_url = chamber["url"].rstrip("/")
    parsed = urlparse(base_url)
    root_dom = _root_host(parsed.netloc)

    candidate_urls: list[str] = []
    chamber_socials: dict[str, str] = {}
    antibot_blocked = False

    status, final_home, home_html = await fetch_html(client, base_url, timeout=12.0)
    if status == 403 and "just a moment" in (home_html or "").lower():
        antibot_blocked = True
    if status == 200 and home_html:
        home_ext = extract_from_html(home_html, final_home)
        chamber_socials = home_ext.get("socials") or {}

        soup = BeautifulSoup(home_html, "lxml")
        for a in soup.select("a[href]"):
            href = a.get("href", "").strip()
            if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue
            abs_u = urljoin(final_home, href)
            txt = _clean_text(a.get_text(" ", strip=True)).lower()
            low_u = abs_u.lower()
            if any(
                bad in low_u
                for bad in (
                    "facebook.com", "instagram.com", "linkedin.com", "twitter.com", "youtube.com",
                    "newmemberapp", "/login", "/portal", "/join", "/ap/contribute", "/membershipapplication",
                    "/ap/membership", "podcast", "virtual-operations", "/events", "/calendar", "/awards",
                    "/benefits", "/blog", "/news", "/newsletter", "/application", "/apply",
                )
            ):
                continue
            cand_root = _root_host(urlparse(abs_u).netloc)
            is_own_or_saas = (
                cand_root == root_dom
                or "chambermaster.com" in low_u
                or "growthzoneapp.com" in low_u
                or "locable.com" in low_u
                or "wliinc" in low_u
            )
            if is_own_or_saas and (
                f"business.{root_dom}" in low_u
                or f"members.{root_dom}" in low_u
                or f"web.{root_dom}" in low_u
                or "chambermaster.com" in low_u
                or "growthzoneapp.com" in low_u
                or any(kw in txt for kw in NAV_DIRECTORY_KEYWORDS)
                or any(p in low_u for p in ("/member-directory", "/business-directory", "/investor-directory", "/active-member-directory", "/activememberdirectory", "/directory", "/list", "/allcategories"))
            ):
                if abs_u not in candidate_urls:
                    candidate_urls.append(abs_u)

        for host_match in re.findall(r"https?://([a-z0-9\-]+\.(?:growthzoneapp|chambermaster)\.com)", home_html, re.I):
            for p in ("/list", "/directory"):
                u = f"https://{host_match}{p}"
                if u not in candidate_urls:
                    candidate_urls.append(u)

        for u in list(candidate_urls):
            pu = urlparse(u)
            if pu.netloc.startswith("web.") and pu.path.rstrip("/") in ("", "/search"):
                allcat = f"{pu.scheme}://{pu.netloc}/allcategories"
                if allcat not in candidate_urls:
                    candidate_urls.insert(0, allcat)

    for sub, path in SUBDOMAIN_CANDIDATES:
        u = f"https://{sub}.{root_dom}{path}"
        if u not in candidate_urls:
            candidate_urls.append(u)

    if status != 0:
        base_root = f"{urlparse(final_home or base_url).scheme}://{urlparse(final_home or base_url).netloc}"
        for path in DIRECTORY_PATHS:
            u = base_root + path
            if u not in candidate_urls:
                candidate_urls.append(u)

    probe_sem = asyncio.Semaphore(12)

    async def _probe(u: str) -> tuple[int, str, str, str]:
        nonlocal antibot_blocked
        async with probe_sem:
            try:
                r = await client.get(u, headers=HEADERS, timeout=4.5, follow_redirects=True)
                if r.status_code == 403 and "just a moment" in r.text.lower():
                    antibot_blocked = True
                    return 0, "", "", ""
                if r.status_code != 200 or not r.text:
                    return 0, "", "", ""
                fin, html = str(r.url), r.text
            except Exception:
                return 0, "", "", ""
            sc, plat, items, sub_links = _score_directory_candidate(fin, html, chamber, root_dom)
            if not items and not sub_links and plat not in ("growthzone", "chambermaster", "weblink", "locable", "atlas", "nextjs_rsc"):
                return 0, "", "", ""
            return sc, fin, html, plat

    batch1 = candidate_urls[:16]
    res1 = await asyncio.gather(*[_probe(u) for u in batch1])
    best = max(res1, key=lambda x: x[0], default=(0, "", "", ""))
    if best[0] >= 50:
        return best[1], best[2], best[3], chamber_socials, antibot_blocked

    batch2 = candidate_urls[16:28]
    if batch2:
        res2 = await asyncio.gather(*[_probe(u) for u in batch2])
        best = max([best] + list(res2), key=lambda x: x[0], default=(0, "", "", ""))
        if best[0] > 0:
            return best[1], best[2], best[3], chamber_socials, antibot_blocked

    if best[0] > 0:
        return best[1], best[2], best[3], chamber_socials, antibot_blocked
    return None, "", "", chamber_socials, antibot_blocked


async def _enrich_member_profile(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    biz: dict[str, Any],
    chamber_domain: str,
    chamber_socials: dict[str, str],
) -> None:
    prof_url = biz.get("profile_url")
    if not prof_url:
        return
    async with sem:
        st, fin, html = await fetch_html(client, prof_url, timeout=12.0)
    if st != 200 or not html:
        return

    soup = BeautifulSoup(html, "lxml")
    scoped_html = _strip_page_chrome(html)
    extracted = extract_from_html(scoped_html, fin, ignore_email_domains={chamber_domain})
    biz_socials = _filter_chamber_socials(extracted.get("socials") or {}, chamber_socials)

    cats = [
        _clean_text(el.get_text(" ", strip=True))
        for el in soup.select(".gz-cat, .gz-member-cats a, .mn-member-cats li, .mn-cats a, [class*='category'] a, .ListingDetails_Level5_CATEGORIES a")
    ]
    cats = [c for c in cats if c and len(c) < 60]
    if cats:
        merged_cats = list(
            dict.fromkeys([c.strip() for c in biz.get("raw_categories", "").split(",") if c.strip()] + cats)
        )
        biz["raw_categories"] = ", ".join(merged_cats[:6])
        biz["niche"] = normalize_niche(
            biz["raw_categories"], biz["business_name"], extracted.get("description", "")
        )

    if not biz.get("address"):
        addr_el = soup.select_one(".gz-member-address, .mn-address, [itemprop='address'], address")
        if addr_el:
            addr = _clean_text(addr_el.get_text(" ", strip=True))
            biz["address"] = addr
            c, st_code, zp = parse_address_parts(addr)
            if c:
                biz["city"] = c
            if st_code:
                biz["state"] = st_code
            if zp:
                biz["zip_code"] = zp

    if not biz.get("website"):
        scoped_soup = BeautifulSoup(scoped_html, "lxml")
        for a in scoped_soup.select("a[href]"):
            href = a.get("href", "").strip()
            unwrapped = unwrap_redirect_url(urljoin(fin, href))
            if classify_social_url(unwrapped):
                continue
            cls = " ".join(a.get("class") or []).lower()
            txt = _clean_text(a.get_text(" ", strip=True)).lower()
            if (
                "website" in cls
                or "visit" in txt
                or "homepage" in txt
                or _is_external_site(unwrapped, biz["chamber_url"])
            ) and _is_external_site(unwrapped, fin):
                biz["website"] = unwrapped
                break

    if extracted["emails"]:
        biz["emails"] = list(dict.fromkeys((biz.get("emails") or []) + extracted["emails"]))[:6]
    if extracted["phones"]:
        biz["phones"] = list(dict.fromkeys((biz.get("phones") or []) + extracted["phones"]))[:6]
        if not biz.get("phone") and biz["phones"]:
            biz["phone"] = biz["phones"][0]
    if biz_socials:
        biz.setdefault("socials", {}).update(biz_socials)
    if extracted["description"] and not biz.get("description"):
        biz["description"] = extracted["description"]
    biz["detail_enriched"] = 1


async def scrape_single_chamber(
    chamber: dict[str, Any],
    max_subpages: int = 120,
    max_pagination: int = 12,
    enrich_profiles: bool = True,
    max_profile_fetches: int = 200,
) -> dict[str, Any]:
    chamber_url = chamber["url"].rstrip("/")
    chamber_domain = _root_host(urlparse(chamber_url).netloc)

    async with httpx.AsyncClient(follow_redirects=True) as client:
        dir_url, dir_html, platform, chamber_socials, antibot_blocked = await find_directory_entry(client, chamber)
        if not dir_url or not dir_html:
            return {
                "directory_url": "",
                "platform": "",
                "status": "blocked_antibot" if antibot_blocked else "empty",
                "businesses": [],
                "error": "Blocked by Cloudflare/anti-bot challenge" if antibot_blocked else "No member directory found",
            }

        if platform == "atlas":
            return {
                "directory_url": dir_url,
                "platform": "atlas",
                "status": "needs_browser",
                "businesses": [],
                "error": "Atlas SPA requires browser rendering",
            }

        all_items: list[dict[str, Any]] = []
        by_name: dict[str, dict[str, Any]] = {}

        def _add_batch(batch: list[dict[str, Any]]) -> int:
            added = 0
            for item in batch:
                item["socials"] = _filter_chamber_socials(item.get("socials") or {}, chamber_socials)
                key = item["business_name"].lower().strip()
                if key in by_name:
                    ex = by_name[key]
                    if item.get("raw_categories"):
                        cats = list(
                            dict.fromkeys(
                                [c.strip() for c in ex.get("raw_categories", "").split(",") if c.strip()]
                                + [c.strip() for c in item["raw_categories"].split(",") if c.strip()]
                            )
                        )
                        ex["raw_categories"] = ", ".join(cats[:6])
                        ex["niche"] = normalize_niche(
                            ex["raw_categories"], ex["business_name"], ex.get("description", "")
                        )
                    for field in ("phone", "address", "city", "website", "profile_url"):
                        if not ex.get(field) and item.get(field):
                            ex[field] = item[field]
                    if item.get("socials"):
                        ex.setdefault("socials", {}).update(item["socials"])
                else:
                    by_name[key] = item
                    all_items.append(item)
                    added += 1
            return added

        _add_batch(_parse_directory_page(dir_html, dir_url, chamber))

        sub_urls = _discover_category_or_alpha_urls(dir_html, dir_url)[:max_subpages]
        if sub_urls:
            sub_sem = asyncio.Semaphore(12)

            async def _fetch_sub(u: str, cat_hint: str) -> None:
                async with sub_sem:
                    st, fin, html = await fetch_html(client, u, timeout=10.0)
                    if st == 200 and html:
                        _add_batch(_parse_directory_page(html, fin, chamber, category_hint=cat_hint))
                        cur_u, cur_h = fin, html
                        for _ in range(2):
                            nxt = _next_page_url(cur_h, cur_u)
                            if not nxt or nxt == cur_u:
                                break
                            st2, fin2, html2 = await fetch_html(client, nxt, timeout=10.0)
                            if st2 != 200 or not html2:
                                break
                            added = _add_batch(_parse_directory_page(html2, fin2, chamber, category_hint=cat_hint))
                            if added == 0:
                                break
                            cur_u, cur_h = fin2, html2

            await asyncio.gather(*[_fetch_sub(u, ch) for u, ch in sub_urls])

        cur_u, cur_h = dir_url, dir_html
        for _ in range(max_pagination):
            nxt = _next_page_url(cur_h, cur_u)
            if not nxt or nxt == cur_u:
                break
            st, fin, html = await fetch_html(client, nxt, timeout=10.0)
            if st != 200 or not html:
                break
            added = _add_batch(_parse_directory_page(html, fin, chamber))
            if added == 0:
                break
            cur_u, cur_h = fin, html

        if enrich_profiles and all_items:
            prof_sem = asyncio.Semaphore(14)
            targets = [
                b for b in all_items
                if b.get("profile_url")
                and (not b.get("website") or not b.get("emails") or not b.get("socials"))
            ][:max_profile_fetches]
            if targets:
                await asyncio.gather(
                    *[_enrich_member_profile(client, prof_sem, b, chamber_domain, chamber_socials) for b in targets],
                    return_exceptions=True,
                )

    return {
        "directory_url": dir_url,
        "platform": platform,
        "status": "scraped" if all_items else ("blocked_antibot" if antibot_blocked else "empty"),
        "businesses": all_items,
        "error": "" if all_items else ("Blocked by anti-bot challenge" if antibot_blocked else "Directory detected but 0 members parsed"),
    }
