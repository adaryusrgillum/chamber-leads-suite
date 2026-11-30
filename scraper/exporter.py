"""Export scraped WV/PA/OH Chamber leads to CSV, XLSX, JSON, and compact Android SQLite DB."""

from __future__ import annotations

import csv
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .db import DEFAULT_DB_PATH, get_connection, utc_now

EXPORT_COLUMNS = [
    ("business_name", "Business Name"),
    ("niche", "Niche"),
    ("raw_categories", "Raw Categories"),
    ("state", "State"),
    ("city", "City"),
    ("county", "County"),
    ("address", "Address"),
    ("zip_code", "ZIP"),
    ("phone", "Phone"),
    ("email", "Email"),
    ("website", "Website"),
    ("facebook_url", "Facebook URL"),
    ("facebook_followers", "Facebook Followers"),
    ("instagram_url", "Instagram URL"),
    ("instagram_followers", "Instagram Followers"),
    ("linkedin_url", "LinkedIn URL"),
    ("linkedin_followers", "LinkedIn Followers"),
    ("x_url", "X URL"),
    ("x_followers", "X Followers"),
    ("youtube_url", "YouTube URL"),
    ("youtube_followers", "YouTube Followers"),
    ("tiktok_url", "TikTok URL"),
    ("tiktok_followers", "TikTok Followers"),
    ("total_social_followers", "Total Social Followers"),
    ("chamber_name", "Chamber Name"),
    ("chamber_url", "Chamber URL"),
    ("profile_url", "Chamber Profile URL"),
    ("platform", "Platform"),
    ("completeness_score", "Completeness Score"),
    ("description", "Description"),
]


