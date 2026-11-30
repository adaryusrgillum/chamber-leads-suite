"""Discover and catalog Chamber of Commerce websites across WV, PA, and OH."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from .db import DEFAULT_DB_PATH, extract_domain, init_db, normalize_url, upsert_chamber
from .extractors import parse_address_parts

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

EXISTING_WV_CHAMBERS_JSON = Path(
    r"C:\Users\adary\.gemini\antigravity\scratch\lead-gen-scraper\scripts\wv-chambers.json"
)

SKIP_CHAMBER_DOMAINS = {
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "uschamber.com",
    "maps.google.com",
    "google.com",
    "joinsoca.com",
    "noacc.org",
    "pachamber.org",
    "wvchamber.com",
    "ohiochamber.com",
}

USCHAMBER_STATES = {
    "WV": "https://www.uschamber.com/co/chambers/west-virginia",
    "PA": "https://www.uschamber.com/co/chambers/pennsylvania",
    "OH": "https://www.uschamber.com/co/chambers/ohio",
}

# Seed extra known major regional PA / OH / WV chambers that might not appear in US Chamber finder
EXTRA_SEEDS: list[dict[str, str]] = [
    {"state": "PA", "city": "Philadelphia", "name": "Chamber of Commerce for Greater Philadelphia", "url": "https://chamberphl.com"},
    {"state": "PA", "city": "Allentown", "name": "Greater Lehigh Valley Chamber of Commerce", "url": "https://www.lehighvalleychamber.org"},
    {"state": "PA", "city": "Pittsburgh", "name": "Greater Pittsburgh Chamber of Commerce", "url": "https://www.alleghenyconference.org"},
    {"state": "PA", "city": "Harrisburg", "name": "Harrisburg Regional Chamber", "url": "https://www.harrisburgregionalchamber.org"},
    {"state": "PA", "city": "Reading", "name": "Greater Reading Chamber Alliance", "url": "https://www.greaterreading.org"},
    {"state": "PA", "city": "Erie", "name": "Erie Regional Chamber and Growth Partnership", "url": "https://www.eriepa.com"},
    {"state": "PA", "city": "Scranton", "name": "Greater Scranton Chamber of Commerce", "url": "https://www.scrantonchamber.com"},
    {"state": "PA", "city": "Wilkes-Barre", "name": "Greater Wyoming Valley Chamber of Commerce", "url": "https://www.wyomingvalleychamber.org"},
    {"state": "PA", "city": "Lancaster", "name": "Lancaster Chamber", "url": "https://www.lancasterchamber.com"},
    {"state": "PA", "city": "York", "name": "York County Economic Alliance", "url": "https://www.yceapa.org"},
    {"state": "PA", "city": "State College", "name": "Chamber of Business & Industry of Centre County", "url": "https://www.cbicc.org"},
    {"state": "PA", "city": "Lewisburg", "name": "Central PA Chamber of Commerce", "url": "https://www.centralpachamber.com"},
    {"state": "PA", "city": "Williamsport", "name": "Williamsport/Lycoming Chamber of Commerce", "url": "https://www.williamsport.org"},
    {"state": "PA", "city": "West Chester", "name": "Greater West Chester Chamber of Commerce", "url": "https://www.greaterwestchester.com"},
    {"state": "PA", "city": "King of Prussia", "name": "Main Line Chamber of Commerce", "url": "https://www.mlcc.org"},
    {"state": "PA", "city": "Doylestown", "name": "Central Bucks Chamber of Commerce", "url": "https://www.centralbuckschamber.com"},
    {"state": "PA", "city": "Bensalem", "name": "Lower Bucks County Chamber of Commerce", "url": "https://www.lbccc.org"},
    {"state": "PA", "city": "Butler", "name": "Butler County Chamber of Commerce", "url": "https://www.butlercountychamber.com"},
    {"state": "PA", "city": "Washington", "name": "Washington County Chamber of Commerce", "url": "https://www.washcochamber.com"},
    {"state": "PA", "city": "Greensburg", "name": "Westmoreland County Chamber of Commerce", "url": "https://www.westmorelandchamber.com"},
    {"state": "PA", "city": "Johnstown", "name": "Greater Johnstown/Cambria County Chamber", "url": "https://www.cambriachamber.com"},
    {"state": "PA", "city": "Meadville", "name": "Meadville-Western Crawford County Chamber", "url": "https://www.meadvillechamber.com"},
    {"state": "PA", "city": "New Castle", "name": "Lawrence County Chamber of Commerce", "url": "https://www.lawrencecounty.com"},
    {"state": "PA", "city": "Beaver", "name": "Beaver County Chamber of Commerce", "url": "https://www.bcchamber.com"},
    {"state": "PA", "city": "Indiana", "name": "Indiana County Chamber of Commerce", "url": "https://www.indianacountychamber.com"},
    {"state": "PA", "city": "DuBois", "name": "Greater DuBois Chamber of Commerce", "url": "https://www.duboispachamber.com"},
    {"state": "PA", "city": "Chambersburg", "name": "Greater Chambersburg Chamber of Commerce", "url": "https://www.chambersburg.org"},
    {"state": "PA", "city": "Gettysburg", "name": "Adams County Chamber of Commerce", "url": "https://www.gettysburg-chamber.org"},
    {"state": "PA", "city": "Pottsville", "name": "Schuylkill Chamber of Commerce", "url": "https://www.schuylkillchamber.com"},
    {"state": "PA", "city": "Altoona", "name": "Blair County Chamber of Commerce", "url": "https://www.blairchamber.com"},
    {"state": "OH", "city": "Columbus", "name": "Columbus Chamber of Commerce", "url": "https://columbus.org"},
    {"state": "OH", "city": "Cleveland", "name": "Greater Cleveland Partnership", "url": "https://www.greaterclevelandpartnership.com"},
    {"state": "OH", "city": "Cincinnati", "name": "Cincinnati USA Regional Chamber", "url": "https://www.cincinnatichamber.com"},
    {"state": "OH", "city": "Toledo", "name": "Toledo Regional Chamber of Commerce", "url": "https://www.toledochamber.com"},
    {"state": "OH", "city": "Akron", "name": "Greater Akron Chamber", "url": "https://www.greaterakronchamber.org"},
    {"state": "OH", "city": "Dayton", "name": "Dayton Area Chamber of Commerce", "url": "https://daytonchamber.org"},
    {"state": "OH", "city": "Youngstown", "name": "Youngstown/Warren Regional Chamber", "url": "https://www.regionalchamber.com"},
    {"state": "OH", "city": "Canton", "name": "Canton Regional Chamber of Commerce", "url": "https://www.cantonchamber.org"},
    {"state": "OH", "city": "Lorain", "name": "Lorain County Chamber of Commerce", "url": "https://www.loraincountychamber.com"},
    {"state": "OH", "city": "Mentor", "name": "Eastern Lake County Chamber of Commerce", "url": "https://www.easternlakecountychamber.org"},
    {"state": "OH", "city": "Medina", "name": "Greater Medina Chamber of Commerce", "url": "https://www.medinaohchamber.com"},
    {"state": "OH", "city": "Sandusky", "name": "Greater Sandusky Partnership", "url": "https://www.greatersandusky.com"},
    {"state": "OH", "city": "Mansfield", "name": "Richland Area Chamber & Economic Development", "url": "https://www.richlandareachamber.com"},
    {"state": "OH", "city": "Wooster", "name": "Wooster Area Chamber of Commerce", "url": "https://www.woosterchamber.com"},
    {"state": "OH", "city": "Findlay", "name": "Findlay-Hancock County Chamber of Commerce", "url": "https://www.findlayhancockchamber.com"},
    {"state": "OH", "city": "Bowling Green", "name": "Bowling Green Chamber of Commerce", "url": "https://www.bgchamber.net"},
    {"state": "OH", "city": "Ashtabula", "name": "Growth Partnership for Ashtabula County", "url": "https://www.ashtabulagrowth.com"},
    {"state": "OH", "city": "Newark", "name": "Licking County Chamber of Commerce", "url": "https://www.lickingcountychamber.com"},
    {"state": "OH", "city": "Zanesville", "name": "Zanesville-Muskingum County Chamber", "url": "https://www.zmchamber.com"},
    {"state": "OH", "city": "Steubenville", "name": "Jefferson County Chamber of Commerce", "url": "https://www.jeffersoncountychamber.com"},
    {"state": "OH", "city": "New Philadelphia", "name": "Tuscarawas County Chamber of Commerce", "url": "https://www.tuschamber.com"},
    {"state": "OH", "city": "St. Clairsville", "name": "St. Clairsville Area Chamber of Commerce", "url": "https://www.stcchamber.com"},
    {"state": "OH", "city": "Painesville", "name": "Painesville Area Chamber of Commerce", "url": "https://www.painesvilleareachamber.org"},
]


def _is_valid_chamber_url(url: str) -> bool:
    u = normalize_url(url)
    if not u or not u.startswith(("http://", "https://")):
        return False
    dom = extract_domain(u)
    if not dom or "." not in dom:
        return False
    if any(dom == b or dom.endswith("." + b) for b in SKIP_CHAMBER_DOMAINS):
        return False
    if "sites.google.com" in dom or "https://" in u[8:]:
        return False
    return True


def _parse_uschamber_state(state: str, html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    found: list[dict[str, Any]] = []
    seen_dom: set[str] = set()

    for det in soup.select('[data-cy="chamber-details"]'):
        card = det.parent
        if not card:
            continue
        web_a = None
        for a in det.select("a[href]"):
            href = a.get("href", "").strip()
            if href.startswith("http") and "maps.google" not in href.lower():
                web_a = a
                break
        if not web_a:
            continue
        url = normalize_url(web_a["href"])
        if not _is_valid_chamber_url(url):
            continue
        dom = extract_domain(url)
        if dom in seen_dom:
            continue
        seen_dom.add(dom)

        # Card header holds chamber name and city/state
        lines = [
            re.sub(r"\s+", " ", s).strip()
            for s in card.stripped_strings
            if s.strip()
        ]
        name = ""
        for ln in lines:
            if ln in ("U.S. Chamber Member", "Address", "Website"):
                continue
            name = ln
            break
        if not name:
            name = dom

        addr_a = det.select_one("a[href*='maps.google']")
        addr = re.sub(r"\s+", " ", addr_a.get_text(" ", strip=True)).strip() if addr_a else ""
        city, parsed_st, _ = parse_address_parts(addr)
        if parsed_st and parsed_st != state:
            continue

        found.append(
            {
                "state": state,
                "city": city,
                "name": name,
                "url": url,
                "source": "uschamber",
            }
        )
    return found


def _parse_joinsoca_oh(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    found: list[dict[str, Any]] = []
    seen_dom: set[str] = set()

    for ul in soup.select("div.order-product.results ul.order-list, ul.order-list"):
        link = ul.select_one("a[href^='http']")
        if not link:
            continue
        raw_href = link.get("href", "").strip()
        if not _is_valid_chamber_url(raw_href):
            continue
        url = normalize_url(raw_href)
        dom = extract_domain(url)
        if dom in seen_dom:
            continue
        seen_dom.add(dom)

        text = re.sub(r"\s+", " ", ul.get_text(" | ", strip=True))
        parts = [p.strip() for p in text.split("|") if p.strip()]
        name = parts[0] if parts else dom
        phone = ""
        city = ""
        for idx, part in enumerate(parts):
            if part.upper() == "PHONE" and idx + 1 < len(parts):
                phone = parts[idx + 1]
            if part.upper() == "ADDRESS":
                addr_chunk = " ".join(parts[idx + 1:])
                # Often ends with CITY | ZIP
                if len(parts) >= idx + 3:
                    cand_city = parts[-2] if re.match(r"^\d{5}", parts[-1]) else parts[-1]
                    if not re.search(r"\d", cand_city) and len(cand_city) < 30:
                        city = cand_city.title()
                break

        found.append(
            {
                "state": "OH",
                "city": city,
                "name": name,
                "url": url,
                "phone": phone,
                "source": "joinsoca",
            }
        )
    return found


def _parse_noacc(client: httpx.Client) -> list[dict[str, Any]]:
    """Inspect NOACC member directory for embedded chamber JSON or iframe."""
    found: list[dict[str, Any]] = []
    try:
        r = client.get("https://noacc.org/member-directory/", timeout=15)
        if r.status_code != 200:
            return []
        soup = BeautifulSoup(r.text, "lxml")
        for ifr in soup.find_all("iframe", src=True):
            src = ifr["src"]
            if "http" in src:
                try:
                    r2 = client.get(src, timeout=15)
                    if r2.status_code == 200:
                        s2 = BeautifulSoup(r2.text, "lxml")
                        for a in s2.find_all("a", href=True):
                            u = a["href"].strip()
                            if _is_valid_chamber_url(u) and "chamberedge" not in u:
                                found.append(
                                    {
                                        "state": "OH",
                                        "name": a.get_text(" ", strip=True) or extract_domain(u),
                                        "url": normalize_url(u),
                                        "source": "noacc",
                                    }
                                )
                except Exception:
                    pass
    except Exception:
        pass
    return found


def discover_all_chambers(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, int]:
    conn = init_db(db_path)

    # 1. Existing local WV chambers list
    if EXISTING_WV_CHAMBERS_JSON.exists():
        try:
            wv_items = json.loads(EXISTING_WV_CHAMBERS_JSON.read_text(encoding="utf-8"))
            for item in wv_items:
                u = item.get("url", "")
                if _is_valid_chamber_url(u):
                    upsert_chamber(
                        conn,
                        {
                            "state": "WV",
                            "county": item.get("county", ""),
                            "name": item.get("name", ""),
                            "url": u,
                            "source": "wv-chambers.json",
                        },
                    )
        except Exception as e:
            print("Warning loading wv-chambers.json:", e)

    # 2. Extra curated regional seeds
    for seed in EXTRA_SEEDS:
        if _is_valid_chamber_url(seed["url"]):
            upsert_chamber(conn, {**seed, "source": "regional-seed"})

    # 3. Live directory discovery from US Chamber, SOCA, NOACC
    with httpx.Client(follow_redirects=True, timeout=25, headers=HEADERS) as client:
        for st, url in USCHAMBER_STATES.items():
            try:
                r = client.get(url)
                if r.status_code == 200:
                    items = _parse_uschamber_state(st, r.text)
                    print(f"uschamber {st}: parsed {len(items)} chambers")
                    for ch in items:
                        upsert_chamber(conn, ch)
            except Exception as e:
                print(f"uschamber {st} failed:", e)

        try:
            r_soca = client.get("https://www.joinsoca.com/chamber-directory")
            if r_soca.status_code == 200:
                soca_items = _parse_joinsoca_oh(r_soca.text)
                print(f"joinsoca OH: parsed {len(soca_items)} chambers")
                for ch in soca_items:
                    upsert_chamber(conn, ch)
        except Exception as e:
            print("joinsoca failed:", e)

        noacc_items = _parse_noacc(client)
        if noacc_items:
            print(f"noacc OH: parsed {len(noacc_items)} chambers")
            for ch in noacc_items:
                upsert_chamber(conn, ch)

    conn.commit()
    counts = {}
    for row in conn.execute(
        "SELECT state, COUNT(*) AS cnt FROM chambers GROUP BY state ORDER BY state"
    ).fetchall():
        counts[row["state"]] = row["cnt"]
    conn.close()
    return counts


if __name__ == "__main__":
    summary = discover_all_chambers()
    print("Discovered unique chambers by state:", summary, "total:", sum(summary.values()))
