"""Contact, address, JSON-LD, social URL, and public follower count extractors."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import phonenumbers
from bs4 import BeautifulSoup
from phonenumbers import NumberParseException

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,12}")
OBFUSCATED_EMAIL_RE = re.compile(
    r"([a-zA-Z0-9._%+\-]+)\s*\[at\]\s*([a-zA-Z0-9.\-]+)\s*\[dot\]\s*([a-zA-Z]{2,10})",
    re.IGNORECASE,
)
EMAIL_BLACKLIST = re.compile(
    r"\.(png|jpg|jpeg|gif|svg|webp|css|js|woff|woff2|ttf|ico|pdf)$|"
    r"(example|domain|yourname|test|noreply|no-reply|donotreply|mailer-daemon)@|"
    r"@(sentry\.io|wix\.com|wixpress\.com|squarespace\.com|wordpress\.com|growthzone\.com|chambermaster\.com|example\.com)",
    re.IGNORECASE,
)

PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?1[\s.\-]?)?(?:\(?\d{3}\)?[\s.\-]?)?\d{3}[\s.\-]?\d{4}(?!\d)"
)

STATE_ZIP_RE = re.compile(
    r"\b([A-Za-z][A-Za-z .'\-]{1,35}),?\s+(WV|PA|OH|West Virginia|Pennsylvania|Ohio)\b(?:\s+(\d{5}(?:-\d{4})?))?",
    re.IGNORECASE,
)

STATE_MAP = {
    "west virginia": "WV",
    "wv": "WV",
    "pennsylvania": "PA",
    "pa": "PA",
    "ohio": "OH",
    "oh": "OH",
}

SOCIAL_IGNORE = {
    "share", "sharer", "sharer.php", "dialog", "plugins", "tr", "intent",
    "home", "explore", "p", "reel", "reels", "stories", "watch", "hashtag",
    "search", "login", "signup", "privacy", "terms", "about", "help",
    "embed", "channel_switcher", "shorts", "redirect", "wix", "squarespace",
    "wordpress", "godaddy", "weebly", "shopify", "growthzone", "chambermaster",
}


def validate_phone(raw: str | None, region: str = "US") -> str | None:
    if not raw:
        return None
    cleaned = re.sub(r"[^\d+x()\-.\s]", "", str(raw)).strip()
    if len(re.sub(r"\D", "", cleaned)) < 10:
        return None
    try:
        parsed = phonenumbers.parse(cleaned, region)
        if phonenumbers.is_valid_number(parsed):
            return phonenumbers.format_number(
                parsed, phonenumbers.PhoneNumberFormat.NATIONAL
            )
    except NumberParseException:
        pass
    return None


def unwrap_redirect_url(href: str | None) -> str:
    """Resolve GrowthZone/ChamberMaster/Google redirect wrappers cleanly."""
    if not href:
        return ""
    h = href.strip()
    if not h.startswith(("http://", "https://")):
        return h
    parsed = urlparse(h)
    qs = parse_qs(parsed.query)
    for key in ("url", "u", "q", "target", "dest", "redirect"):
        if key in qs and qs[key]:
            candidate = unquote(qs[key][0]).strip()
            if candidate.startswith(("http://", "https://")):
                return candidate
    # GrowthZone /MemberRedirect?id=... or /Redirect?url=...
    return h


def classify_social_url(href: str) -> tuple[str, str] | None:
    """Return (platform, clean_url) if href is a real business social profile."""
    if not href or not href.startswith(("http://", "https://")):
        return None
    parsed = urlparse(href)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]
    path = parsed.path.strip("/")
    parts = [p for p in path.split("/") if p]
    if not parts:
        return None
    first = parts[0].lower()
    if first in SOCIAL_IGNORE:
        return None

    if "facebook.com" in host or host == "fb.com":
        if first in ("pages", "people", "pg") and len(parts) >= 2:
            return ("facebook", f"https://www.facebook.com/{'/'.join(parts[:3])}")
        if first == "profile.php":
            pid = parse_qs(parsed.query).get("id", [""])[0]
            return ("facebook", f"https://www.facebook.com/profile.php?id={pid}") if pid else None
        return ("facebook", f"https://www.facebook.com/{parts[0]}")

    if "instagram.com" in host:
        if first in ("p", "reel", "tv", "explore", "accounts", "stories"):
            return None
        return ("instagram", f"https://www.instagram.com/{parts[0]}/")

    if "linkedin.com" in host:
        if first in ("company", "in", "school") and len(parts) >= 2:
            return ("linkedin", f"https://www.linkedin.com/{first}/{parts[1]}/")
        return None

    if host in ("twitter.com", "x.com", "mobile.twitter.com"):
        if first in ("i", "intent", "share", "search", "hashtag"):
            return None
        return ("twitter", f"https://x.com/{parts[0]}")

    if "youtube.com" in host:
        if first.startswith("@"):
            return ("youtube", f"https://www.youtube.com/{parts[0]}")
        if first in ("channel", "c", "user") and len(parts) >= 2:
            return ("youtube", f"https://www.youtube.com/{first}/{parts[1]}")
        return None

    if "tiktok.com" in host:
        if first.startswith("@"):
            return ("tiktok", f"https://www.tiktok.com/{parts[0]}")
        return None

    return None


def parse_address_parts(address: str) -> tuple[str, str, str]:
    """Extract (city, state, zip_code) from a US address string."""
    if not address:
        return "", "", ""
    m = STATE_ZIP_RE.search(address)
    if not m:
        return "", "", ""
    raw_city = m.group(1).strip(" ,.-")
    # If city got merged with street text without comma, take last 1-2 words after common street suffix
    street_split = re.split(
        r"\b(?:St|Street|Ave|Avenue|Blvd|Boulevard|Dr|Drive|Rd|Road|Ln|Lane|Way|Ct|Court|Pl|Place|Pike|Hwy|Highway|Rte|Route|Suite|Ste|Unit)\b\.?,?\s*",
        raw_city,
        flags=re.IGNORECASE,
    )
    city = street_split[-1].strip(" ,.-") if len(street_split) > 1 else raw_city
    if len(city) > 35:
        city = " ".join(city.split()[-2:])
    st = STATE_MAP.get(m.group(2).lower(), "")
    zip_code = (m.group(3) or "").strip()
    return city, st, zip_code


def extract_jsonld_items(soup: BeautifulSoup) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for sc in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = sc.string or sc.get_text() or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            cur = stack.pop(0)
            if isinstance(cur, dict):
                if "@graph" in cur and isinstance(cur["@graph"], list):
                    stack.extend(cur["@graph"])
                items.append(cur)
            elif isinstance(cur, list):
                stack.extend(cur)
    return items


def _decode_cfemail(hex_str: str) -> str:
    try:
        key = int(hex_str[:2], 16)
        return "".join(
            chr(int(hex_str[i : i + 2], 16) ^ key)
            for i in range(2, len(hex_str), 2)
        )
    except Exception:
        return ""


def extract_from_html(
    html: str,
    base_url: str = "",
    ignore_email_domains: set[str] | None = None,
) -> dict[str, Any]:
    """Extract emails, phones, socials, JSON-LD metadata, and description from HTML."""
    soup = BeautifulSoup(html, "lxml")
    ld_items = extract_jsonld_items(soup)

    extra_emails: list[str] = []
    extra_phones: list[str] = []
    socials: dict[str, str] = {}
    ld_categories: list[str] = []
    ld_desc = ""

    for obj in ld_items:
        if obj.get("email"):
            extra_emails.append(str(obj["email"]).replace("mailto:", "").strip())
        if obj.get("telephone"):
            extra_phones.append(str(obj["telephone"]))
        if obj.get("description") and not ld_desc:
            ld_desc = str(obj["description"]).strip()
        otype = obj.get("@type")
        if isinstance(otype, str) and otype not in ("WebPage", "WebSite", "BreadcrumbList", "ListItem", "Organization"):
            ld_categories.append(otype)
        same_as = obj.get("sameAs")
        if same_as:
            for u in (same_as if isinstance(same_as, list) else [same_as]):
                res = classify_social_url(str(u))
                if res and res[0] not in socials:
                    socials[res[0]] = res[1]

    # Collect href links and Cloudflare cfemail spans before stripping scripts
    for el in soup.select("[data-cfemail]"):
        decoded = _decode_cfemail(el.get("data-cfemail", ""))
        if "@" in decoded:
            extra_emails.append(decoded.strip())

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("mailto:"):
            extra_emails.append(href[7:].split("?")[0].strip())
        elif href.startswith("tel:"):
            extra_phones.append(unquote(href[4:]))
        else:
            unwrapped = unwrap_redirect_url(href)
            res = classify_social_url(unwrapped)
            if res and res[0] not in socials:
                socials[res[0]] = res[1]

    meta_desc = ""
    md_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)}) or soup.find(
        "meta", attrs={"property": re.compile(r"^og:description$", re.I)}
    )
    if md_tag and md_tag.get("content"):
        meta_desc = str(md_tag["content"]).strip()

    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)

    # Emails
    raw_emails = set(EMAIL_RE.findall(text))
    for m in OBFUSCATED_EMAIL_RE.finditer(text):
        raw_emails.add(f"{m.group(1)}@{m.group(2)}.{m.group(3)}")
    raw_emails.update(extra_emails)

    ignored = {d.lower() for d in (ignore_email_domains or set()) if d}
    emails: list[str] = []
    for e in sorted({x.lower().strip(".,;:") for x in raw_emails if "@" in x}):
        if EMAIL_BLACKLIST.search(e):
            continue
        dom = e.split("@", 1)[1]
        if dom in ignored:
            continue
        emails.append(e)

    # Phones
    phones: list[str] = []
    seen_p: set[str] = set()
    for raw_p in extra_phones + PHONE_RE.findall(text):
        vp = validate_phone(raw_p)
        if vp and vp not in seen_p:
            seen_p.add(vp)
            phones.append(vp)

    return {
        "emails": emails[:6],
        "phones": phones[:6],
        "socials": socials,
        "description": (ld_desc or meta_desc)[:600],
        "ld_categories": ld_categories,
    }


_COUNT_NUM_RE = re.compile(
    r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*([KMB])?",
    re.IGNORECASE,
)


def parse_compact_count(num_str: str, suffix: str | None = None) -> int | None:
    try:
        val = float(num_str.replace(",", ""))
        mult = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}.get((suffix or "").lower(), 1)
        out = int(round(val * mult))
        return out if out >= 0 else None
    except Exception:
        return None


def extract_follower_count_from_html(platform: str, html: str) -> tuple[int | None, str]:
    """
    Extract publicly exposed follower/subscriber count from public HTML metadata
    without bypassing login walls or anti-bot protections.
    Returns (count_or_none, status_string).
    """
    if not html:
        return None, "empty"

    low = html.lower()
    if any(
        marker in low
        for marker in (
            "log in to facebook",
            "you must log in to continue",
            "accounts/login",
            "checkpoint/challenge",
            "authwall",
            "join linkedin",
            "sign in to x",
        )
    ) and "subscriber" not in low:
        return None, "login_wall"

    if platform == "youtube":
        # Public YouTube channel JSON exposes subscriberCountText
        for pat in (
            r'"subscriberCountText"\s*:\s*\{\s*"[^"]+"\s*:\s*"([\d.,]+\s*[KMB]?)\s+subscribers?"',
            r'"subscriberCountText"\s*:\s*\{\s*"runs"\s*:\s*\[\s*\{\s*"text"\s*:\s*"([\d.,]+\s*[KMB]?)\s+subscribers?"',
            r"([\d.,]+\s*[KMB]?)\s+subscribers\b",
        ):
            m = re.search(pat, html, re.IGNORECASE)
            if m:
                nm = _COUNT_NUM_RE.search(m.group(1))
                if nm:
                    cnt = parse_compact_count(nm.group(1), nm.group(2))
                    if cnt is not None:
                        return cnt, "ok"
        return None, "not_exposed"

    soup = BeautifulSoup(html, "lxml")
    meta_blobs: list[str] = []
    for attr in (
        {"property": "og:description"},
        {"name": "description"},
        {"property": "og:title"},
    ):
        tag = soup.find("meta", attrs=attr)
        if tag and tag.get("content"):
            meta_blobs.append(str(tag["content"]))
    blob = " | ".join(meta_blobs)

    if platform == "instagram":
        m = re.search(r"([\d.,]+\s*[KMB]?)\s+Followers?\b", blob, re.IGNORECASE)
        if m:
            nm = _COUNT_NUM_RE.search(m.group(1))
            if nm:
                cnt = parse_compact_count(nm.group(1), nm.group(2))
                if cnt is not None:
                    return cnt, "ok"
        return None, "not_exposed"

    if platform == "facebook":
        for pat in (
            r"([\d.,]+\s*[KMB]?)\s+(?:followers?|people follow this)\b",
            r"([\d.,]+\s*[KMB]?)\s+(?:likes?|people like this)\b",
            r'"follower_count"\s*:\s*(\d+)',
        ):
            m = re.search(pat, blob + "\n" + html[:120000], re.IGNORECASE)
            if m:
                nm = _COUNT_NUM_RE.search(m.group(1))
                if nm:
                    cnt = parse_compact_count(nm.group(1), nm.group(2))
                    if cnt is not None:
                        return cnt, "ok"
        return None, "not_exposed"

    if platform == "tiktok":
        for pat in (
            r'"followerCount"\s*:\s*(\d+)',
            r"([\d.,]+\s*[KMB]?)\s+Followers?\b",
        ):
            m = re.search(pat, html[:200000] + "\n" + blob, re.IGNORECASE)
            if m:
                nm = _COUNT_NUM_RE.search(m.group(1))
                if nm:
                    cnt = parse_compact_count(nm.group(1), nm.group(2))
                    if cnt is not None:
                        return cnt, "ok"
        return None, "not_exposed"

    if platform == "linkedin":
        m = re.search(r"([\d.,]+\s*[KMB]?)\s+followers?\b", blob, re.IGNORECASE)
        if m:
            nm = _COUNT_NUM_RE.search(m.group(1))
            if nm:
                cnt = parse_compact_count(nm.group(1), nm.group(2))
                if cnt is not None:
                    return cnt, "ok"
        return None, "not_exposed"

    if platform == "twitter":
        m = re.search(r"([\d.,]+\s*[KMB]?)\s+Followers?\b", blob, re.IGNORECASE)
        if m:
            nm = _COUNT_NUM_RE.search(m.group(1))
            if nm:
                cnt = parse_compact_count(nm.group(1), nm.group(2))
                if cnt is not None:
                    return cnt, "ok"
        return None, "not_exposed"

    return None, "unsupported"