def export_all(
    db_path: Path | str = DEFAULT_DB_PATH,
    export_dir: Path | str | None = None,
) -> dict[str, Any]:
    db_file = Path(db_path)
    out_dir = Path(export_dir) if export_dir else db_file.parent / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)

    conn = get_connection(db_file)
    rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT * FROM businesses
            ORDER BY state ASC, completeness_score DESC, total_social_followers DESC, business_name ASC
            """
        ).fetchall()
    ]
    chambers = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM chambers ORDER BY state ASC, member_count DESC, name ASC"
        ).fetchall()
    ]
    conn.close()

    # 1. CSV (UTF-8 BOM for clean Excel open)
    csv_path = out_dir / "wv_pa_oh_chamber_leads.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([label for _, label in EXPORT_COLUMNS])
        for row in rows:
            writer.writerow([row.get(col) if row.get(col) is not None else "" for col, _ in EXPORT_COLUMNS])

    # 2. JSON
    state_counts = Counter(r["state"] for r in rows)
    niche_counts = Counter(r["niche"] for r in rows)
    with_phone = sum(1 for r in rows if r.get("phone"))
    with_email = sum(1 for r in rows if r.get("email"))
    with_web = sum(1 for r in rows if r.get("website"))
    with_social = sum(
        1
        for r in rows
        if any(
            r.get(k)
            for k in ("facebook_url", "instagram_url", "linkedin_url", "x_url", "youtube_url", "tiktok_url")
        )
    )
    with_followers = sum(1 for r in rows if (r.get("total_social_followers") or 0) > 0)

    summary = {
        "generated_at": utc_now(),
        "total_businesses": len(rows),
        "by_state": dict(state_counts),
        "chambers_discovered": len(chambers),
        "chambers_with_leads": sum(1 for c in chambers if (c.get("member_count") or 0) > 0),
        "with_phone": with_phone,
        "with_email": with_email,
        "with_website": with_web,
        "with_social_urls": with_social,
        "with_follower_counts": with_followers,
        "top_niches": dict(niche_counts.most_common(20)),
    }

    json_path = out_dir / "wv_pa_oh_chamber_leads.json"
    with json_path.open("w", encoding="utf-8") as fh:
        json.dump(
            {
                "summary": summary,
                "chambers": chambers,
                "businesses": rows,
            },
            fh,
            ensure_ascii=False,
            indent=2,
        )

    # 3. Styled Excel Workbook (.xlsx)
    xlsx_path = out_dir / "wv_pa_oh_chamber_leads.xlsx"
    wb = Workbook()
    ws_sum = wb.active
    ws_sum.title = "Summary"
    hdr_fill = PatternFill("solid", fgColor="1E3A5F")
    hdr_font = Font(color="FFFFFF", bold=True)

    ws_sum.append(["Metric", "Value"])
    for cell in ws_sum[1]:
        cell.fill = hdr_fill
        cell.font = hdr_font

    for k, v in [
        ("Generated At (UTC)", summary["generated_at"]),
        ("Total Unique Businesses", summary["total_businesses"]),
        ("WV Businesses", state_counts.get("WV", 0)),
        ("PA Businesses", state_counts.get("PA", 0)),
        ("OH Businesses", state_counts.get("OH", 0)),
        ("Chambers Discovered", summary["chambers_discovered"]),
        ("Chambers Yielding Leads", summary["chambers_with_leads"]),
        ("Businesses with Phone", with_phone),
        ("Businesses with Email", with_email),
        ("Businesses with Website", with_web),
        ("Businesses with Social URLs", with_social),
        ("Businesses with Follower Counts", with_followers),
    ]:
        ws_sum.append([k, v])

    ws_sum.append([])
    ws_sum.append(["Top Niches", "Count"])
    for cell in ws_sum[ws_sum.max_row]:
        cell.fill = hdr_fill
        cell.font = hdr_font
    for niche, cnt in niche_counts.most_common(25):
        ws_sum.append([niche, cnt])
    ws_sum.column_dimensions["A"].width = 36
    ws_sum.column_dimensions["B"].width = 24

    ws_leads = wb.create_sheet("All Leads")
    ws_leads.append([label for _, label in EXPORT_COLUMNS])
    for cell in ws_leads[1]:
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="left", vertical="center")
    ws_leads.freeze_panes = "A2"

    for row in rows:
        ws_leads.append([row.get(col) if row.get(col) is not None else "" for col, _ in EXPORT_COLUMNS])

    for idx, (_, label) in enumerate(EXPORT_COLUMNS, 1):
        col_letter = get_column_letter(idx)
        ws_leads.column_dimensions[col_letter].width = max(14, min(42, len(label) + 12))

    ws_chambers = wb.create_sheet("Chambers")
    ch_cols = ["state", "county", "city", "name", "url", "directory_url", "platform", "status", "member_count", "source", "error"]
    ws_chambers.append([c.replace("_", " ").title() for c in ch_cols])
    for cell in ws_chambers[1]:
        cell.fill = hdr_fill
        cell.font = hdr_font
    ws_chambers.freeze_panes = "A2"
    for ch in chambers:
        ws_chambers.append([ch.get(c, "") for c in ch_cols])
    for idx in range(1, len(ch_cols) + 1):
        ws_chambers.column_dimensions[get_column_letter(idx)].width = 26

    wb.save(xlsx_path)

    # 4. Compact SQLite database for bundling inside the Android APK assets
    mobile_db_path = out_dir / "chamber_leads_mobile.db"
    if mobile_db_path.exists():
        mobile_db_path.unlink()
    mconn = sqlite3.connect(str(mobile_db_path))
    mconn.executescript(
        """
        CREATE TABLE leads (
            id INTEGER PRIMARY KEY,
            business_name TEXT NOT NULL,
            state TEXT NOT NULL,
            county TEXT NOT NULL,
            city TEXT NOT NULL,
            address TEXT NOT NULL,
            zip_code TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT NOT NULL,
            website TEXT NOT NULL,
            niche TEXT NOT NULL,
            raw_categories TEXT NOT NULL,
            description TEXT NOT NULL,
            chamber_name TEXT NOT NULL,
            chamber_url TEXT NOT NULL,
            profile_url TEXT NOT NULL,
            facebook_url TEXT NOT NULL,
            facebook_followers INTEGER,
            instagram_url TEXT NOT NULL,
            instagram_followers INTEGER,
            linkedin_url TEXT NOT NULL,
            linkedin_followers INTEGER,
            x_url TEXT NOT NULL,
            x_followers INTEGER,
            youtube_url TEXT NOT NULL,
            youtube_followers INTEGER,
            tiktok_url TEXT NOT NULL,
            tiktok_followers INTEGER,
            total_social_followers INTEGER NOT NULL,
            completeness_score INTEGER NOT NULL
        );
        CREATE INDEX idx_leads_state ON leads(state);
        CREATE INDEX idx_leads_niche ON leads(niche);
        CREATE INDEX idx_leads_city ON leads(city);
        CREATE INDEX idx_leads_score ON leads(completeness_score DESC, total_social_followers DESC);
        """
    )
    mconn.executemany(
        """
        INSERT INTO leads VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
        """,
        [
            (
                r["id"],
                r["business_name"] or "",
                r["state"] or "",
                r["county"] or "",
                r["city"] or "",
                r["address"] or "",
                r["zip_code"] or "",
                r["phone"] or "",
                r["email"] or "",
                r["website"] or "",
                r["niche"] or "General Business",
                r["raw_categories"] or "",
                r["description"] or "",
                r["chamber_name"] or "",
                r["chamber_url"] or "",
                r["profile_url"] or "",
                r["facebook_url"] or "",
                r["facebook_followers"],
                r["instagram_url"] or "",
                r["instagram_followers"],
                r["linkedin_url"] or "",
                r["linkedin_followers"],
                r["x_url"] or "",
                r["x_followers"],
                r["youtube_url"] or "",
                r["youtube_followers"],
                r["tiktok_url"] or "",
                r["tiktok_followers"],
                int(r["total_social_followers"] or 0),
                int(r["completeness_score"] or 0),
            )
            for r in rows
        ],
    )
    mconn.commit()
    mconn.execute("VACUUM;")
    mconn.close()

    return {
        "summary": summary,
        "csv": str(csv_path),
        "xlsx": str(xlsx_path),
        "json": str(json_path),
        "mobile_db": str(mobile_db_path),
    }
