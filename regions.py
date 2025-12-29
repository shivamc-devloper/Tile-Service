from typing import Dict, List
import json
from pathlib import Path

from config import DATA_DIR, WEBMERCATOR_MAX_LAT
from models import BBox, RegionInfo, RegionSearchRequest


REGIONS_FILE = DATA_DIR / "regions.json"


def _load_regions_raw() -> List[dict]:
    if not REGIONS_FILE.exists():
        return []
    try:
        with REGIONS_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []
    if isinstance(data, dict) and "regions" in data:
        items = data.get("regions")
        return items if isinstance(items, list) else []
    if isinstance(data, list):
        return data
    return []


def _bbox_from_any(obj) -> BBox:
    if isinstance(obj, dict) and {"min_lon", "min_lat", "max_lon", "max_lat"}.issubset(
        obj.keys()
    ):
        return BBox(**obj)
    if isinstance(obj, list) and len(obj) == 4:
        return BBox(min_lon=obj[0], min_lat=obj[1], max_lon=obj[2], max_lat=obj[3])
    raise ValueError("Invalid bbox format")


def load_named_regions() -> Dict[str, RegionInfo]:
    items = _load_regions_raw()
    result: Dict[str, RegionInfo] = {}
    for item in items:
        try:
            name = item.get("name") or ""
            if not name:
                continue
            bbox = _bbox_from_any(item.get("bbox"))
            rid = item.get("id") or name.lower().replace(" ", "-")
            rtype = item.get("type")
            region = RegionInfo(id=rid, name=name, bbox=bbox, type=rtype)
            result[name.lower()] = region
        except Exception:
            continue
    if "world" not in result:
        bbox = BBox(
            min_lon=-180.0,
            min_lat=-WEBMERCATOR_MAX_LAT,
            max_lon=180.0,
            max_lat=WEBMERCATOR_MAX_LAT,
        )
        result["world"] = RegionInfo(id="world", name="World", bbox=bbox, type="global")
    return result


def search_region(req: RegionSearchRequest) -> List[RegionInfo]:
    if req.bbox is not None:
        name = req.query or req.name or "Custom region"
        return [RegionInfo(id=None, name=name, bbox=req.bbox)]
    query = (req.query or "").strip().lower()
    if not query:
        return []
    regions = load_named_regions()
    matches: List[RegionInfo] = []
    for key, region in regions.items():
        if query in key or query in region.name.lower():
            matches.append(region)
        if len(matches) >= req.max_results:
            break
    return matches
