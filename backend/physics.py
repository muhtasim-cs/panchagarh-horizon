"""Geodetic, Line-of-Sight (LOS), atmospheric refraction, and solar physics engine."""

from __future__ import annotations

import math
from datetime import datetime, timezone, timedelta
from typing import Optional

EARTH_RADIUS_M = 6_371_000.0
BST_OFFSET = timezone(timedelta(hours=6))

PEAKS: list[dict] = [
    {
        "id": "kanchenjunga",
        "name_bn": "মাউন্ট কাঞ্চনজঙ্ঘা",
        "name_en": "Mount Kanchenjunga",
        "range_name": "Kanchenjunga Himal",
        "lat": 27.7025,
        "lon": 88.1475,
        "elev": 8586.0,
        "color": "#f59e0b",
        "prominence_m": 3922,
    },
    {
        "id": "everest",
        "name_bn": "মাউন্ট এভারেস্ট",
        "name_en": "Mount Everest",
        "range_name": "Mahalangur Himal",
        "lat": 27.9881,
        "lon": 86.9250,
        "elev": 8848.86,
        "color": "#06b6d4",
        "prominence_m": 8849,
    },
    {
        "id": "lhotse",
        "name_bn": "লোৎসে",
        "name_en": "Lhotse",
        "range_name": "Mahalangur Himal",
        "lat": 27.9617,
        "lon": 86.9336,
        "elev": 8516.0,
        "color": "#38bdf8",
        "prominence_m": 610,
    },
    {
        "id": "makalu",
        "name_bn": "মাকালু",
        "name_en": "Makalu",
        "range_name": "Mahalangur Himal",
        "lat": 27.8897,
        "lon": 87.0889,
        "elev": 8485.0,
        "color": "#818cf8",
        "prominence_m": 2378,
    },
    {
        "id": "jannu",
        "name_bn": "জান্নু (কুম্ভকর্ণ)",
        "name_en": "Jannu (Kumbhakarna)",
        "range_name": "Kanchenjunga Himal",
        "lat": 27.6828,
        "lon": 88.0461,
        "elev": 7710.0,
        "color": "#fbbf24",
        "prominence_m": 1036,
    },
    {
        "id": "kabru",
        "name_bn": "কাব্রু উত্তর",
        "name_en": "Kabru North",
        "range_name": "Kanchenjunga Himal",
        "lat": 27.6350,
        "lon": 88.1180,
        "elev": 7412.0,
        "color": "#fb923c",
        "prominence_m": 720,
    },
    {
        "id": "pandim",
        "name_bn": "পান্ডিম",
        "name_en": "Pandim",
        "range_name": "Kanchenjunga Himal",
        "lat": 27.5769,
        "lon": 88.2186,
        "elev": 6691.0,
        "color": "#f472b6",
        "prominence_m": 1762,
    },
    {
        "id": "siniolchu",
        "name_bn": "সিনিওলচু",
        "name_en": "Siniolchu",
        "range_name": "Sikkim Himal",
        "lat": 27.7022,
        "lon": 88.3164,
        "elev": 6888.0,
        "color": "#34d399",
        "prominence_m": 1460,
    },
]

SECTORS = [
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
]


def get_compass_sector(deg: float) -> str:
    return SECTORS[round(deg / 22.5) % 16]


