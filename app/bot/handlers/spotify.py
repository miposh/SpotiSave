import logging
from html import escape

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message
from aiogram_dialog import DialogManager, StartMode
from fluentogram import TranslatorRunner
from httpx import HTTPError

from app.bot.dialogs.flows.admin.states import AdminSG
from app.bot.dialogs.flows.spotify.states import SpotifySG
from app.bot.filters.dialog_filters import DialogStateGroupFilter
from app.infrastructure.database.models.user import UserModel
from app.services.spotify import (
    SPOTIFY_URL_PREFIX_RE,
    InvalidSpotifyUrl,
    SpotifyDownloadJob,
    SpotifyDownloadQueue,
    SpotifyDownloadService,
    TrackUnavailable,
    parse_spotify_url,
)

logger = logging.getLogger(__name__)
spotify_router = Router(name="spotify")


def _translate_track_error(i18n: TranslatorRunner, error: TrackUnavailable) -> str:
    return i18n.get(f"spotify-error-{error.code}") or str(error)


def _compact_tracks(
    items: list[object], fallback_title: str
) -> list[dict[str, object]]:
    compact: list[dict[str, object]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        raw_title = item.get("title")
        raw_artist = item.get("artist")
        duration = item.get("duration")
        title = str(raw_title).strip() if raw_title else fallback_title
        artist = str(raw_artist).strip() if raw_artist else ""
        compact.append(
            {
                "i": len(compact),
                "title": title,
                "artist": artist,
                "duration": duration,
            }
        )
    return compact


@spotify_router.message(
    F.chat.type == ChatType.PRIVATE,
    ~DialogStateGroupFilter(state_group=AdminSG),
    F.text.regexp(SPOTIFY_URL_PREFIX_RE),
)
async def handle_spotify_link(
    message: Message,
    dialog_manager: DialogManager,
    i18n: TranslatorRunner,
    spotify_downloader: SpotifyDownloadService,
    spotify_queue: SpotifyDownloadQueue,
    default_locale: str,
    user_row: UserModel | None = None,
) -> None:
    try:
        link = parse_spotify_url(message.text or "", allow_collections=True)
    except InvalidSpotifyUrl:
        await message.answer(i18n.spotify.instructions())
        return

    user_id = message.from_user.id if message.from_user else message.chat.id
    locale = (
        user_row.language
        if user_row and user_row.language
        else (
            message.from_user.language_code
            if message.from_user and message.from_user.language_code
            else default_locale
        )
    )

    if not link.is_collection:
        await spotify_queue.enqueue(
            SpotifyDownloadJob(
                chat_id=message.chat.id,
                user_id=user_id,
                locale=locale,
                kind="track",
                title=None,
                items=[],
                track_url=link.url,
            )
        )
        await message.answer(i18n.spotify.preparing())
        return

    loading_msg = await message.answer(i18n.spotify.loading.collection())
    async with spotify_downloader.create_client() as client:
        try:
            collection = await spotify_downloader.get_spotify_items(client, link)
        except TrackUnavailable as error:
            await loading_msg.edit_text(
                escape(_translate_track_error(i18n, error), quote=False)
            )
            return
        except (HTTPError, OSError, ValueError):
            logger.exception("Spotify metadata lookup failed")
            await loading_msg.edit_text(i18n.spotify.metadata.failed())
            return

    tracks = _compact_tracks(collection.items, i18n.spotify.untitled.track())
    if not tracks:
        await loading_msg.edit_text(i18n.spotify.error.no.tracks.found())
        return

    title = collection.title or (
        i18n.spotify.playlist.fallback()
        if link.is_playlist
        else i18n.spotify.album.fallback()
    )

    try:
        await loading_msg.delete()
    except TelegramAPIError:
        pass

    await dialog_manager.start(
        state=SpotifySG.select_tracks,
        data={
            "kind": link.kind,
            "title": title,
            "tracks": tracks,
            "locale": locale,
        },
        mode=StartMode.RESET_STACK,
    )
