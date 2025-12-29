import logging
import os
import threading
import uuid
from pathlib import Path
from typing import Dict, Optional, Tuple

import httpx

from config import (
    CACHE_DIR,
    UPSTREAM_TILE_URL_TEMPLATE,
    AVERAGE_TILE_SIZE_BYTES,
    MAX_ZOOM_LEVEL,
)
from disk_utils import can_fit_on_disk
from metadata_store import append_metadata
from models import CacheJobStatus, RegionInfo, RegionMetadata, BBox
from tile_math import bbox_to_tile_ranges
from datetime import datetime


logger = logging.getLogger("tile_cache")


class CacheJob:
    def __init__(
        self,
        job_id: str,
        region: RegionInfo,
        bbox: BBox,
        min_zoom: int,
        max_zoom: int,
        total_tiles: int,
        estimated_bytes: int,
    ) -> None:
        self.job_id = job_id
        self.region = region
        self.bbox = bbox
        self.min_zoom = min_zoom
        self.max_zoom = max_zoom
        self.total_tiles = total_tiles
        self.estimated_bytes = estimated_bytes
        self.downloaded_tiles = 0
        self.failed_tiles = 0
        self.skipped_tiles = 0
        self.bytes_written = 0
        self.status = "running"
        self.error_message: Optional[str] = None

    def to_status(self) -> CacheJobStatus:
        return CacheJobStatus(
            job_id=self.job_id,
            region=self.region,
            min_zoom=self.min_zoom,
            max_zoom=self.max_zoom,
            total_tiles=self.total_tiles,
            downloaded_tiles=self.downloaded_tiles,
            failed_tiles=self.failed_tiles,
            skipped_tiles=self.skipped_tiles,
            status=self.status,
            error_message=self.error_message,
            estimated_bytes=self.estimated_bytes,
            bytes_written=self.bytes_written,
        )


class CacheManager:
    def __init__(self) -> None:
        self._jobs: Dict[str, CacheJob] = {}
        self._lock = threading.Lock()

    def start_job(
        self,
        region: RegionInfo,
        bbox: BBox,
        min_zoom: int,
        max_zoom: int,
        total_tiles: int,
        estimated_bytes: int,
    ) -> Tuple[str, CacheJobStatus]:
        if max_zoom > MAX_ZOOM_LEVEL:
            raise ValueError("Requested max_zoom exceeds allowed MAX_ZOOM_LEVEL")
        job_id = str(uuid.uuid4())
        job = CacheJob(
            job_id, region, bbox, min_zoom, max_zoom, total_tiles, estimated_bytes
        )
        with self._lock:
            self._jobs[job_id] = job
        thread = threading.Thread(target=self._run_job, args=(job,), daemon=True)
        thread.start()
        return job_id, job.to_status()

    def get_status(self, job_id: str) -> Optional[CacheJobStatus]:
        with self._lock:
            job = self._jobs.get(job_id)
        return job.to_status() if job else None

    def _run_job(self, job: CacheJob) -> None:
        logger.info("Starting cache job %s for region %s", job.job_id, job.region.name)
        try:
            self._download_tiles(job)
            if job.status == "running":
                job.status = "completed"
                self._persist_region(job)
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("Cache job %s failed: %s", job.job_id, exc)
            job.status = "failed"
            job.error_message = str(exc)

    def _download_tiles(self, job: CacheJob) -> None:
        client = httpx.Client(timeout=20.0)
        try:
            for z in range(job.min_zoom, job.max_zoom + 1):
                xs, ys = bbox_to_tile_ranges(job.bbox, z)
                for x in xs:
                    for y in ys:
                        if job.status != "running":
                            return
                        tile_path = CACHE_DIR / str(z) / str(x) / f"{y}.pbf"
                        if tile_path.exists():
                            job.skipped_tiles += 1
                            continue
                        can_fit, info = can_fit_on_disk(
                            job.estimated_bytes
                            - job.bytes_written
                            + AVERAGE_TILE_SIZE_BYTES
                        )
                        if not can_fit:
                            job.status = "failed"
                            job.error_message = "Aborting caching: not enough disk space remaining (safety margin reached)."
                            logger.error(
                                "Job %s aborted due to disk space. Free: %s",
                                job.job_id,
                                info.free_bytes,
                            )
                            return
                        tile_path.parent.mkdir(parents=True, exist_ok=True)
                        url = UPSTREAM_TILE_URL_TEMPLATE.format(z=z, x=x, y=y)
                        try:
                            resp = client.get(url)
                            if resp.status_code != 200:
                                job.failed_tiles += 1
                                logger.warning(
                                    "Failed to download tile z=%s x=%s y=%s status=%s",
                                    z,
                                    x,
                                    y,
                                    resp.status_code,
                                )
                                continue
                            data = resp.content
                            with tile_path.open("wb") as f:
                                f.write(data)
                            job.downloaded_tiles += 1
                            job.bytes_written += len(data)
                        except (
                            Exception
                        ) as exc:  # pragma: no cover - network failure handling
                            job.failed_tiles += 1
                            logger.warning(
                                "Error downloading tile z=%s x=%s y=%s: %s",
                                z,
                                x,
                                y,
                                exc,
                            )
            if job.status == "running":
                logger.info(
                    "Completed cache job %s. Downloaded=%s failed=%s skipped=%s",
                    job.job_id,
                    job.downloaded_tiles,
                    job.failed_tiles,
                    job.skipped_tiles,
                )
        finally:
            client.close()

    def _persist_region(self, job: CacheJob) -> None:
        meta = RegionMetadata(
            id=job.job_id,
            name=job.region.name,
            bbox=job.bbox,
            min_zoom=job.min_zoom,
            max_zoom=job.max_zoom,
            total_tiles=job.total_tiles,
            disk_usage_bytes=job.bytes_written,
            created_at=datetime.utcnow(),
        )
        append_metadata(meta)


cache_manager = CacheManager()
