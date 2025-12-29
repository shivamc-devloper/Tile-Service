import logging
from pathlib import Path
from typing import List

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from caching import cache_manager
from config import (
    STATIC_DIR,
    CACHE_DIR,
    MAX_ZOOM_LEVEL,
    AVERAGE_TILE_SIZE_BYTES,
    NOMINATIM_BASE_URL,
    NOMINATIM_USER_AGENT,
)
from disk_utils import can_fit_on_disk
from metadata_store import load_metadata
from models import (
    RegionSearchRequest,
    GeocodeRequest,
    RegionInfo,
    EstimateRegionRequest,
    EstimateRegionResponse,
    CacheRegionRequest,
    CacheRegionResponse,
    CacheJobStatus,
    RegionMetadata,
    BBox,
)
from regions import search_region, load_named_regions
from tile_math import count_tiles_for_bbox, estimate_bytes


logger = logging.getLogger("tile_service")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Tile Cache Service")


app.mount("/static", StaticFiles(directory=STATIC_DIR, html=True), name="static")


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=500, detail="Frontend index.html not found")
    return FileResponse(index_path)


def _resolve_region_from_estimate(req: EstimateRegionRequest) -> RegionInfo:
    if req.bbox is not None:
        name = req.name or "Custom region"
        return RegionInfo(id=None, name=name, bbox=req.bbox)
    if not req.name:
        raise HTTPException(
            status_code=400, detail="Either bbox or name must be provided"
        )
    regions = load_named_regions()
    key = req.name.strip().lower()
    for region in regions.values():
        if region.name.lower() == key or (region.id and region.id.lower() == key):
            return region
    raise HTTPException(status_code=404, detail="Named region not found")


@app.post("/search_region", response_model=List[RegionInfo])
async def api_search_region(req: RegionSearchRequest) -> List[RegionInfo]:
    return search_region(req)


@app.post("/geocode", response_model=List[RegionInfo])
async def api_geocode(req: GeocodeRequest) -> List[RegionInfo]:
    query = (req.query or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="Query must not be empty")

    params = {
        "q": query,
        "format": "jsonv2",
        "limit": req.max_results,
    }

    try:
        async with httpx.AsyncClient(
            timeout=10.0,
            headers={"User-Agent": NOMINATIM_USER_AGENT},
        ) as client:
            resp = await client.get(NOMINATIM_BASE_URL, params=params)
    except Exception as exc:  # pragma: no cover - external network
        logger.error("Geocoding request failed: %s", exc)
        raise HTTPException(status_code=502, detail="Geocoding request failed")

    if resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Geocoding HTTP error {resp.status_code}",
        )

    data = resp.json()
    if not isinstance(data, list):
        return []

    items: List[RegionInfo] = []
    for r in data[: req.max_results]:
        bbox = None
        bb = r.get("boundingbox") or []
        try:
            if isinstance(bb, (list, tuple)) and len(bb) == 4:
                south = float(bb[0])
                north = float(bb[1])
                west = float(bb[2])
                east = float(bb[3])
                bbox = BBox(
                    min_lon=west,
                    min_lat=south,
                    max_lon=east,
                    max_lat=north,
                )
        except Exception:
            bbox = None

        if bbox is None and "lat" in r and "lon" in r:
            lat = float(r["lat"])
            lon = float(r["lon"])
            delta = 0.05
            try:
                bbox = BBox(
                    min_lon=lon - delta,
                    min_lat=lat - delta,
                    max_lon=lon + delta,
                    max_lat=lat + delta,
                )
            except Exception:
                bbox = None

        if not bbox:
            continue

        name = r.get("display_name") or query
        rtype = r.get("type")
        rid = str(r.get("place_id") or r.get("osm_id") or name)
        items.append(
            RegionInfo(
                id=rid,
                name=name,
                bbox=bbox,
                type=rtype,
            )
        )

    return items


