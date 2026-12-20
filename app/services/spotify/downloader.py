"""Resolve a Spotify track, album, or playlist to MP3 files via SpotSaver HTTP API."""

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.config.models import SpotifyConfig
from app.services.spotify.links import SpotifyLink, SpotifyLinkKind, parse_spotify_url


class TrackUnavailable(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class DownloadSlotBusy(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class SpotifyCollection:
    kind: SpotifyLinkKind
    title: str | None
    artist: str
    items: list[object]


@dataclass(frozen=True, slots=True)
class DownloadedTrack:
    path: Path
    title: str
    artist: str
    duration: int


class SpotifyDownloadService:
    def __init__(self, config: SpotifyConfig | None = None) -> None:
        self.config = config or SpotifyConfig()
        self._base_url = self.config.spotsaver_base_url.rstrip("/")
        self._metadata_url = f"{self._base_url}/api/spotify/"
        self._get_id_url = f"{self._base_url}/api/get-id/"
        self._download_url = f"{self._base_url}/api/download/"
        self._headers = {
            "accept": "*/*",
            "accept-language": "en-US,en;q=0.9,ru;q=0.8",
            "origin": self._base_url,
            "referer": f"{self._base_url}/results/",
            "user-agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        }
        self._active_count = 0
        self._active_users: set[int] = set()

    @asynccontextmanager
    async def acquire_slot(self, user_id: int | None = None) -> AsyncIterator[None]:
        if user_id is not None and user_id in self._active_users:
            raise DownloadSlotBusy("user")
        if self._active_count >= self.config.max_concurrent_downloads:
            raise DownloadSlotBusy("global")

        self._active_count += 1
        if user_id is not None:
            self._active_users.add(user_id)
        try:
            yield
        finally:
            self._active_count -= 1
            if user_id is not None:
                self._active_users.discard(user_id)

    def create_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self.config.http_timeout,
            headers=self._headers,
            follow_redirects=True,
        )

    async def get_spotify_items(
        self, client: httpx.AsyncClient, link: SpotifyLink | str
    ) -> SpotifyCollection:
        parsed = (
            link
            if isinstance(link, SpotifyLink)
            else parse_spotify_url(link, allow_collections=True)
        )
        response = await client.get(self._metadata_url, params={"url": parsed.url})
        if parsed.is_playlist and response.is_error:
            try:
                error = response.json()
            except ValueError:
                error = None
            if response.status_code in (403, 404) or (
                isinstance(error, dict)
                and error.get("error")
                in (
                    "This Spotify content is private, restricted, or unavailable.",
                    "Spotify content not found (404 pageProps)",
                )
            ):
                raise TrackUnavailable(
                    "private-playlist",
                    "Список треков этого плейлиста недоступен без входа. "
                    "Пришлите ссылку на публичный плейлист Spotify.",
                )
        response.raise_for_status()
        metadata = response.json()
        items = metadata.get("items") if isinstance(metadata, dict) else None
        if (
            not isinstance(items, list)
            or not items
            or metadata.get("type") != parsed.kind
        ):
            raise TrackUnavailable(
                "no-tracks-found",
                "Сервис метаданных не нашёл треки по ссылке Spotify.",
            )
        if parsed.kind == "track" and len(items) != 1:
            raise TrackUnavailable(
                "not-single-track",
                "Сервис метаданных не вернул один трек.",
            )
        meta = metadata.get("meta")
        title = meta.get("title") if isinstance(meta, dict) else None
        artist = meta.get("artist") if isinstance(meta, dict) else None
        return SpotifyCollection(
            kind=parsed.kind,
            title=title if isinstance(title, str) and title else None,
            artist=artist if isinstance(artist, str) else "",
            items=items,
        )

    async def resolve_video_id(
        self,
        client: httpx.AsyncClient,
        title: str,
        artist: str,
        duration: float,
    ) -> tuple[str, list[str]]:
        response = await client.post(
            self._get_id_url,
            json={
                "title": title,
                "artist": artist,
                "duration": round(duration),
            },
        )
        response.raise_for_status()
        data = response.json()
        video_id = data.get("videoId") if isinstance(data, dict) else None
        if not isinstance(data, dict) or not data.get("success") or not isinstance(
            video_id, str
        ) or not video_id.strip():
            raise TrackUnavailable(
                "video-not-found",
                "SpotSaver не нашёл аудиоисточник для этого трека.",
            )
        raw_candidates = data.get("candidateIds")
        candidates = (
            [c for c in raw_candidates if isinstance(c, str) and c.strip()]
            if isinstance(raw_candidates, list)
            else []
        )
        return video_id.strip(), candidates

    async def resolve_download_url(
        self,
        client: httpx.AsyncClient,
        video_id: str,
        candidate_ids: list[str],
        title: str,
        artist: str,
    ) -> str:
        response = await client.post(
            self._download_url,
            json={
                "videoId": video_id,
                "candidateIds": candidate_ids,
                "format": "mp3",
                "title": f"{title} - {artist}",
                "licenseKey": None,
            },
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or not data.get("success"):
            raise TrackUnavailable(
                "download-link-missing",
                "SpotSaver не смог подготовить MP3 для этого трека.",
            )
        direct = data.get("downloadUrl") or data.get("mediaUrl") or data.get("url")
        if not isinstance(direct, str) or not direct.strip():
            raise TrackUnavailable(
                "download-link-missing",
                "SpotSaver не вернул ссылку для скачивания MP3.",
            )
        parsed = urlsplit(direct.strip())
        if parsed.scheme != "https" or not parsed.netloc:
            raise TrackUnavailable(
                "download-link-missing",
                "SpotSaver вернул некорректную ссылку для скачивания MP3.",
            )
        return direct.strip()

    async def download_item(
        self,
        client: httpx.AsyncClient,
        item: object,
        output_dir: Path,
        *,
        prefix: str = "",
    ) -> DownloadedTrack:
        if not isinstance(item, dict):
            raise TrackUnavailable(
                "invalid-item-format",
                "Сервис метаданных вернул неизвестный формат трека.",
            )
        title = item.get("title")
        artist = item.get("artist")
        duration = item.get("duration")
        if (
            not isinstance(title, str)
            or not title.strip()
            or not isinstance(artist, str)
            or not artist.strip()
        ):
            raise TrackUnavailable(
                "missing-track-metadata",
                "У трека нет названия или исполнителя.",
            )
        if not isinstance(duration, (int, float)) or not 0 < duration < 36_000:
            raise TrackUnavailable(
                "invalid-duration",
                "Не удалось определить длительность трека.",
            )

        clean_title = title.strip()
        clean_artist = artist.strip()
        video_id, candidate_ids = await self.resolve_video_id(
            client, clean_title, clean_artist, duration
        )
        direct = await self.resolve_download_url(
            client, video_id, candidate_ids, clean_title, clean_artist
        )

        name = (
            re.sub(
                r'[<>:"/\\|?*\x00-\x1f]', "_", f"{clean_artist} - {clean_title}"
            ).strip(" .")
            or "track"
        )
        path = output_dir / f"{prefix}{name[:120]}.mp3"
        async with client.stream("GET", direct) as audio:
            audio.raise_for_status()
            content_type = (
                audio.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            )
            if content_type not in {
                "audio/mpeg",
                "audio/mp3",
                "application/octet-stream",
            }:
                raise TrackUnavailable(
                    "invalid-content-type",
                    "Сервис вернул страницу вместо MP3.",
                )
            size = 0
            header = bytearray()
            with path.open("xb") as file:
                try:
                    async for chunk in audio.aiter_bytes(chunk_size=65_536):
                        size += len(chunk)
                        if size > self.config.max_audio_size:
                            raise TrackUnavailable(
                                "file-too-large",
                                "MP3 превышает лимит загрузки бота в 50 МБ.",
                            )
                        if len(header) < 3:
                            header.extend(chunk[: 3 - len(header)])
                            if len(header) == 3 and not (
                                header == b"ID3"
                                or (header[0] == 0xFF and header[1] & 0xE0 == 0xE0)
                            ):
                                raise TrackUnavailable(
                                    "invalid-mp3-header",
                                    "Сервис вернул файл без заголовка MP3.",
                                )
                        file.write(chunk)
                    if len(header) < 3:
                        raise TrackUnavailable(
                            "empty-audio",
                            "Сервис вернул пустой или неполный файл.",
                        )
                except BaseException:
                    file.close()
                    path.unlink(missing_ok=True)
                    raise
        return DownloadedTrack(
            path=path,
            title=clean_title,
            artist=clean_artist,
            duration=round(duration),
        )

    async def download_track(
        self, track_url: str, output_dir: Path
    ) -> DownloadedTrack:
        link = parse_spotify_url(track_url)
        async with self.create_client() as client:
            collection = await self.get_spotify_items(client, link)
            return await self.download_item(client, collection.items[0], output_dir)
