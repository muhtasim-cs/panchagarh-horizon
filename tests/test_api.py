"""Automated tests for physics engine, SQLite persistence, and FastAPI endpoints."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, geo, services
from backend.main import app
from backend.physics import (
    PEAKS,
    analyze_peak_los,
    compute_solar_astronomy,
    estimate_refraction_k,
    haversine_and_azimuth,
)


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch):
    test_db = tmp_path / "test_observatory.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db.init_db(test_db)
    return test_db


def test_haversine_tetulia_to_kanchenjunga():
    dist_m, az = haversine_and_azimuth(26.4892, 88.3478, 27.7025, 88.1475)
    dist_km = dist_m / 1000.0
    assert 134.0 <= dist_km <= 138.0
    assert 350.0 <= az <= 355.0  # NNW direction


def test_refraction_k_increases_in_cold_morning():
    k_warm = estimate_refraction_k(32.0, 1005.0)
    k_cold = estimate_refraction_k(8.0, 1018.0)
    assert k_cold > k_warm
    assert 0.07 <= k_warm <= 0.28
    assert 0.07 <= k_cold <= 0.28


def test_los_terrain_obstruction_detection():
    kan = PEAKS[0]
    # Clear plain terrain rising gently toward summit
    clear_elevs = [85.0] * 10 + [8586.0]
    res_clear = analyze_peak_los(
        26.4892, 88.3478, 85.0, kan, 0.13, clear_elevs, "dem-cache", 10, 50, 0.15
    )
    assert res_clear["is_above_horizon"] is True
    assert res_clear["is_terrain_clear"] is True
    assert res_clear["is_visible"] is True
    assert res_clear["visibility_probability"] > 60

    # Inject a 6,500m blocking ridge halfway along the ray
    blocked_elevs = [85.0, 200.0, 6500.0, 1200.0, 8586.0]
    res_blocked = analyze_peak_los(
        26.4892, 88.3478, 85.0, kan, 0.13, blocked_elevs, "dem-cache", 10, 50, 0.15
    )
    assert res_blocked["is_terrain_clear"] is False
    assert res_blocked["is_visible"] is False
    assert res_blocked["blocking_dist_km"] is not None
    assert res_blocked["visibility_probability"] == 0


def test_solar_astronomy_bst():
    dt = datetime(2026, 11, 15, 6, 30, tzinfo=timezone(timedelta(hours=6)))
    astro = compute_solar_astronomy(26.4892, 88.3478, dt)
    assert "sunrise_bst" in astro
    assert "alpenglow_morning_bst" in astro
    assert 95.0 <= astro["sunrise_azimuth_deg"] <= 125.0


def test_api_endpoints_crud_and_los(temp_db, monkeypatch):
    async def mock_ground_elev(lat: float, lon: float, db_path=temp_db):
        return 85.0, "dem-cache"

    async def mock_ray_profile(obs_lat: float, obs_lon: float, peak: dict, steps: int = 36, db_path=temp_db):
        elevs = [85.0] * steps + [peak["elev"]]
        return elevs, "dem-cache"

    monkeypatch.setattr(services, "get_observer_ground_elevation", mock_ground_elev)
    monkeypatch.setattr(services, "get_ray_terrain_profile", mock_ray_profile)

    with TestClient(app) as client:
        # Home HTML & health
        r_home = client.get("/")
        assert r_home.status_code == 200
        assert "Panchagarh" in r_home.text

        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json()["peaks_count"] == 8

        # Viewpoints CRUD
        r_vp_list = client.get("/api/viewpoints")
        assert r_vp_list.status_code == 200
        initial_len = len(r_vp_list.json())
        assert initial_len >= 5

        r_vp_create = client.post(
            "/api/viewpoints",
            json={
                "name_bn": "টেস্ট ভিউপয়েন্ট",
                "name_en": "Test Rooftop",
                "lat": 26.50,
                "lon": 88.35,
                "notes": "Test note",
            },
        )
        assert r_vp_create.status_code == 201
        created_vp = r_vp_create.json()
        assert created_vp["id"].startswith("custom-")
        assert created_vp["elev"] == 85.0

        # Cannot delete preset
        r_del_preset = client.delete("/api/viewpoints/tetulia")
        assert r_del_preset.status_code == 400

        # Delete custom
        r_del_custom = client.delete(f"/api/viewpoints/{created_vp['id']}")
        assert r_del_custom.status_code == 200

        # LOS Analyze
        r_los = client.post(
            "/api/los/analyze",
            json={"lat": 26.4892, "lon": 88.3478, "tower_offset_m": 10, "k": 0.13, "samples": 16},
        )
        assert r_los.status_code == 200
        los_data = r_los.json()
        assert len(los_data["peaks"]) == 8
        kan_res = next(p for p in los_data["peaks"] if p["peak"]["id"] == "kanchenjunga")
        assert len(kan_res["profile"]) == 17
        assert kan_res["is_visible"] is True

        # Sightings & Upvotes
        r_sight_post = client.post(
            "/api/sightings",
            json={
                "viewpoint_name": "Tetulia Dakbangla",
                "lat": 26.4892,
                "lon": 88.3478,
                "observer_name": "Tester",
                "peaks_seen": ["kanchenjunga"],
                "clarity_rating": 5,
                "lens_mm": 200,
                "notes": "Great morning view!",
            },
        )
        assert r_sight_post.status_code == 201
        sight_id = r_sight_post.json()["id"]

        r_upvote = client.post(f"/api/sightings/{sight_id}/upvote")
        assert r_upvote.status_code == 200
        assert r_upvote.json()["upvotes"] == 1

        # Markdown Report Export
        r_report = client.post("/api/export/report", json={"lat": 26.4892, "lon": 88.3478})
        assert r_report.status_code == 200
        assert "Mount Kanchenjunga" in r_report.text

        # Panchagarh Boundary & Local Places Guard
        r_pg = client.get("/api/panchagarh/boundary")
        assert r_pg.status_code == 200
        pg_data = r_pg.json()
        assert len(pg_data["upazilas"]["features"]) == 5
        assert len(pg_data["places"]) >= 20

        # Every preset viewpoint must lie inside Panchagarh (Bangladesh), never India
        for vp in db.PRESET_VIEWPOINTS:
            chk = geo.check_point_in_panchagarh(vp["lat"], vp["lon"])
            assert chk["inside_panchagarh"] is True, f"{vp['id']} fell outside Panchagarh!"

        # Check Indian border point (Siliguri / Islampur) returns inside_panchagarh = False
        r_india = client.get("/api/panchagarh/check-point?lat=26.3000&lon=88.2833")
        assert r_india.status_code == 200
        assert r_india.json()["inside_panchagarh"] is False

        r_tetulia = client.get("/api/panchagarh/check-point?lat=26.4892&lon=88.3478")
        assert r_tetulia.status_code == 200
        assert r_tetulia.json()["inside_panchagarh"] is True
        assert r_tetulia.json()["upazila_en"] == "Tetulia Upazila"