def haversine_and_azimuth(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
    """Return (distance_m, initial_azimuth_deg) on WGS-84 mean sphere."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)

    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    dist_m = EARTH_RADIUS_M * c

    y = math.sin(d_lam) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lam)
    azimuth = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    return dist_m, azimuth


def interpolate_geodesic(lat1: float, lon1: float, lat2: float, lon2: float, steps: int) -> list[tuple[float, float, float]]:
    """Interpolate intermediate (lat, lon, fraction) points along great-circle path."""
    phi1, lam1 = math.radians(lat1), math.radians(lon1)
    phi2, lam2 = math.radians(lat2), math.radians(lon2)
    d = 2 * math.asin(
        math.sqrt(
            math.sin((phi2 - phi1) / 2) ** 2
            + math.cos(phi1) * math.cos(phi2) * math.sin((lam2 - lam1) / 2) ** 2
        )
    )
    if d == 0:
        return [(lat1, lon1, 0.0)]

    pts: list[tuple[float, float, float]] = []
    sin_d = math.sin(d)
    for i in range(steps + 1):
        f = i / steps
        a = math.sin((1 - f) * d) / sin_d
        b = math.sin(f * d) / sin_d
        x = a * math.cos(phi1) * math.cos(lam1) + b * math.cos(phi2) * math.cos(lam2)
        y = a * math.cos(phi1) * math.sin(lam1) + b * math.cos(phi2) * math.sin(lam2)
        z = a * math.sin(phi1) + b * math.sin(phi2)
        lat_i = math.degrees(math.atan2(z, math.sqrt(x * x + y * y)))
        lon_i = math.degrees(math.atan2(y, x))
        pts.append((round(lat_i, 5), round(lon_i, 5), f))
    return pts


def estimate_refraction_k(temp_c: float, pressure_hpa: float, lapse_rate_c_per_m: float = -0.0055) -> float:
    """
    Estimate terrestrial refraction coefficient k from atmospheric pressure & temperature:
    k = 503 * P / T^2 * (0.0342 + dT/dz)
    Morning temperature inversions (positive or flat lapse rate) raise k toward 0.18-0.24.
    """
    temp_k = max(230.0, temp_c + 273.15)
    raw_k = 503.0 * pressure_hpa / (temp_k ** 2) * (0.0342 + lapse_rate_c_per_m)
    return round(max(0.07, min(0.28, raw_k)), 3)


def compute_visibility_probability(
    dist_km: float,
    cloud_cover: float,
    humidity: float,
    aod_haze: float,
    angle_deg: float,
    is_terrain_clear: bool = True,
) -> int:
    """Compute realistic visibility probability (0-100) factoring extinction over distance."""
    if angle_deg <= 0 or not is_terrain_clear:
        return 0
    cloud_penalty = (cloud_cover / 100.0) * 85.0
    humidity_penalty = max(0.0, (humidity - 35.0) / 65.0) * 28.0
    dist_factor = dist_km / 135.0  # ~1.0 for Kanchenjunga, ~1.7x stronger extinction for Everest
    haze_penalty = min(78.0, aod_haze * 42.0 * dist_factor)
    angle_bonus = min(6.0, angle_deg * 2.0)
    base = 94.0 if dist_km < 165.0 else 72.0
    score = base + angle_bonus - cloud_penalty - humidity_penalty - haze_penalty
    return max(0, min(100, round(score)))


def analyze_peak_los(
    obs_lat: float,
    obs_lon: float,
    obs_elev_total: float,
    peak: dict,
    k: float,
    terrain_elevations: list[float],
    terrain_source: str,
    cloud_cover: float,
    humidity: float,
    aod_haze: float,
    include_profile: bool = True,
) -> dict:
    """
    Analyze full Line-of-Sight from observer to peak including:
    - Geodesic distance & true azimuth
    - Earth curvature + atmospheric refraction drop
    - Multi-point intermediate terrain obstruction check along the ray
    """
    dist_m, azimuth = haversine_and_azimuth(obs_lat, obs_lon, peak["lat"], peak["lon"])
    dist_km = dist_m / 1000.0
    drop_m = (dist_m * dist_m) / (2.0 * EARTH_RADIUS_M) * (1.0 - k)
    eff_height_m = (peak["elev"] - obs_elev_total) - drop_m
    angle_deg = math.degrees(math.atan2(eff_height_m, dist_m))
    is_above_horizon = angle_deg > 0.0

    # Check intermediate terrain points (exclude endpoints i=0 and i=N)
    steps = max(1, len(terrain_elevations) - 1)
    # Effective summit endpoint elevation in observer's tangent frame
    peak_tangent_elev = peak["elev"] - drop_m
    min_clearance = float("inf")
    blocking_dist_km: Optional[float] = None
    blocking_terrain_m: Optional[float] = None
    profile: list[dict] = []

    for i, terrain_m in enumerate(terrain_elevations):
        f = i / steps
        d_i_m = dist_m * f
        d_i_km = round(d_i_m / 1000.0, 2)
        curv_drop_i = (d_i_m * d_i_m) / (2.0 * EARTH_RADIUS_M) * (1.0 - k)
        # In observer's tangent frame, terrain height appears lowered by curv_drop_i
        apparent_terrain_m = terrain_m - curv_drop_i
        # Straight LOS ray from observer (obs_elev_total) to apparent peak (peak_tangent_elev)
        ray_elev_m = obs_elev_total + f * (peak_tangent_elev - obs_elev_total)
        clearance_m = ray_elev_m - apparent_terrain_m

        if 0 < i < steps:
            if clearance_m < min_clearance:
                min_clearance = clearance_m
            if clearance_m < 0 and blocking_dist_km is None:
                blocking_dist_km = d_i_km
                blocking_terrain_m = round(terrain_m, 1)

        if include_profile:
            profile.append(
                {
                    "dist_km": d_i_km,
                    "terrain_m": round(apparent_terrain_m, 1),
                    "ray_elev_m": round(ray_elev_m, 1),
                    "curvature_drop_m": round(-curv_drop_i, 1),
                    "clearance_m": round(clearance_m, 1),
                }
            )

    if min_clearance == float("inf"):
        min_clearance = eff_height_m

    is_terrain_clear = blocking_dist_km is None
    is_visible = is_above_horizon and is_terrain_clear
    prob = compute_visibility_probability(
        dist_km=dist_km,
        cloud_cover=cloud_cover,
        humidity=humidity,
        aod_haze=aod_haze,
        angle_deg=angle_deg,
        is_terrain_clear=is_terrain_clear,
    )

    return {
        "peak": peak,
        "dist_m": round(dist_m, 1),
        "dist_km": round(dist_km, 2),
        "azimuth_deg": round(azimuth, 2),
        "sector": get_compass_sector(azimuth),
        "drop_m": round(drop_m, 1),
        "eff_height_m": round(eff_height_m, 1),
        "angle_deg": round(angle_deg, 3),
        "is_above_horizon": is_above_horizon,
        "is_terrain_clear": is_terrain_clear,
        "is_visible": is_visible,
        "min_clearance_m": round(min_clearance, 1),
        "blocking_dist_km": blocking_dist_km,
        "blocking_terrain_m": blocking_terrain_m,
        "visibility_probability": prob,
        "terrain_source": terrain_source,
        "profile": profile,
    }


def compute_solar_astronomy(lat: float, lon: float, target_dt: Optional[datetime] = None) -> dict:
    """
    Compute solar position (azimuth, elevation), sunrise, sunset, and golden hour window
    in Bangladesh Standard Time (UTC+6) using NOAA-grade solar declination & equation of time.
    """
    now_bst = target_dt.astimezone(BST_OFFSET) if target_dt else datetime.now(BST_OFFSET)
    day_of_year = now_bst.timetuple().tm_yday
    lat_rad = math.radians(lat)

    # Fractional year gamma (radians)
    gamma = (2.0 * math.pi / 365.0) * (day_of_year - 1 + (now_bst.hour - 12) / 24.0)
    eq_time_min = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )
    decl_rad = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.00148 * math.sin(3 * gamma)
    )

    # Current solar position
    time_offset = eq_time_min + 4.0 * lon - 60.0 * 6.0  # BST = UTC+6
    tst_min = now_bst.hour * 60.0 + now_bst.minute + now_bst.second / 60.0 + time_offset
    ha_rad = math.radians((tst_min / 4.0) - 180.0)

    cos_zenith = max(-1.0, min(1.0, math.sin(lat_rad) * math.sin(decl_rad) + math.cos(lat_rad) * math.cos(decl_rad) * math.cos(ha_rad)))
    zenith_rad = math.acos(cos_zenith)
    solar_elev_deg = 90.0 - math.degrees(zenith_rad)

    sin_zen = math.sin(zenith_rad)
    if sin_zen > 1e-5:
        cos_az = (math.sin(lat_rad) * cos_zenith - math.sin(decl_rad)) / (math.cos(lat_rad) * sin_zen)
        cos_az = max(-1.0, min(1.0, cos_az))
        az_deg = math.degrees(math.acos(cos_az))
        solar_azimuth_deg = (180.0 + az_deg) % 360.0 if ha_rad > 0 else (180.0 - az_deg) % 360.0
    else:
        solar_azimuth_deg = 180.0

    # Sunrise / Sunset hour angle (zenith = 90.833 deg)
    zenith_official = math.radians(90.833)
    cos_ha_sr = (math.cos(zenith_official) / (math.cos(lat_rad) * math.cos(decl_rad))) - math.tan(lat_rad) * math.tan(decl_rad)
    cos_ha_sr = max(-1.0, min(1.0, cos_ha_sr))
    ha_sr_deg = math.degrees(math.acos(cos_ha_sr))

    sunrise_min = 720.0 - 4.0 * (lon + ha_sr_deg) - eq_time_min + 360.0
    sunset_min = 720.0 - 4.0 * (lon - ha_sr_deg) - eq_time_min + 360.0

    def fmt_hm(total_minutes: float) -> str:
        m = int(round(total_minutes)) % 1440
        return f"{m // 60:02d}:{m % 60:02d}"

    # Sunrise azimuth
    cos_sr_az = max(-1.0, min(1.0, math.sin(decl_rad) / math.cos(lat_rad)))
    sunrise_azimuth = round(math.degrees(math.acos(cos_sr_az)), 1)

    return {
        "local_time_bst": now_bst.strftime("%Y-%m-%d %H:%M BST"),
        "solar_azimuth_deg": round(solar_azimuth_deg, 1),
        "solar_elevation_deg": round(solar_elev_deg, 1),
        "sunrise_bst": fmt_hm(sunrise_min),
        "sunset_bst": fmt_hm(sunset_min),
        "sunrise_azimuth_deg": sunrise_azimuth,
        "alpenglow_morning_bst": f"{fmt_hm(sunrise_min - 18)} – {fmt_hm(sunrise_min + 35)}",
        "alpenglow_evening_bst": f"{fmt_hm(sunset_min - 35)} – {fmt_hm(sunset_min + 10)}",
        "is_daylight": solar_elev_deg > -6.0,
    }
