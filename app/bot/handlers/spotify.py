import asyncio
import logging
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.types import FSInputFile, Message
from fluentogram import TranslatorRunner
from httpx import HTTPError

from app.bot.dialogs.flows.admin.states import AdminSG
from app.bot.filters.dialog_filters import DialogStateGroupFilter
from app.services.spotify import (
    SPOTIFY_URL_PREFIX_RE,
    DownloadedTrack,
    DownloadSlotBusy,
    InvalidSpotifyUrl,
    SpotifyDownloadService,
    TrackUnavailable,
    parse_spotify_url,
)

logger = logging.getLogger(__name__)
spotify_router = Router(name="spotify")


def _translate_track_error(i18n: TranslatorRunner, error: TrackUnavailable) -> str:
    return i18n.get(f"spotify-error-{error.code}") or str(error)


async def _send_audio_with_retry(
    message: Message, track: DownloadedTrack
) -> None:
    audio = FSInputFile(track.path)
    for attempt in range(2):
        try:
            await message.answer_audio(
                audio=audio,
                title=track.title,
                performer=track.artist,
                duration=track.duration,
            )
            return
        except TelegramRetryAfter as error:
            if attempt == 1:
                raise
            await asyncio.sleep(error.retry_after)


@spotify_router.message(
    F.chat.type == ChatType.PRIVATE,
    ~DialogStateGroupFilter(state_group=AdminSG),
    F.text.regexp(SPOTIFY_URL_PREFIX_RE),
)
async def handle_spotify_link(
    message: Message,
    i18n: TranslatorRunner,
    spotify_downloader: SpotifyDownloadService,
) -> None:
    try:
        link = parse_spotify_url(message.text or "", allow_collections=True)
    except InvalidSpotifyUrl:
        await message.answer(i18n.spotify.instructions())
        return

    user_id = message.from_user.id if message.from_user else message.chat.id
    try:
        async with spotify_downloader.acquire_slot(user_id=user_id):
            await message.answer(i18n.spotify.preparing())
            async with spotify_downloader.create_client() as client:
                try:
                    collection = await spotify_downloader.get_spotify_items(
                        client, link
                    )
                except TrackUnavailable as error:
                    await message.answer(
                        escape(_translate_track_error(i18n, error), quote=False)
                    )
                    return
                except (HTTPError, OSError, ValueError):
                    logger.exception("Spotify metadata lookup failed")
                    await message.answer(i18n.spotify.metadata.failed())
                    return

                album_downloads = {}
                if link.is_collection:
                    title = collection.title or (
                        i18n.spotify.playlist.fallback()
                        if link.is_playlist
                        else i18n.spotify.album.fallback()
                    )
                    await message.answer(
                        i18n.spotify.collection.start(
                            title=escape(title, quote=False),
                            count=len(collection.items),
                        )
                    )
                    if link.is_album and collection.artist:
                        try:
                            album_downloads = (
                                await spotify_downloader.find_album_downloads(
                                    client, title, collection.artist
                                )
                            )
                        except (HTTPError, ValueError):
                            logger.warning("Album catalog lookup failed")

                missing: list[str] = []
                total = len(collection.items)
                width = max(2, len(str(total)))
                for number, item in enumerate(collection.items, start=1):
                    try:
                        with TemporaryDirectory(prefix="spotsaver-bot-") as temp_dir:
                            prefix = (
                                f"{number:0{width}d} - " if link.is_collection else ""
                            )
                            track = await spotify_downloader.download_item(
                                client,
                                item,
                                Path(temp_dir),
                                prefix=prefix,
                                album_downloads=album_downloads,
                            )
                            await _send_audio_with_retry(message, track)
                        continue
                    except TrackUnavailable as error:
                        reason = _translate_track_error(i18n, error)
                    except (HTTPError, OSError, ValueError):
                        logger.exception("HTTP audio download failed")
                        reason = i18n.spotify.download.failed()
                    except TelegramAPIError:
                        logger.exception("Telegram audio upload failed")
                        reason = i18n.spotify.upload.failed()

                    if not link.is_collection:
                        await message.answer(escape(reason, quote=False))
                        return
                    raw_name = (
                        item.get("title")
                        if isinstance(item, dict)
                        else None
                    )
                    name = str(raw_name) if raw_name else i18n.spotify.untitled.track()
                    missing.append(
                        f"{number:02d}. {escape(name[:120], quote=False)} — "
                        f"{escape(reason, quote=False)}"
                    )

                if link.is_collection:
                    await message.answer(
                        i18n.spotify.collection.done(
                            downloaded=total - len(missing),
                            total=total,
                        )
                    )
                    missing_header = i18n.spotify.missing.header()
                    for start in range(0, len(missing), 10):
                        chunk = "\n".join(missing[start : start + 10])
                        await message.answer(f"{missing_header}\n{chunk}")
    except DownloadSlotBusy:
        await message.answer(i18n.spotify.busy())
