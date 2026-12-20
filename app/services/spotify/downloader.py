"""Resolve a Spotify track, album, or playlist to MP3 files via HTTP catalogs."""

import re
import unicodedata
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.config.models import SpotifyConfig
from app.services.spotify.links import SpotifyLink, SpotifyLinkKind, parse_spotify_url

AlbumDownloads = dict[tuple[str, frozenset[str]], set[tuple[int, str]]]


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


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def artist_names(text: str) -> set[str]:
    return {normalize(artist) for artist in text.split(",") if artist.strip()}


class SpotifyDownloadService:
    def __init__(self, config: SpotifyConfig | None = None) -> None:
        self.config = config or SpotifyConfig()
        self._track_catalog_url = self.config.track_catalog_url
        self._track_catalog_host = urlsplit(self._track_catalog_url).netloc
        self._album_catalog_url = self.config.album_catalog_url.rstrip("/")
        self._album_catalog_host = urlsplit(self._album_catalog_url).netloc
        self._album_dl_host_re = re.compile(
            rf"dl[\w-]*\.{re.escape(self._album_catalog_host)}"
        )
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
        return httpx.AsyncClient(timeout=self.config.http_timeout)

    def _catalog_url(self, href: str, pattern: str) -> str | None:
        url = urlsplit(urljoin(self._track_catalog_url, href))
        if (
            url.scheme == "https"
            and url.netloc == self._track_catalog_host
            and re.fullmatch(pattern, url.path)
        ):
            return url.geturl()
        return None

    async def find_download(
        self, client: httpx.AsyncClient, title: str, artist: str, duration: float
    ) -> str:
        response = await client.post(
            self._track_catalog_url,
            data={
                "do": "search",
                "subaction": "search",
                "story": f"{artist.split(',')[0].strip()} {title}",
            },
        )
        response.raise_for_status()
        results = BeautifulSoup(response.text, "html.parser")
        pages: set[str] = set()
        for row in results.select("#dle-content a.short[href]"):
            row_title = row.select_one(".short-title")
            row_artist = row.select_one(".short-artist")
            if not row_title or not row_artist:
                continue
            if normalize(row_title.get_text(strip=True)) != normalize(title):
                continue
            if artist_names(row_artist.get_text(strip=True)) != artist_names(artist):
                continue
            href = self._catalog_url(str(row["href"]), r"/\d+-[^/]+\.html")
            if href:
                pages.add(href)

        if len(pages) != 1:
            raise TrackUnavailable(
                "no-catalog-match",
                "В каталоге нет однозначного совпадения по названию и исполнителям.",
            )

        page = await client.get(pages.pop())
        page.raise_for_status()
        soup = BeautifulSoup(page.text, "html.parser")
        article = soup.select_one("#dle-content article.full")
        if not article:
            raise TrackUnavailable(
                "no-track-page",
                "Каталог не вернул страницу трека.",
            )
        details = article.select_one(".finfo")
        seconds = re.search(
            r"Длительность:\s*(\d+):([0-5]\d)",
            details.get_text(" ") if details else "",
        )
        if not seconds or abs(int(seconds[1]) * 60 + int(seconds[2]) - duration) > 2:
            raise TrackUnavailable(
                "duration-mismatch",
                "Длительность файла в каталоге не совпала с метаданными Spotify.",
            )
        link = article.select_one("a[download][href]")
        direct = (
            self._catalog_url(str(link["href"]), r"/uploads/music/.+\.mp3")
            if link
            else None
        )
        if not direct:
            raise TrackUnavailable(
                "no-mp3-link",
                "Каталог не опубликовал ссылку для скачивания MP3.",
            )
        return direct

    async def find_album_downloads(
        self, client: httpx.AsyncClient, title: str, artist: str
    ) -> AlbumDownloads:
        response = await client.get(
            f"{self._album_catalog_url}/search",
            params={"q": title, "artist": "3"},
        )
        redirect = response.next_request
        if (
            redirect
            and redirect.url.scheme == "https"
            and redirect.url.host == self._album_catalog_host
        ):
            response = await client.send(redirect)
        response.raise_for_status()
        results = BeautifulSoup(response.text, "html.parser")
        album_paths: set[str] = set()
        expected_label = normalize(f"{artist} - {title}")
        for link in results.select("ul.plateItems a[href]"):
            label = link.select_one(".title")
            url = urlsplit(urljoin(self._album_catalog_url, str(link["href"])))
            if (
                label
                and normalize(label.get_text(" ", strip=True)) == expected_label
                and url.scheme == "https"
                and url.netloc == self._album_catalog_host
                and re.fullmatch(r"/collections-albums/[\w-]+", url.path)
            ):
                album_paths.add(url.geturl())
        if len(album_paths) != 1:
            return {}

        page = await client.get(album_paths.pop())
        page.raise_for_status()
        soup = BeautifulSoup(page.text, "html.parser")
        downloads: AlbumDownloads = {}
        for row in soup.select("ul.mainSongs > li.item[data-duration]"):
            track = row.select_one(".desc .track")
            performer = row.select_one(".desc .artist")
            audio = row.select_one(".play[data-url]")
            duration = str(row["data-duration"])
            if (
                not track
                or not performer
                or not audio
                or not re.fullmatch(r"[0-9]+", duration)
            ):
                continue
            url = urlsplit(str(audio["data-url"]))
            if url.scheme == "https" and self._album_dl_host_re.fullmatch(url.netloc):
                key = (
                    normalize(track.get_text(strip=True)),
                    frozenset(artist_names(performer.get_text(strip=True))),
                )
                downloads.setdefault(key, set()).add((int(duration), url.geturl()))
        return downloads

    async def get_spotify_items(
        self, client: httpx.AsyncClient, link: SpotifyLink | str
    ) -> SpotifyCollection:
        parsed = (
            link
            if isinstance(link, SpotifyLink)
            else parse_spotify_url(link, allow_collections=True)
        )
        response = await client.get(
            self.config.metadata_url, params={"url": parsed.url}
        )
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

    async def download_item(
        self,
        client: httpx.AsyncClient,
        item: object,
        output_dir: Path,
        *,
        prefix: str = "",
        album_downloads: AlbumDownloads | None = None,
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

        candidates = (album_downloads or {}).get(
            (normalize(title), frozenset(artist_names(artist))), set()
        )
        matches = {url for seconds, url in candidates if abs(seconds - duration) <= 2}
        direct = (
            matches.pop()
            if len(matches) == 1
            else await self.find_download(client, title, artist, duration)
        )

        name = (
            re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", f"{artist} - {title}").strip(" .")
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
                    "Ссылка каталога вернула страницу вместо MP3.",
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
                                    "Ссылка каталога вернула файл без заголовка MP3.",
                                )
                        file.write(chunk)
                    if len(header) < 3:
                        raise TrackUnavailable(
                            "empty-audio",
                            "Ссылка каталога вернула пустой или неполный файл.",
                        )
                except BaseException:
                    file.close()
                    path.unlink(missing_ok=True)
                    raise
        return DownloadedTrack(
            path=path,
            title=title.strip(),
            artist=artist.strip(),
            duration=round(duration),
        )

    async def download_track(
        self, track_url: str, output_dir: Path
    ) -> DownloadedTrack:
        link = parse_spotify_url(track_url)
        async with self.create_client() as client:
            collection = await self.get_spotify_items(client, link)
            return await self.download_item(client, collection.items[0], output_dir)
