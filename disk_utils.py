import shutil
from typing import Tuple

from config import BASE_DIR, DISK_SAFETY_MARGIN
from models import DiskSpaceInfo


def get_disk_usage() -> DiskSpaceInfo:
    usage = shutil.disk_usage(BASE_DIR)
    safety_free = int(usage.free * DISK_SAFETY_MARGIN)
    return DiskSpaceInfo(
        total_bytes=usage.total,
        used_bytes=usage.used,
        free_bytes=usage.free,
        safety_free_bytes=safety_free,
    )


def can_fit_on_disk(estimated_bytes: int) -> Tuple[bool, DiskSpaceInfo]:
    info = get_disk_usage()
    can_fit = estimated_bytes <= info.safety_free_bytes
    return can_fit, info
