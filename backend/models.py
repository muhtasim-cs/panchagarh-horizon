"""Pydantic schemas for the Panchagarh Himalayan LOS Observatory API."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class PeakInfo(BaseModel):
    id: str
    name_bn: str
    name_en: str
    range_name: str
    lat: float
    lon: float
    elev: float
    color: str
    prominence_m: Optional[int] = None


class ViewpointCreate(BaseModel):
    name_bn: str = Field(..., min_length=2, max_length=120)
    name_en: str = Field(..., min_length=2, max_length=120)
    lat: float = Field(..., ge=20.0, le=32.0)
    lon: float = Field(..., ge=80.0, le=95.0)
    elev: Optional[float] = Field(default=None, ge=0, le=9000)
    notes: str = Field(default="", max_length=400)


class ViewpointOut(BaseModel):
    id: str
    name_bn: str
    name_en: str
    lat: float
    lon: float
    elev: float
    notes: str = ""
    is_preset: bool = False
    created_at: Optional[str] = None


class LOSAnalyzeRequest(BaseModel):
    lat: float = Field(..., ge=20.0, le=32.0)
    lon: float = Field(..., ge=80.0, le=95.0)
    obs_elev: Optional[float] = Field(default=None, ge=0, le=9000)
    tower_offset_m: float = Field(default=0.0, ge=0.0, le=300.0)
    k: float = Field(default=0.13, ge=0.01, le=0.5)
    cloud_cover: float = Field(default=12.0, ge=0.0, le=100.0)
    humidity: float = Field(default=55.0, ge=0.0, le=100.0)
    aod_haze: float = Field(default=0.20, ge=0.0, le=3.0)
    samples: int = Field(default=36, ge=12, le=80)
    include_profiles: bool = True


class TerrainSample(BaseModel):
    dist_km: float
    terrain_m: float
    ray_elev_m: float
    curvature_drop_m: float
    clearance_m: float


class PeakLOSResult(BaseModel):
    peak: PeakInfo
    dist_m: float
    dist_km: float
    azimuth_deg: float
    sector: str
    drop_m: float
    eff_height_m: float
    angle_deg: float
    is_above_horizon: bool
    is_terrain_clear: bool
    is_visible: bool
    min_clearance_m: float
    blocking_dist_km: Optional[float] = None
    blocking_terrain_m: Optional[float] = None
    visibility_probability: int
    terrain_source: Literal["open-meteo-dem", "dem-cache", "analytical-fallback"]
    profile: list[TerrainSample] = []


class LOSAnalyzeResponse(BaseModel):
    observer: dict
    refraction_k: float
    peaks: list[PeakLOSResult]
    astronomy: dict


class SightingCreate(BaseModel):
    viewpoint_name: str = Field(..., min_length=2, max_length=120)
    lat: float = Field(..., ge=20.0, le=32.0)
    lon: float = Field(..., ge=80.0, le=95.0)
    observer_name: str = Field(default="Anonymous Spotter", min_length=1, max_length=80)
    peaks_seen: list[str] = Field(default_factory=list)
    clarity_rating: int = Field(..., ge=1, le=5)
    lens_mm: Optional[int] = Field(default=None, ge=10, le=2000)
    notes: str = Field(default="", max_length=500)


class SightingOut(BaseModel):
    id: int
    viewpoint_name: str
    lat: float
    lon: float
    observer_name: str
    peaks_seen: list[str]
    clarity_rating: int
    lens_mm: Optional[int] = None
    notes: str
    upvotes: int
    created_at: str
