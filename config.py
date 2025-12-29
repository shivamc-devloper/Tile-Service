from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = BASE_DIR / "tile_cache"
METADATA_FILE = BASE_DIR / "cache_metadata.json"

STATIC_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

UPSTREAM_TILE_URL_TEMPLATE = os.getenv(
    "UPSTREAM_TILE_URL_TEMPLATE",
    "https://example.com/tiles/{z}/{x}/{y}.pbf",
)
MAX_ZOOM_LEVEL = int(os.getenv("MAX_ZOOM_LEVEL", "16"))
AVERAGE_TILE_SIZE_BYTES = int(os.getenv("AVERAGE_TILE_SIZE_BYTES", "25000"))
DISK_SAFETY_MARGIN = float(os.getenv("DISK_SAFETY_MARGIN", "0.9"))
WEBMERCATOR_MAX_LAT = 85.05112878
NOMINATIM_BASE_URL = os.getenv(
    "NOMINATIM_BASE_URL",
    "https://nominatim.openstreetmap.org/search",
)
NOMINATIM_USER_AGENT = os.getenv(
    "NOMINATIM_USER_AGENT",
    "tile-cache-service/1.0",
)
