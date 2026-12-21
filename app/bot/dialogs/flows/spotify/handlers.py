from html import escape

from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message
from aiogram_dialog import DialogManager, ShowMode
from aiogram_dialog.widgets.input import ManagedTextInput
from aiogram_dialog.widgets.kbd import Button, Select
from fluentogram import TranslatorRunner

from app.bot.dialogs.flows.spotify.getters import filter_tracks
from app.bot.dialogs.flows.spotify.states import SpotifySG
from app.services.spotify import SpotifyDownloadJob, SpotifyDownloadQueue


async def on_spotify_dialog_start(
    start_data: dict | None, dialog_manager: DialogManager
) -> None:
    payload = start_data or {}
    dialog_manager.dialog_data["kind"] = payload.get("kind") or "album"
    dialog_manager.dialog_data["title"] = payload.get("title")
    dialog_manager.dialog_data["tracks"] = list(payload.get("tracks") or [])
    dialog_manager.dialog_data["locale"] = payload.get("locale") or "ru"
    dialog_manager.dialog_data["selected"] = []
    dialog_manager.dialog_data["search_query"] = ""


async def on_track_toggled(
    callback: CallbackQuery,
    widget: Select,
    dialog_manager: DialogManager,
    item_id: str,
) -> None:
    idx = int(item_id)
    selected = list(dialog_manager.dialog_data.get("selected") or [])
    if idx in selected:
        selected.remove(idx)
    else:
        selected.append(idx)
    dialog_manager.dialog_data["selected"] = selected
    await callback.answer()


async def on_select_all_visible(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    tracks: list[dict] = dialog_manager.dialog_data.get("tracks") or []
    query = str(dialog_manager.dialog_data.get("search_query") or "")
    visible = filter_tracks(tracks, query)
    selected = set(dialog_manager.dialog_data.get("selected") or [])
    for track in visible:
        selected.add(int(track["i"]))
    dialog_manager.dialog_data["selected"] = sorted(selected)
    await callback.answer()


async def on_clear_selection(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    dialog_manager.dialog_data["selected"] = []
    await callback.answer()


async def on_reset_search(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    dialog_manager.dialog_data["search_query"] = ""
    scroll = dialog_manager.find("spotify_tracks_scroll")
    if scroll is not None:
        await scroll.set_page(0)
    await callback.answer()


async def on_search_submitted(
    message: Message,
    widget: ManagedTextInput[str],
    dialog_manager: DialogManager,
    query: str,
) -> None:
    dialog_manager.dialog_data["search_query"] = query.strip()
    scroll = dialog_manager.find("spotify_tracks_scroll")
    if scroll is not None:
        await scroll.set_page(0)
    await dialog_manager.switch_to(SpotifySG.select_tracks)


async def on_search_back(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    await callback.answer()
    await dialog_manager.switch_to(
        SpotifySG.select_tracks, show_mode=ShowMode.DELETE_AND_SEND
    )


async def on_cancel_picker(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    await callback.answer()
    try:
        await callback.message.delete()
    except TelegramAPIError:
        pass
    await dialog_manager.done(show_mode=ShowMode.NO_UPDATE)


async def on_download_selected(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    data = dialog_manager.dialog_data
    tracks: list[dict] = data.get("tracks") or []
    selected_set = {int(idx) for idx in (data.get("selected") or [])}
    chosen = (
        [track for track in tracks if int(track["i"]) in selected_set]
        if selected_set
        else list(tracks)
    )
    if not chosen:
        await callback.answer()
        return

    queue: SpotifyDownloadQueue = dialog_manager.middleware_data["spotify_queue"]
    i18n: TranslatorRunner = dialog_manager.middleware_data["i18n"]
    kind = str(data.get("kind") or "album")
    fallback_title = (
        i18n.spotify.playlist.fallback()
        if kind == "playlist"
        else i18n.spotify.album.fallback()
    )
    title = str(data.get("title") or fallback_title)
    locale = str(data.get("locale") or "ru")

    job_items = [
        {
            "title": track.get("title"),
            "artist": track.get("artist"),
            "duration": track.get("duration"),
        }
        for track in chosen
    ]
    await queue.enqueue(
        SpotifyDownloadJob(
            chat_id=callback.message.chat.id,
            user_id=callback.from_user.id,
            locale=locale,
            kind=kind,
            title=title,
            items=job_items,
        )
    )

    await callback.answer()
    try:
        await callback.message.delete()
    except TelegramAPIError:
        pass
    await callback.message.answer(
        i18n.spotify.collection.queued(
            title=escape(title, quote=False),
            count=len(job_items),
        )
    )
    await dialog_manager.done(show_mode=ShowMode.NO_UPDATE)
