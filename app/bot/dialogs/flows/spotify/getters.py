from html import escape

from aiogram_dialog import DialogManager
from fluentogram import TranslatorRunner

SEARCH_THRESHOLD = 8
MAX_BUTTON_LABEL_LEN = 48


def filter_tracks(tracks: list[dict], query: str) -> list[dict]:
    needle = query.strip().lower()
    if not needle:
        return tracks
    result: list[dict] = []
    for track in tracks:
        idx = int(track.get("i", 0)) + 1
        title = str(track.get("title") or "")
        artist = str(track.get("artist") or "")
        haystack = f"{idx:02d} {artist} {title}".lower()
        if needle in haystack:
            result.append(track)
    return result


def format_track_button(track: dict, selected: set[int]) -> str:
    idx = int(track.get("i", 0))
    prefix = "✓ " if idx in selected else ""
    artist = str(track.get("artist") or "").strip()
    title = str(track.get("title") or "").strip()
    body = f"{artist} — {title}" if artist else title
    label = f"{prefix}{idx + 1:02d}. {body}"
    if len(label) > MAX_BUTTON_LABEL_LEN:
        return label[: MAX_BUTTON_LABEL_LEN - 1].rstrip() + "…"
    return label


async def get_track_picker(
    dialog_manager: DialogManager,
    i18n: TranslatorRunner,
    **kwargs,
) -> dict:
    data = dialog_manager.dialog_data
    tracks: list[dict] = data.get("tracks") or []
    selected_set = {int(idx) for idx in (data.get("selected") or [])}
    search_query = str(data.get("search_query") or "").strip()
    kind = str(data.get("kind") or "album")
    fallback_title = (
        i18n.spotify.playlist.fallback()
        if kind == "playlist"
        else i18n.spotify.album.fallback()
    )
    title = str(data.get("title") or fallback_title)

    filtered = filter_tracks(tracks, search_query)
    visible_tracks = [
        (str(track["i"]), format_track_button(track, selected_set))
        for track in filtered
    ]

    total = len(tracks)
    selected_count = len(selected_set)

    lines = [
        f"<b>{escape(title, quote=False)}</b>",
        i18n.spotify.picker.summary(total=total, selected=selected_count),
    ]
    if search_query:
        lines.append(
            i18n.spotify.picker.search.active(
                query=escape(search_query, quote=False),
                found=len(filtered),
            )
        )
    if not filtered:
        lines.append(i18n.spotify.picker.no.matches())
    else:
        lines.append(i18n.spotify.picker.hint())

    download_button = (
        i18n.spotify.picker.download.selected(count=selected_count)
        if selected_count > 0
        else i18n.spotify.picker.download.all(count=total)
    )

    return {
        "header_text": "\n".join(lines),
        "visible_tracks": visible_tracks,
        "has_visible": bool(visible_tracks),
        "has_selected": selected_count > 0,
        "show_search": total > SEARCH_THRESHOLD or bool(search_query),
        "has_search": bool(search_query),
        "download_button": download_button,
        "select_all_label": i18n.spotify.picker.select.all(),
        "clear_selection_label": i18n.spotify.picker.clear(),
        "search_label": i18n.spotify.picker.search.btn(),
        "reset_search_label": i18n.spotify.picker.search.reset(),
        "cancel_label": i18n.spotify.picker.cancel(),
    }


async def get_search_prompt(
    dialog_manager: DialogManager,
    i18n: TranslatorRunner,
    **kwargs,
) -> dict:
    return {
        "search_prompt": i18n.spotify.picker.search.prompt(),
        "back_label": i18n.spotify.picker.back(),
    }
