import math
from typing import Dict, Tuple, Iterable

from models import BBox
from config import WEBMERCATOR_MAX_LAT


def clamp_lat(lat: float) -> float:
    if lat > WEBMERCATOR_MAX_LAT:
        return WEBMERCATOR_MAX_LAT
    if lat < -WEBMERCATOR_MAX_LAT:
        return -WEBMERCATOR_MAX_LAT
    return lat


def lonlat_to_tile(lon: float, lat: float, zoom: int) -> Tuple[int, int]:
    lat = clamp_lat(lat)
    n = 2**zoom
    x = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    y = (
        (1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi)
        / 2.0
        * n
    )
    return int(x), int(y)


def bbox_to_tile_ranges(bbox: BBox, zoom: int) -> Tuple[Iterable[int], Iterable[int]]:
    min_lon = max(bbox.min_lon, -180.0)
    max_lon = min(bbox.max_lon, 180.0)
    min_lat = clamp_lat(bbox.min_lat)
    max_lat = clamp_lat(bbox.max_lat)
    if max_lon < min_lon or max_lat < min_lat:
        raise ValueError("Invalid bounding box")
    n = 2**zoom
    x_min, y_south = lonlat_to_tile(min_lon, min_lat, zoom)
    x_max, y_north = lonlat_to_tile(max_lon, max_lat, zoom)
    x_min = max(0, min(n - 1, x_min))
    x_max = max(0, min(n - 1, x_max))
    y_min = min(y_north, y_south)
    y_max = max(y_north, y_south)
    y_min = max(0, min(n - 1, y_min))
    y_max = max(0, min(n - 1, y_max))
    return range(x_min, x_max + 1), range(y_min, y_max + 1)


def count_tiles_for_bbox(
    bbox: BBox, min_zoom: int, max_zoom: int
) -> Tuple[int, Dict[int, int]]:
    total = 0
    per_zoom: Dict[int, int] = {}
    for z in range(min_zoom, max_zoom + 1):
        xs, ys = bbox_to_tile_ranges(bbox, z)
        # xs and ys are ranges; len() works directly and avoids creating large lists
        count = len(xs) * len(ys)
        per_zoom[z] = count
        total += count
    return total, per_zoom


def estimate_bytes(total_tiles: int, average_tile_size_bytes: int) -> int:
    return max(0, int(total_tiles) * int(average_tile_size_bytes))
