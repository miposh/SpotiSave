import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

SpotifyLinkKind = Literal["track", "album", "playlist"]

SPOTIFY_URL_PREFIX_RE = r"^\s*https://open\.spotify\.com/"
_SPOTIFY_PATH_RE = re.compile(
    r"/(?:intl-[a-zA-Z-]+/)?(track|album|playlist)/([A-Za-z0-9]{22})/?"
)


class InvalidSpotifyUrl(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class SpotifyLink:
    kind: SpotifyLinkKind
    identifier: str
    url: str

    @property
    def is_album(self) -> bool:
        return self.kind == "album"

    @property
    def is_playlist(self) -> bool:
        return self.kind == "playlist"

    @property
    def is_collection(self) -> bool:
        return self.kind in {"album", "playlist"}


def parse_spotify_url(
    value: str, *, allow_collections: bool = False
) -> SpotifyLink:
    parsed = urlsplit(value.strip())
    match = _SPOTIFY_PATH_RE.fullmatch(parsed.path)
    if parsed.scheme != "https" or parsed.netloc != "open.spotify.com" or not match:
        raise InvalidSpotifyUrl("Нужна публичная HTTPS-ссылка Spotify.")

    kind: SpotifyLinkKind = match.group(1)  # type: ignore[assignment]
    identifier = match.group(2)
    if kind != "track" and not allow_collections:
        raise InvalidSpotifyUrl("Нужна ссылка Spotify на отдельный трек.")

    return SpotifyLink(
        kind=kind,
        identifier=identifier,
        url=f"https://open.spotify.com/{kind}/{identifier}",
    )


def spotify_url(value: str, *, allow_collections: bool = False) -> str:
    return parse_spotify_url(value, allow_collections=allow_collections).url


def spotify_track_url(value: str) -> str:
    return spotify_url(value)
