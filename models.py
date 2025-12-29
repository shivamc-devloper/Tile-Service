from typing import Optional, Dict, List
from datetime import datetime
from pydantic import BaseModel, Field


class BBox(BaseModel):
    min_lon: float = Field(..., ge=-180.0, le=180.0)
    min_lat: float = Field(..., ge=-90.0, le=90.0)
    max_lon: float = Field(..., ge=-180.0, le=180.0)
    max_lat: float = Field(..., ge=-90.0, le=90.0)

    def as_list(self) -> List[float]:
        return [self.min_lon, self.min_lat, self.max_lon, self.max_lat]


class RegionSearchRequest(BaseModel):
    query: Optional[str] = None
    bbox: Optional[BBox] = None
    max_results: int = 10
    name: Optional[str] = None


class GeocodeRequest(BaseModel):
    query: str
    max_results: int = 5


class RegionInfo(BaseModel):
    id: Optional[str] = None
    name: str
    bbox: BBox
    type: Optional[str] = None


class EstimateRegionRequest(BaseModel):
    name: Optional[str] = None
    bbox: Optional[BBox] = None
    min_zoom: int = Field(..., ge=0)
    max_zoom: int = Field(..., ge=0)


class EstimateRegionResponse(BaseModel):
    region: RegionInfo
    min_zoom: int
    max_zoom: int
    total_tiles: int
    tiles_per_zoom: Dict[int, int]
    estimated_bytes: int
    estimated_mb: float
    estimated_gb: float
    free_bytes: int
    can_fit_on_disk: bool


class CacheRegionRequest(EstimateRegionRequest):
    region_name: Optional[str] = None


class CacheRegionResponse(BaseModel):
    job_id: str
    region: RegionInfo
    min_zoom: int
    max_zoom: int
    total_tiles: int
    estimated_bytes: int


class CacheJobStatus(BaseModel):
    job_id: str
    region: RegionInfo
    min_zoom: int
    max_zoom: int
    total_tiles: int
    downloaded_tiles: int
    failed_tiles: int
    skipped_tiles: int
    status: str
    error_message: Optional[str] = None
    estimated_bytes: int
    bytes_written: int


class RegionMetadata(BaseModel):
    id: str
    name: str
    bbox: BBox
    min_zoom: int
    max_zoom: int
    total_tiles: int
    disk_usage_bytes: int
    created_at: datetime


class DiskSpaceInfo(BaseModel):
    total_bytes: int
    used_bytes: int
    free_bytes: int
    safety_free_bytes: int
