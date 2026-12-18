"""FastAPI backend server for Panchagarh Himalayan Viewpoint & LOS Observatory."""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import db, geo, services
from .models import (
    LOSAnalyzeRequest,
    LOSAnalyzeResponse,
    PeakInfo,
    SightingCreate,
    SightingOut,
    ViewpointCreate,
    ViewpointOut,
)
from .physics import PEAKS, analyze_peak_los, compute_solar_astronomy

ROOT_DIR = Path(__file__).resolve().parent.parent
HTML_FILE = ROOT_DIR / "panchagarh_himalayan_viewpoint_los_simulator.html"
STATIC_DIR = ROOT_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="Panchagarh Himalayan Viewpoint & LOS Observatory API",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_home():
    if not HTML_FILE.exists():
        raise HTTPException(status_code=404, detail="Frontend HTML not found")
    return HTMLResponse(
        HTML_FILE.read_text(encoding="utf-8"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.get("/panchagarh_himalayan_viewpoint_los_simulator.html", include_in_schema=False)
async def serve_html_alias():
    if not HTML_FILE.exists():
        raise HTTPException(status_code=404, detail="Frontend HTML not found")
    return HTMLResponse(
        HTML_FILE.read_text(encoding="utf-8"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "panchagarh-los-observatory", "peaks_count": len(PEAKS)}


@app.get("/api/peaks", response_model=list[PeakInfo])
async def get_peaks():
    return PEAKS


@app.get("/api/panchagarh/boundary")
async def get_panchagarh_boundary():
    return {
        "district": geo.load_district_geojson(),
        "upazilas": geo.load_upazilas_geojson(),
        "places": geo.load_local_places(),
    }


@app.get("/api/panchagarh/check-point")
async def check_panchagarh_point(
    lat: float = Query(..., ge=20.0, le=32.0),
    lon: float = Query(..., ge=80.0, le=95.0),
):
    return geo.check_point_in_panchagarh(lat, lon)


@app.get("/api/viewpoints", response_model=list[ViewpointOut])
async def get_viewpoints():
    return db.list_viewpoints()


@app.post("/api/viewpoints", response_model=ViewpointOut, status_code=201)
async def add_viewpoint(payload: ViewpointCreate):
    elev = payload.elev
    if elev is None:
        elev, _ = await services.get_observer_ground_elevation(payload.lat, payload.lon)
    vp_id = f"custom-{uuid.uuid4().hex[:8]}"
    return db.create_viewpoint(
        vp_id,
        {
            "name_bn": payload.name_bn.strip(),
            "name_en": payload.name_en.strip(),
            "lat": round(payload.lat, 5),
            "lon": round(payload.lon, 5),
            "elev": round(elev, 1),
            "notes": payload.notes.strip(),
        },
    )


@app.delete("/api/viewpoints/{vp_id}")
async def remove_viewpoint(vp_id: str):
    if not vp_id.startswith("custom-"):
        raise HTTPException(status_code=400, detail="Preset viewpoints cannot be deleted.")
    deleted = db.delete_viewpoint(vp_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Viewpoint not found.")
    return {"deleted": True, "id": vp_id}


@app.get("/api/elevation")
async def lookup_elevation(
    lat: float = Query(..., ge=20.0, le=32.0),
    lon: float = Query(..., ge=80.0, le=95.0),
):
    elev, source = await services.get_observer_ground_elevation(lat, lon)
    return {"lat": lat, "lon": lon, "elevation_m": elev, "source": source}


@app.post("/api/los/analyze", response_model=LOSAnalyzeResponse)
async def analyze_los(req: LOSAnalyzeRequest):
    ground_elev = req.obs_elev
    elev_source = "user-provided"
    if ground_elev is None:
        ground_elev, elev_source = await services.get_observer_ground_elevation(req.lat, req.lon)

    obs_elev_total = round(ground_elev + req.tower_offset_m, 1)

    # Fetch DEM terrain profiles along all Himalayan peak rays concurrently
    profile_tasks = [
        services.get_ray_terrain_profile(req.lat, req.lon, peak, steps=req.samples)
        for peak in PEAKS
    ]
    terrain_results = await asyncio.gather(*profile_tasks)

    peak_results = []
    for peak, (elevs, source) in zip(PEAKS, terrain_results):
        # Include full chart profile points for primary peaks (or all if requested)
        need_profile = req.include_profiles and peak["id"] in ("kanchenjunga", "everest")
        res = analyze_peak_los(
            obs_lat=req.lat,
            obs_lon=req.lon,
            obs_elev_total=obs_elev_total,
            peak=peak,
            k=req.k,
            terrain_elevations=elevs,
            terrain_source=source,
            cloud_cover=req.cloud_cover,
            humidity=req.humidity,
            aod_haze=req.aod_haze,
            include_profile=need_profile,
        )
        peak_results.append(res)

    astronomy = compute_solar_astronomy(req.lat, req.lon)

    return {
        "observer": {
            "lat": round(req.lat, 5),
            "lon": round(req.lon, 5),
            "ground_elev_m": round(ground_elev, 1),
            "tower_offset_m": req.tower_offset_m,
            "total_elev_m": obs_elev_total,
            "elev_source": elev_source,
        },
        "refraction_k": req.k,
        "peaks": peak_results,
        "astronomy": astronomy,
    }


@app.get("/api/weather/live")
async def get_live_weather(
    lat: float = Query(26.4892, ge=20.0, le=32.0),
    lon: float = Query(88.3478, ge=80.0, le=95.0),
):
    return await services.fetch_live_weather_and_aod(lat, lon)


@app.get("/api/forecast/visibility")
async def get_visibility_forecast(
    lat: float = Query(26.4892, ge=20.0, le=32.0),
    lon: float = Query(88.3478, ge=80.0, le=95.0),
):
    return await services.fetch_7day_morning_forecast(lat, lon)


@app.get("/api/astronomy")
async def get_astronomy(
    lat: float = Query(26.4892, ge=20.0, le=32.0),
    lon: float = Query(88.3478, ge=80.0, le=95.0),
):
    return compute_solar_astronomy(lat, lon)


@app.get("/api/sightings", response_model=list[SightingOut])
async def get_sightings(limit: int = Query(30, ge=1, le=100)):
    return db.list_sightings(limit=limit)


@app.post("/api/sightings", response_model=SightingOut, status_code=201)
async def add_sighting(payload: SightingCreate):
    return db.create_sighting(payload.model_dump())


@app.post("/api/sightings/{sighting_id}/upvote", response_model=SightingOut)
async def upvote_sighting(sighting_id: int):
    updated = db.upvote_sighting(sighting_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Sighting not found")
    return updated


@app.post("/api/export/report")
async def export_markdown_report(req: LOSAnalyzeRequest):
    analysis = await analyze_los(req)
    obs = analysis["observer"]
    astro = analysis["astronomy"]
    lines = [
        "# Panchagarh Himalayan Viewpoint & LOS Report",
        f"- Coordinates: {obs['lat']}° N, {obs['lon']}° E",
        f"- Ground Elevation: {obs['ground_elev_m']} m (+{obs['tower_offset_m']} m tower = {obs['total_elev_m']} m)",
        f"- Refraction Coefficient (k): {analysis['refraction_k']}",
        f"- Sunrise (BST): {astro['sunrise_bst']} | Morning Alpenglow: {astro['alpenglow_morning_bst']}",
        "",
        "| Peak | Elevation | Distance | Azimuth | App. Angle | Curv. Drop | Terrain Clear | Visibility Prob |",
        "|------|-----------|----------|---------|------------|------------|---------------|-----------------|",
    ]
    for p in analysis["peaks"]:
        pk = p["peak"]
        clear_txt = "Clear" if p["is_terrain_clear"] else f"Blocked @ {p['blocking_dist_km']} km"
        lines.append(
            f"| {pk['name_en']} | {pk['elev']} m | {p['dist_km']} km | {p['azimuth_deg']}° {p['sector']} | "
            f"{p['angle_deg']}° | -{p['drop_m']} m | {clear_txt} | {p['visibility_probability']}% |"
        )
    return PlainTextResponse("\n".join(lines), media_type="text/markdown")
