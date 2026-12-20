import time
from typing import Any

ALBUM_BUFFER_TTL_SECONDS = 3600
album_buffer: dict[tuple[int, str], dict[str, Any]] = {}


def cleanup_album_buffer() -> None:
    now = time.monotonic()
    for key, entry in list(album_buffer.items()):
        if now - entry["updated_at"] > ALBUM_BUFFER_TTL_SECONDS:
            album_buffer.pop(key, None)
