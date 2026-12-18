"""Geospatial boundary & Point-in-Polygon helpers for Panchagarh District, Bangladesh."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@lru_cache(maxsize=1)
def load_district_geojson() -> dict:
    path = DATA_DIR / "panchagarh_district.geojson"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_upazilas_geojson() -> dict:
    path = DATA_DIR / "panchagarh_upazilas.geojson"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_local_places() -> list[dict]:
    path = DATA_DIR / "panchagarh_places.json"
    return json.loads(path.read_text(encoding="utf-8"))


def point_in_polygon(lon: float, lat: float, ring: list[list[float]]) -> bool:
    """Ray-casting Point-in-Polygon check against [lon, lat] GeoJSON ring."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-15) + xi
        ):
            inside = not inside
        j = i
    return inside


def check_point_in_panchagarh(lat: float, lon: float) -> dict:
    """Verify whether (lat, lon) lies strictly inside Panchagarh District (Bangladesh)."""
    dist_gj = load_district_geojson()
    dist_ring = dist_gj["features"][0]["geometry"]["coordinates"][0]
    inside_district = point_in_polygon(lon, lat, dist_ring)

    upazila_bn = None
    upazila_en = None
    if inside_district:
        upz_gj = load_upazilas_geojson()
        for feat in upz_gj["features"]:
            ring = feat["geometry"]["coordinates"][0]
            if point_in_polygon(lon, lat, ring):
                upazila_bn = feat["properties"]["name_bn"]
                upazila_en = feat["properties"]["name_en"]
                break

    return {
        "lat": round(lat, 5),
        "lon": round(lon, 5),
        "inside_panchagarh": inside_district,
        "country": "Bangladesh" if inside_district else "Outside Panchagarh (India / Neighboring District)",
        "upazila_bn": upazila_bn,
        "upazila_en": upazila_en,
    }
