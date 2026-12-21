import operator

from aiogram_dialog import Dialog, Window
from aiogram_dialog.widgets.input import TextInput
from aiogram_dialog.widgets.kbd import (
    Button,
    Row,
    ScrollingGroup,
    Select,
    SwitchTo,
)
from aiogram_dialog.widgets.text import Format

from app.bot.dialogs.flows.spotify.getters import (
    get_search_prompt,
    get_track_picker,
)
from app.bot.dialogs.flows.spotify.handlers import (
    on_cancel_picker,
    on_clear_selection,
    on_download_selected,
    on_reset_search,
    on_search_back,
    on_search_submitted,
    on_select_all_visible,
    on_spotify_dialog_start,
    on_track_toggled,
)
from app.bot.dialogs.flows.spotify.states import SpotifySG

spotify_dialog = Dialog(
    Window(
        Format("{header_text}"),
        ScrollingGroup(
            Select(
                Format("{item[1]}"),
                id="spotify_track_select",
                item_id_getter=operator.itemgetter(0),
                items="visible_tracks",
                on_click=on_track_toggled,
            ),
            id="spotify_tracks_scroll",
            width=1,
            height=8,
            hide_on_single_page=True,
            when="has_visible",
        ),
        Row(
            Button(
                Format("{select_all_label}"),
                id="spotify_select_all",
                on_click=on_select_all_visible,
                when="has_visible",
            ),
            Button(
                Format("{clear_selection_label}"),
                id="spotify_clear_selection",
                on_click=on_clear_selection,
                when="has_selected",
            ),
        ),
        Row(
            SwitchTo(
                Format("{search_label}"),
                id="spotify_open_search",
                state=SpotifySG.search,
                when="show_search",
            ),
            Button(
                Format("{reset_search_label}"),
                id="spotify_reset_search",
                on_click=on_reset_search,
                when="has_search",
            ),
        ),
        Row(
            Button(
                Format("{cancel_label}"),
                id="spotify_cancel",
                on_click=on_cancel_picker,
            ),
            Button(
                Format("{download_button}"),
                id="spotify_download_btn",
                on_click=on_download_selected,
            ),
        ),
        getter=get_track_picker,
        state=SpotifySG.select_tracks,
    ),
    Window(
        Format("{search_prompt}"),
        TextInput(
            id="spotify_search_input",
            on_success=on_search_submitted,
        ),
        Button(
            Format("{back_label}"),
            id="spotify_search_back",
            on_click=on_search_back,
        ),
        getter=get_search_prompt,
        state=SpotifySG.search,
    ),
    on_start=on_spotify_dialog_start,
)
