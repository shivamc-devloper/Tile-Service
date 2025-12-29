from typing import List
import json
from datetime import datetime

from config import METADATA_FILE
from models import RegionMetadata


def load_metadata() -> List[RegionMetadata]:
    if not METADATA_FILE.exists():
        return []
    try:
        with METADATA_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []
    items: List[RegionMetadata] = []
    for item in data:
        try:
            items.append(RegionMetadata(**item))
        except Exception:
            continue
    return items


def save_metadata(items: List[RegionMetadata]) -> None:
    serializable = []
    for item in items:
        payload = item.model_dump(mode="json")
        if isinstance(payload.get("created_at"), datetime):
            payload["created_at"] = payload["created_at"].isoformat()
        serializable.append(payload)
    with METADATA_FILE.open("w", encoding="utf-8") as f:
        json.dump(serializable, f, indent=2)


def append_metadata(item: RegionMetadata) -> None:
    items = load_metadata()
    items.append(item)
    save_metadata(items)
