"""SQLite database initialization and CRUD helpers for the Observatory backend."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "observatory.db"

PRESET_VIEWPOINTS = [
    {
        "id": "tetulia",
        "name_bn": "তেঁতুলিয়া ডাকবাংলো পিকনিক কর্নার",
        "name_en": "Tetulia Dakbangla Picnic Corner",
        "lat": 26.4892,
        "lon": 88.3478,
        "elev": 85.0,
        "notes": "Most famous Kanchenjunga viewpoint on the Mahananda river bank.",
        "is_preset": True,
    },
    {
        "id": "banglabandha",
        "name_bn": "বাংলাবান্ধা জিরো পয়েন্ট",
        "name_en": "Banglabandha Zero Point",
        "lat": 26.63316,
        "lon": 88.4146,
        "elev": 93.0,
        "notes": "Northernmost border point of Bangladesh; closest clear view to Kanchenjunga (~123 km).",
        "is_preset": True,
    },
    {
        "id": "panchagarh",
        "name_bn": "পঞ্চগড় সদর (করতোয়া ব্রিজ)",
        "name_en": "Panchagarh Sadar (Karatoya Bridge)",
        "lat": 26.3334,
        "lon": 88.5542,
        "elev": 75.0,
        "notes": "Elevated bridge deck overlooking the Karatoya river plain.",
        "is_preset": True,
    },
    {
        "id": "bhajanpur",
        "name_bn": "ভজনপুর (তেঁতুলিয়া)",
        "name_en": "Bhajanpur (Tetulia)",
        "lat": 26.46957,
        "lon": 88.48245,
        "elev": 81.0,
        "notes": "Verified Bangladesh highway viewpoint inside Tetulia Upazila.",
        "is_preset": True,
    },
    {
        "id": "atwari",
        "name_bn": "আটোয়ারী সদর",
        "name_en": "Atwari Sadar",
        "lat": 26.2394,
        "lon": 88.40813,
        "elev": 69.0,
        "notes": "Verified Bangladesh viewpoint inside Atwari Upazila.",
        "is_preset": True,
    },
    {
        "id": "tirnoihat",
        "name_bn": "তিরনইহাট (তেঁতুলিয়া)",
        "name_en": "Tirnoihat (Tetulia)",
        "lat": 26.58494,
        "lon": 88.3932,
        "elev": 88.0,
        "notes": "Open tea-garden horizon north of Tetulia town.",
        "is_preset": True,
    },
]

SEED_SIGHTINGS = [
    {
        "viewpoint_name": "তেঁতুলিয়া ডাকবাংলো (Tetulia Dakbangla)",
        "lat": 26.4892,
        "lon": 88.3478,
        "observer_name": "Arif Rahman",
        "peaks_seen": ["kanchenjunga", "jannu", "kabru"],
        "clarity_rating": 5,
        "lens_mm": 200,
        "notes": "সূর্যোদয়ের ঠিক পর ০৬:০৫ BST সময়ে গোল্ডেন আলপেনগ্লো পরিষ্কার দেখা গেছে।",
        "upvotes": 14,
    },
    {
        "viewpoint_name": "বাংলাবান্ধা জিরো পয়েন্ট (Banglabandha)",
        "lat": 26.6258,
        "lon": 88.4044,
        "observer_name": "Nusrat Jahan",
        "peaks_seen": ["kanchenjunga", "everest", "makalu"],
        "clarity_rating": 4,
        "lens_mm": 300,
        "notes": "শীতল সকালে উত্তর-পশ্চিম দিগন্তে মাকালু ও এভারেস্টের চূড়া ক্ষীণভাবে দৃশ্যমান ছিল।",
        "upvotes": 9,
    },
]


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS custom_viewpoints (
                id TEXT PRIMARY KEY,
                name_bn TEXT NOT NULL,
                name_en TEXT NOT NULL,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                elev REAL NOT NULL,
                notes TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS sightings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                viewpoint_name TEXT NOT NULL,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                observer_name TEXT NOT NULL,
                peaks_seen_json TEXT NOT NULL,
                clarity_rating INTEGER NOT NULL,
                lens_mm INTEGER,
                notes TEXT DEFAULT '',
                upvotes INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS dem_cache (
                grid_key TEXT PRIMARY KEY,
                elev REAL NOT NULL,
                updated_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS api_cache (
                cache_key TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                expires_at INTEGER NOT NULL
            );
            """
        )
        count = conn.execute("SELECT COUNT(*) FROM sightings").fetchone()[0]
        if count == 0:
            for item in SEED_SIGHTINGS:
                conn.execute(
                    """
                    INSERT INTO sightings
                        (viewpoint_name, lat, lon, observer_name, peaks_seen_json, clarity_rating, lens_mm, notes, upvotes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["viewpoint_name"],
                        item["lat"],
                        item["lon"],
                        item["observer_name"],
                        json.dumps(item["peaks_seen"]),
                        item["clarity_rating"],
                        item["lens_mm"],
                        item["notes"],
                        item["upvotes"],
                    ),
                )
        conn.commit()
    finally:
        conn.close()


def list_viewpoints(db_path: Path = DB_PATH) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT id, name_bn, name_en, lat, lon, elev, notes, created_at FROM custom_viewpoints ORDER BY created_at DESC"
        ).fetchall()
        custom = [
            {
                "id": r["id"],
                "name_bn": r["name_bn"],
                "name_en": r["name_en"],
                "lat": r["lat"],
                "lon": r["lon"],
                "elev": r["elev"],
                "notes": r["notes"] or "",
                "is_preset": False,
                "created_at": r["created_at"],
            }
            for r in rows
        ]
        return PRESET_VIEWPOINTS + custom
    finally:
        conn.close()


def create_viewpoint(vp_id: str, data: dict, db_path: Path = DB_PATH) -> dict:
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO custom_viewpoints (id, name_bn, name_en, lat, lon, elev, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (vp_id, data["name_bn"], data["name_en"], data["lat"], data["lon"], data["elev"], data.get("notes", "")),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM custom_viewpoints WHERE id = ?", (vp_id,)).fetchone()
        return {
            "id": row["id"],
            "name_bn": row["name_bn"],
            "name_en": row["name_en"],
            "lat": row["lat"],
            "lon": row["lon"],
            "elev": row["elev"],
            "notes": row["notes"] or "",
            "is_preset": False,
            "created_at": row["created_at"],
        }
    finally:
        conn.close()


def delete_viewpoint(vp_id: str, db_path: Path = DB_PATH) -> bool:
    conn = get_connection(db_path)
    try:
        cur = conn.execute("DELETE FROM custom_viewpoints WHERE id = ?", (vp_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def list_sightings(limit: int = 30, db_path: Path = DB_PATH) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM sightings ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_row_to_sighting(r) for r in rows]
    finally:
        conn.close()


def create_sighting(data: dict, db_path: Path = DB_PATH) -> dict:
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO sightings
                (viewpoint_name, lat, lon, observer_name, peaks_seen_json, clarity_rating, lens_mm, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["viewpoint_name"],
                data["lat"],
                data["lon"],
                data["observer_name"],
                json.dumps(data.get("peaks_seen", [])),
                data["clarity_rating"],
                data.get("lens_mm"),
                data.get("notes", ""),
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM sightings WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_sighting(row)
    finally:
        conn.close()


def upvote_sighting(sighting_id: int, db_path: Path = DB_PATH) -> Optional[dict]:
    conn = get_connection(db_path)
    try:
        cur = conn.execute("UPDATE sightings SET upvotes = upvotes + 1 WHERE id = ?", (sighting_id,))
        conn.commit()
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM sightings WHERE id = ?", (sighting_id,)).fetchone()
        return _row_to_sighting(row)
    finally:
        conn.close()


def _row_to_sighting(r: sqlite3.Row) -> dict:
    return {
        "id": r["id"],
        "viewpoint_name": r["viewpoint_name"],
        "lat": r["lat"],
        "lon": r["lon"],
        "observer_name": r["observer_name"],
        "peaks_seen": json.loads(r["peaks_seen_json"]),
        "clarity_rating": r["clarity_rating"],
        "lens_mm": r["lens_mm"],
        "notes": r["notes"] or "",
        "upvotes": r["upvotes"],
        "created_at": r["created_at"],
    }


def get_dem_cached(grid_keys: list[str], db_path: Path = DB_PATH) -> dict[str, float]:
    if not grid_keys:
        return {}
    conn = get_connection(db_path)
    try:
        placeholders = ",".join("?" for _ in grid_keys)
        rows = conn.execute(
            f"SELECT grid_key, elev FROM dem_cache WHERE grid_key IN ({placeholders})",
            grid_keys,
        ).fetchall()
        return {r["grid_key"]: float(r["elev"]) for r in rows}
    finally:
        conn.close()


def put_dem_cached(items: dict[str, float], db_path: Path = DB_PATH) -> None:
    if not items:
        return
    now = int(time.time())
    conn = get_connection(db_path)
    try:
        conn.executemany(
            "INSERT OR REPLACE INTO dem_cache (grid_key, elev, updated_at) VALUES (?, ?, ?)",
            [(k, float(v), now) for k, v in items.items()],
        )
        conn.commit()
    finally:
        conn.close()


def get_api_cache(cache_key: str, db_path: Path = DB_PATH) -> Optional[Any]:
    now = int(time.time())
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT payload_json, expires_at FROM api_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if not row or row["expires_at"] < now:
            return None
        return json.loads(row["payload_json"])
    finally:
        conn.close()


def put_api_cache(cache_key: str, payload: Any, ttl_seconds: int, db_path: Path = DB_PATH) -> None:
    expires_at = int(time.time()) + ttl_seconds
    conn = get_connection(db_path)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO api_cache (cache_key, payload_json, expires_at) VALUES (?, ?, ?)",
            (cache_key, json.dumps(payload), expires_at),
        )
        conn.commit()
    finally:
        conn.close()
