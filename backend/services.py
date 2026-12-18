"""External Open-Meteo DEM, Weather, Air Quality & Forecast services with SQLite caching."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import httpx

from . import db
from .physics import (
    compute_visibility_probability,
    estimate_refraction_k,
    haversine_and_azimuth,
    interpolate_geodesic,
)

ELEVATION_API = "https://api.open-meteo.com/v1/elevation"
WEATHER_API = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_API = "https://air-quality-api.open-meteo.com/v1/air-quality"

DEFAULT_TIMEOUT = 6.0


def _grid_key(lat: float, lon: float) -> str:
    return f"{round(lat, 3):.3f},{round(lon, 3):.3f}"


def _analytical_terrain_fallback(lat: float, lon: float, peak_elev: float, frac: float) -> float:
    """
    Smooth Himalayan terai-to-foothill-to-ridge elevation fallback used only if Open-Meteo DEM
    is unreachable. Models Bengal plains (<26.75N) -> Terai foothills -> Mahabharat/Singalila -> Peak.
    """
    if frac >= 0.99:
        return peak_elev
    if lat < 26.78:
        return round(65.0 + max(0.0, (lat - 26.30) * 65.0), 1)
    foothill_progress = min(1.0, max(0.0, (lat - 26.78) / 1.15))
    ridge_wave = 420.0 * math.sin(frac * math.pi * 3.0) ** 2
    return round(120.0 + (foothill_progress ** 1.55) * (peak_elev * 0.58) + ridge_wave, 1)


async def fetch_elevations_batch(
    points: list[tuple[float, float]],
    peak_elev: float = 8586.0,
    db_path: Path = db.DB_PATH,
) -> tuple[list[float], str]:
    """
    Fetch DEM elevations for a list of (lat, lon) points.
    Checks SQLite DEM cache first, queries Open-Meteo in batches of <= 90 coordinates,
    and falls back gracefully if offline.
    """
    keys = [_grid_key(lat, lon) for lat, lon in points]
    cached = db.get_dem_cached(keys, db_path=db_path)

    missing_indices = [i for i, k in enumerate(keys) if k not in cached]
    if not missing_indices:
        return [cached[k] for k in keys], "dem-cache"

    fetched_map: dict[str, float] = {}
    used_live = False

    try:
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            for chunk_start in range(0, len(missing_indices), 90):
                chunk_idx = missing_indices[chunk_start : chunk_start + 90]
                lats = ",".join(f"{points[i][0]:.4f}" for i in chunk_idx)
                lons = ",".join(f"{points[i][1]:.4f}" for i in chunk_idx)
                resp = await client.get(ELEVATION_API, params={"latitude": lats, "longitude": lons})
                resp.raise_for_status()
                elevs = resp.json().get("elevation", [])
                if len(elevs) == len(chunk_idx):
                    used_live = True
                    for idx, elev_val in zip(chunk_idx, elevs):
                        val = float(elev_val) if elev_val is not None else 75.0
                        fetched_map[keys[idx]] = val
        if fetched_map:
            db.put_dem_cached(fetched_map, db_path=db_path)
    except Exception:
        used_live = False

    results: list[float] = []
    n = max(1, len(points) - 1)
    for i, (lat, lon) in enumerate(points):
        k = keys[i]
        if k in cached:
            results.append(cached[k])
        elif k in fetched_map:
            results.append(fetched_map[k])
        else:
            results.append(_analytical_terrain_fallback(lat, lon, peak_elev, i / n))

    if used_live:
        source = "open-meteo-dem"
    elif len(cached) == len(points):
        source = "dem-cache"
    else:
        source = "analytical-fallback"
    return results, source


async def get_ray_terrain_profile(
    obs_lat: float,
    obs_lon: float,
    peak: dict,
    steps: int = 36,
    db_path: Path = db.DB_PATH,
) -> tuple[list[float], str]:
    pts = interpolate_geodesic(obs_lat, obs_lon, peak["lat"], peak["lon"], steps)
    coords = [(lat, lon) for lat, lon, _ in pts]
    elevs, source = await fetch_elevations_batch(coords, peak_elev=peak["elev"], db_path=db_path)
    # Ensure exact summit elevation at the final point
    if elevs:
        elevs[-1] = max(elevs[-1], peak["elev"])
    return elevs, source


async def get_observer_ground_elevation(lat: float, lon: float, db_path: Path = db.DB_PATH) -> tuple[float, str]:
    elevs, source = await fetch_elevations_batch([(lat, lon)], peak_elev=100.0, db_path=db_path)
    return round(elevs[0], 1), source


async def fetch_live_weather_and_aod(
    lat: float,
    lon: float,
    db_path: Path = db.DB_PATH,
) -> dict:
    """
    Fetch current weather + air quality (AOD, PM2.5, visibility) for observer and
    the Himalayan foothill corridor (~26.95N, 88.20E), cached for 15 minutes.
    """
    cache_key = f"live_wx:{round(lat, 2):.2f},{round(lon, 2):.2f}"
    cached = db.get_api_cache(cache_key, db_path=db_path)
    if cached is not None:
        cached["cached"] = True
        return cached

    corridor_lat, corridor_lon = 26.95, 88.22

    try:
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            wx_obs_req = client.get(
                WEATHER_API,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,cloud_cover,surface_pressure,visibility,wind_speed_10m",
                    "timezone": "Asia/Dhaka",
                },
            )
            wx_cor_req = client.get(
                WEATHER_API,
                params={
                    "latitude": corridor_lat,
                    "longitude": corridor_lon,
                    "current": "cloud_cover,cloud_cover_low,cloud_cover_mid,relative_humidity_2m,visibility",
                    "timezone": "Asia/Dhaka",
                },
            )
            aq_req = client.get(
                AIR_QUALITY_API,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "pm2_5,aerosol_optical_depth,dust",
                    "timezone": "Asia/Dhaka",
                },
            )
            wx_obs_res, wx_cor_res, aq_res = await _gather_three(wx_obs_req, wx_cor_req, aq_req)

        wx_obs_res.raise_for_status()
        wx_cor_res.raise_for_status()
        wx_obs = wx_obs_res.json().get("current", {})
        wx_cor = wx_cor_res.json().get("current", {})

        aq_data = {}
        if aq_res.status_code == 200:
            aq_data = aq_res.json().get("current", {})

        temp_c = float(wx_obs.get("temperature_2m", 20.0))
        pressure_hpa = float(wx_obs.get("surface_pressure", 1012.0))
        obs_cloud = float(wx_obs.get("cloud_cover", 20.0))
        corridor_cloud = float(wx_cor.get("cloud_cover", obs_cloud))
        effective_cloud = round(0.45 * obs_cloud + 0.55 * corridor_cloud, 1)
        humidity = float(wx_obs.get("relative_humidity_2m", 60.0))
        vis_km = round(float(wx_obs.get("visibility", 18000.0)) / 1000.0, 1)
        wind_kmh = round(float(wx_obs.get("wind_speed_10m", 5.0)), 1)

        raw_aod = aq_data.get("aerosol_optical_depth")
        if raw_aod is None:
            # Estimate AOD from horizontal visibility if air-quality endpoint omitted it
            raw_aod = max(0.08, min(0.95, 3.2 / max(3.5, vis_km)))
        aod = round(float(raw_aod), 2)
        pm25 = aq_data.get("pm2_5")

        k_est = estimate_refraction_k(temp_c, pressure_hpa)

        payload = {
            "source": "open-meteo-live",
            "cached": False,
            "updated_at": wx_obs.get("time", ""),
            "observer_weather": {
                "temperature_c": round(temp_c, 1),
                "humidity_pct": round(humidity),
                "cloud_cover_pct": round(obs_cloud),
                "pressure_hpa": round(pressure_hpa, 1),
                "visibility_km": vis_km,
                "wind_kmh": wind_kmh,
            },
            "corridor_weather": {
                "cloud_cover_pct": round(corridor_cloud),
                "low_cloud_pct": round(float(wx_cor.get("cloud_cover_low", corridor_cloud))),
                "mid_cloud_pct": round(float(wx_cor.get("cloud_cover_mid", 0))),
                "humidity_pct": round(float(wx_cor.get("relative_humidity_2m", humidity))),
            },
            "air_quality": {
                "aod": aod,
                "pm2_5": round(float(pm25), 1) if pm25 is not None else None,
            },
            "recommended_params": {
                "cloud_cover": round(effective_cloud),
                "humidity": round(humidity),
                "aod_haze": aod,
                "k": k_est,
            },
        }
        db.put_api_cache(cache_key, payload, ttl_seconds=900, db_path=db_path)
        return payload
    except Exception as exc:
        return {
            "source": "fallback-climatology",
            "cached": False,
            "error": str(exc),
            "observer_weather": {
                "temperature_c": 19.5,
                "humidity_pct": 58,
                "cloud_cover_pct": 15,
                "pressure_hpa": 1014.0,
                "visibility_km": 16.0,
                "wind_kmh": 6.0,
            },
            "corridor_weather": {
                "cloud_cover_pct": 15,
                "low_cloud_pct": 10,
                "mid_cloud_pct": 5,
                "humidity_pct": 55,
            },
            "air_quality": {"aod": 0.24, "pm2_5": 28.0},
            "recommended_params": {
                "cloud_cover": 15,
                "humidity": 58,
                "aod_haze": 0.24,
                "k": 0.14,
            },
        }


async def fetch_7day_morning_forecast(
    lat: float,
    lon: float,
    db_path: Path = db.DB_PATH,
) -> dict:
    """
    Fetch 7-day forecast filtered to the golden-hour morning viewing window (06:00–08:00 BST)
    for both Kanchenjunga (~135km) and Everest (~230km).
    """
    cache_key = f"forecast7d:{round(lat, 2):.2f},{round(lon, 2):.2f}"
    cached = db.get_api_cache(cache_key, db_path=db_path)
    if cached is not None:
        return cached

    kan_dist_km = haversine_and_azimuth(lat, lon, 27.7025, 88.1475)[0] / 1000.0
    ev_dist_km = haversine_and_azimuth(lat, lon, 27.9881, 86.9250)[0] / 1000.0

    try:
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            wx_req = client.get(
                WEATHER_API,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "hourly": "cloud_cover,relative_humidity_2m,visibility,temperature_2m",
                    "forecast_days": 7,
                    "timezone": "Asia/Dhaka",
                },
            )
            aq_req = client.get(
                AIR_QUALITY_API,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "hourly": "aerosol_optical_depth",
                    "forecast_days": 5,
                    "timezone": "Asia/Dhaka",
                },
            )
            wx_res, aq_res = await _gather_two(wx_req, aq_req)

        wx_res.raise_for_status()
        hourly = wx_res.json().get("hourly", {})
        times = hourly.get("time", [])
        clouds = hourly.get("cloud_cover", [])
        hums = hourly.get("relative_humidity_2m", [])
        vis_list = hourly.get("visibility", [])
        temps = hourly.get("temperature_2m", [])

        aq_map: dict[str, float] = {}
        if aq_res.status_code == 200:
            aq_h = aq_res.json().get("hourly", {})
            for t, aod_v in zip(aq_h.get("time", []), aq_h.get("aerosol_optical_depth", [])):
                if aod_v is not None:
                    aq_map[t] = float(aod_v)

        by_day: dict[str, list[dict]] = {}
        for i, t in enumerate(times):
            # Pick morning viewing hours 06:00, 07:00, 08:00 BST
            if t.endswith(("T06:00", "T07:00", "T08:00")):
                day = t.split("T")[0]
                vis_km = (vis_list[i] / 1000.0) if i < len(vis_list) and vis_list[i] is not None else 15.0
                aod_v = aq_map.get(t, max(0.10, min(0.85, 3.2 / max(3.5, vis_km))))
                by_day.setdefault(day, []).append(
                    {
                        "cloud": float(clouds[i]) if i < len(clouds) else 25.0,
                        "humidity": float(hums[i]) if i < len(hums) else 65.0,
                        "vis_km": vis_km,
                        "temp_c": float(temps[i]) if i < len(temps) else 18.0,
                        "aod": aod_v,
                    }
                )

        days_out = []
        for day, samples in list(by_day.items())[:7]:
            avg_cloud = sum(s["cloud"] for s in samples) / len(samples)
            avg_hum = sum(s["humidity"] for s in samples) / len(samples)
            avg_vis = sum(s["vis_km"] for s in samples) / len(samples)
            avg_temp = sum(s["temp_c"] for s in samples) / len(samples)
            avg_aod = sum(s["aod"] for s in samples) / len(samples)

            kan_score = compute_visibility_probability(kan_dist_km, avg_cloud, avg_hum, avg_aod, 1.5, True)
            ev_score = compute_visibility_probability(ev_dist_km, avg_cloud, avg_hum, avg_aod, 0.35, True)

            days_out.append(
                {
                    "date": day,
                    "morning_cloud_pct": round(avg_cloud),
                    "morning_humidity_pct": round(avg_hum),
                    "morning_visibility_km": round(avg_vis, 1),
                    "morning_temp_c": round(avg_temp, 1),
                    "morning_aod": round(avg_aod, 2),
                    "kanchenjunga_prob": kan_score,
                    "everest_prob": ev_score,
                }
            )

        payload = {"source": "open-meteo-forecast", "days": days_out}
        db.put_api_cache(cache_key, payload, ttl_seconds=1800, db_path=db_path)
        return payload
    except Exception:
        return {"source": "unavailable", "days": []}


async def _gather_two(coro1, coro2):
    import asyncio
    return await asyncio.gather(coro1, coro2)


async def _gather_three(coro1, coro2, coro3):
    import asyncio
    return await asyncio.gather(coro1, coro2, coro3)