@app.post("/estimate_region", response_model=EstimateRegionResponse)
async def api_estimate_region(req: EstimateRegionRequest) -> EstimateRegionResponse:
    if req.max_zoom < req.min_zoom:
        raise HTTPException(status_code=400, detail="max_zoom must be >= min_zoom")
    if req.max_zoom > MAX_ZOOM_LEVEL:
        raise HTTPException(
            status_code=400,
            detail=f"Requested max_zoom {req.max_zoom} exceeds configured limit {MAX_ZOOM_LEVEL}",
        )
    region = _resolve_region_from_estimate(req)
    total_tiles, per_zoom = count_tiles_for_bbox(
        region.bbox, req.min_zoom, req.max_zoom
    )
    estimated_bytes = estimate_bytes(total_tiles, AVERAGE_TILE_SIZE_BYTES)
    can_fit, disk_info = can_fit_on_disk(estimated_bytes)
    return EstimateRegionResponse(
        region=region,
        min_zoom=req.min_zoom,
        max_zoom=req.max_zoom,
        total_tiles=total_tiles,
        tiles_per_zoom=per_zoom,
        estimated_bytes=estimated_bytes,
        estimated_mb=estimated_bytes / (1024 * 1024),
        estimated_gb=estimated_bytes / (1024 * 1024 * 1024),
        free_bytes=disk_info.free_bytes,
        can_fit_on_disk=can_fit,
    )


@app.post("/cache_region", response_model=CacheRegionResponse)
async def api_cache_region(req: CacheRegionRequest) -> CacheRegionResponse:
    if req.max_zoom < req.min_zoom:
        raise HTTPException(status_code=400, detail="max_zoom must be >= min_zoom")
    if req.max_zoom > MAX_ZOOM_LEVEL:
        raise HTTPException(
            status_code=400,
            detail=f"Requested max_zoom {req.max_zoom} exceeds configured limit {MAX_ZOOM_LEVEL}",
        )
    base_req = EstimateRegionRequest(
        name=req.name or req.region_name,
        bbox=req.bbox,
        min_zoom=req.min_zoom,
        max_zoom=req.max_zoom,
    )
    region = _resolve_region_from_estimate(base_req)
    total_tiles, per_zoom = count_tiles_for_bbox(
        region.bbox, req.min_zoom, req.max_zoom
    )
    estimated_bytes = estimate_bytes(total_tiles, AVERAGE_TILE_SIZE_BYTES)
    can_fit, disk_info = can_fit_on_disk(estimated_bytes)
    if not can_fit:
        raise HTTPException(
            status_code=400,
            detail=(
                "Not enough disk space available to cache region safely with current safety margin. "
                f"Estimated bytes={estimated_bytes}, free bytes={disk_info.free_bytes}."
            ),
        )
    job_id, status = cache_manager.start_job(
        region=region,
        bbox=region.bbox,
        min_zoom=req.min_zoom,
        max_zoom=req.max_zoom,
        total_tiles=total_tiles,
        estimated_bytes=estimated_bytes,
    )
    logger.info("Started cache job %s for region %s", job_id, region.name)
    return CacheRegionResponse(
        job_id=job_id,
        region=region,
        min_zoom=req.min_zoom,
        max_zoom=req.max_zoom,
        total_tiles=total_tiles,
        estimated_bytes=estimated_bytes,
    )


@app.get("/cache_status/{job_id}", response_model=CacheJobStatus)
async def api_cache_status(job_id: str) -> CacheJobStatus:
    status = cache_manager.get_status(job_id)
    if not status:
        raise HTTPException(status_code=404, detail="Job not found")
    return status


@app.get("/cached_regions", response_model=List[RegionMetadata])
async def api_cached_regions() -> List[RegionMetadata]:
    return load_metadata()


@app.get("/map_tiles/{z}/{x}/{y}.pbf")
async def api_map_tile(z: int, x: int, y: int):
    if z < 0 or z > MAX_ZOOM_LEVEL:
        raise HTTPException(status_code=404, detail="Invalid zoom level")
    max_index = (1 << z) - 1
    if x < 0 or x > max_index or y < 0 or y > max_index:
        raise HTTPException(status_code=404, detail="Invalid tile coordinates")
    tile_path: Path = CACHE_DIR / str(z) / str(x) / f"{y}.pbf"
    if not tile_path.exists():
        raise HTTPException(status_code=404, detail="Tile not found in local cache")
    return FileResponse(tile_path, media_type="application/x-protobuf")
