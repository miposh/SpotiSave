from aiogram.enums import ContentType
from aiogram_dialog import Dialog, Window
from aiogram_dialog.widgets.input import MessageInput, TextInput
from aiogram_dialog.widgets.kbd import (
    Button,
    Cancel,
    Column,
    Row,
    ScrollingGroup,
    Select,
    SwitchTo,
)
from aiogram_dialog.widgets.media import DynamicMedia
from aiogram_dialog.widgets.text import Const, Format

from app.bot.dialogs.flows.admin.getters import (
    get_admin_menu,
    get_admins,
    get_bot_settings,
    get_broadcast_buttons,
    get_broadcast_confirm,
    get_broadcast_content,
    get_broadcast_media,
    get_broadcast_menu,
    get_statistics,
    get_user_detail,
    get_users,
)
from app.bot.dialogs.flows.admin.handlers import (
    add_admin_by_id,
    button_url_factory,
    cancel_broadcast,
    cancel_scheduled_broadcasts,
    clear_broadcast_buttons,
    cycle_broadcast_repeat,
    delete_welcome_sticker,
    edit_broadcast_text,
    finish_album,
    invalid_button_url,
    invalid_schedule_time,
    invalid_user_id,
    open_selected_user,
    open_user_by_id,
    preview_broadcast,
    process_broadcast_content,
    process_button_text,
    remove_admin,
    remove_broadcast_button,
    remove_broadcast_media,
    replace_broadcast_media,
    reset_admin_dialog_data,
    save_button_url,
    save_welcome_sticker,
    schedule_broadcast,
    schedule_time_factory,
    start_broadcast,
    start_new_broadcast,
    toggle_broadcast_notification,
    toggle_broadcast_pin,
    toggle_maintenance_mode,
    toggle_user_admin,
    toggle_user_ban,
    user_id_factory,
)
from app.bot.dialogs.flows.admin.states import AdminSG

BACK_TO_MENU_TEXT = Const("← В меню")


admin_dialog = Dialog(
    Window(
        Format("{menu_text}"),
        Column(
            SwitchTo(
                Const("Статистика"),
                id="admin_statistics",
                state=AdminSG.statistics,
            ),
            Button(
                Const("Рассылка"),
                id="admin_broadcast",
                on_click=start_new_broadcast,
            ),
            SwitchTo(
                Const("Настройки бота"),
                id="admin_settings",
                state=AdminSG.settings,
            ),
            SwitchTo(
                Const("Пользователи"),
                id="admin_users",
                state=AdminSG.users,
            ),
            SwitchTo(
                Const("Админы"),
                id="admin_admins",
                state=AdminSG.admins,
            ),
            Button(
                Format("{scheduled_broadcasts_button}"),
                id="cancel_scheduled_broadcasts",
                on_click=cancel_scheduled_broadcasts,
                when="has_scheduled_broadcasts",
            ),
            Cancel(Const("Выход"), id="admin_exit"),
        ),
        getter=get_admin_menu,
        state=AdminSG.menu,
    ),
    Window(
        Format("{stats_text}"),
        SwitchTo(BACK_TO_MENU_TEXT, id="stats_back", state=AdminSG.menu),
        getter=get_statistics,
        state=AdminSG.statistics,
    ),
    Window(
        Format("{settings_text}"),
        Column(
            Button(
                Format("{maintenance_button}"),
                id="toggle_maintenance",
                on_click=toggle_maintenance_mode,
            ),
            SwitchTo(
                Const("Изменить приветственный стикер"),
                id="change_welcome_sticker",
                state=AdminSG.settings_sticker,
            ),
            Button(
                Const("Удалить приветственный стикер"),
                id="delete_welcome_sticker",
                on_click=delete_welcome_sticker,
                when="has_welcome_sticker",
            ),
            SwitchTo(BACK_TO_MENU_TEXT, id="settings_back", state=AdminSG.menu),
        ),
        getter=get_bot_settings,
        state=AdminSG.settings,
    ),
    Window(
        Const(
            "Отправьте стикер, который будет показываться перед приветствием. "
            "Поддерживаются обычные, анимированные и видео-стикеры."
        ),
        MessageInput(
            save_welcome_sticker,
            content_types=ContentType.ANY,
        ),
        SwitchTo(Const("← Назад"), id="sticker_back", state=AdminSG.settings),
        state=AdminSG.settings_sticker,
    ),
    Window(
        Format("{users_text}"),
        TextInput(
            id="admin_user_id_input",
            type_factory=user_id_factory,
            on_success=open_user_by_id,
            on_error=invalid_user_id,
        ),
        ScrollingGroup(
            Select(
                Format("{item[label]}"),
                id="admin_user_select",
                item_id_getter=lambda item: item["user_id"],
                items="users",
                type_factory=int,
                on_click=open_selected_user,
            ),
            id="admin_users_scroll",
            width=1,
            height=5,
            hide_on_single_page=True,
        ),
        SwitchTo(BACK_TO_MENU_TEXT, id="users_back", state=AdminSG.menu),
        getter=get_users,
        state=AdminSG.users,
    ),
    Window(
        Format("{user_text}"),
        Column(
            Button(
                Format("{ban_button}"),
                id="toggle_user_ban",
                on_click=toggle_user_ban,
                when="can_manage_target",
            ),
            Button(
                Format("{admin_button}"),
                id="toggle_user_admin",
                on_click=toggle_user_admin,
                when="can_change_role",
            ),
            SwitchTo(Const("← К пользователям"), id="user_back", state=AdminSG.users),
        ),
        getter=get_user_detail,
        state=AdminSG.user_detail,
    ),
    Window(
        Format("{admins_text}"),
        TextInput(
            id="admin_add_input",
            type_factory=user_id_factory,
            on_success=add_admin_by_id,
            on_error=invalid_user_id,
        ),
        ScrollingGroup(
            Select(
                Format("{item[label]}"),
                id="admin_remove_select",
                item_id_getter=lambda item: item["user_id"],
                items="removable_admins",
                type_factory=int,
                on_click=remove_admin,
            ),
            id="admins_scroll",
            width=1,
            height=5,
            hide_on_single_page=True,
        ),
        SwitchTo(BACK_TO_MENU_TEXT, id="admins_back", state=AdminSG.menu),
        getter=get_admins,
        state=AdminSG.admins,
    ),
    Window(
        Format("{broadcast_content_text}"),
        MessageInput(process_broadcast_content, content_types=ContentType.ANY),
        Column(
            Button(
                Const("Продолжить"),
                id="finish_broadcast_album",
                on_click=finish_album,
                when="has_album_items",
            ),
            Button(
                Const("← Отменить"),
                id="cancel_broadcast_content",
                on_click=cancel_broadcast,
            ),
        ),
        getter=get_broadcast_content,
        state=AdminSG.broadcast_content,
    ),
    Window(
        DynamicMedia("post_media"),
        Format("{post_text}"),
        Row(
            SwitchTo(
                Const("Изменить текст"),
                id="edit_broadcast_text_btn",
                state=AdminSG.broadcast_edit_text,
            ),
            SwitchTo(
                Const("Добавить медиа"),
                id="add_broadcast_media_btn",
                state=AdminSG.broadcast_media,
            ),
            when="is_text_post",
        ),
        Row(
            SwitchTo(
                Const("Медиа"),
                id="change_broadcast_media_btn",
                state=AdminSG.broadcast_media,
            ),
            SwitchTo(
                Format("{caption_button}"),
                id="edit_broadcast_caption_btn",
                state=AdminSG.broadcast_edit_text,
            ),
            when="is_captionable_media",
        ),
        SwitchTo(
            Const("Медиа"),
            id="replace_other_media_btn",
            state=AdminSG.broadcast_media,
            when="is_other_media",
        ),
        Row(
            Button(
                Format("{notification_button}"),
                id="toggle_broadcast_notification",
                on_click=toggle_broadcast_notification,
            ),
            SwitchTo(
                Format("{buttons_label}"),
                id="manage_broadcast_buttons",
                state=AdminSG.broadcast_buttons,
            ),
        ),
        Button(
            Format("{pin_button}"),
            id="toggle_broadcast_pin",
            on_click=toggle_broadcast_pin,
        ),
        Row(
            Button(
                Const("← Отменить"),
                id="cancel_broadcast_menu",
                on_click=cancel_broadcast,
            ),
            SwitchTo(
                Const("Далее →"),
                id="confirm_broadcast",
                state=AdminSG.broadcast_confirm,
            ),
        ),
        getter=get_broadcast_menu,
        state=AdminSG.broadcast_menu,
    ),
    Window(
        Format("{media_prompt_text}"),
        MessageInput(replace_broadcast_media, content_types=ContentType.ANY),
        Column(
            Button(
                Const("Удалить медиа"),
                id="remove_broadcast_media",
                on_click=remove_broadcast_media,
                when="can_remove_media",
            ),
            SwitchTo(
                Const("← Назад"),
                id="media_back",
                state=AdminSG.broadcast_menu,
            ),
        ),
        getter=get_broadcast_media,
        state=AdminSG.broadcast_media,
    ),
    Window(
        Const(
            "Отправьте новый текст или описание. Форматирование, ссылки и "
            "премиум-эмодзи будут сохранены как entities Telegram."
        ),
        MessageInput(edit_broadcast_text, content_types=[ContentType.TEXT]),
        SwitchTo(
            Const("← Назад"),
            id="edit_text_back",
            state=AdminSG.broadcast_menu,
        ),
        state=AdminSG.broadcast_edit_text,
    ),
    Window(
        Format("{buttons_text}"),
        ScrollingGroup(
            Select(
                Format("{item[label]}"),
                id="broadcast_button_select",
                item_id_getter=lambda item: item["index"],
                items="buttons_items",
                type_factory=int,
                on_click=remove_broadcast_button,
            ),
            id="broadcast_buttons_scroll",
            width=1,
            height=5,
            hide_on_single_page=True,
        ),
        Column(
            SwitchTo(
                Const("Добавить кнопку"),
                id="add_broadcast_button",
                state=AdminSG.broadcast_button_text,
            ),
            Button(
                Const("Удалить все"),
                id="clear_broadcast_buttons",
                on_click=clear_broadcast_buttons,
                when="has_buttons",
            ),
            SwitchTo(
                Const("← Назад"),
                id="buttons_back",
                state=AdminSG.broadcast_menu,
            ),
        ),
        getter=get_broadcast_buttons,
        state=AdminSG.broadcast_buttons,
    ),
    Window(
        Const(
            "Отправьте текст кнопки. Если в нём есть премиум-эмодзи, первый "
            "эмодзи будет использован как иконка кнопки, если Telegram разрешит "
            "это для текущего бота."
        ),
        MessageInput(process_button_text, content_types=[ContentType.TEXT]),
        SwitchTo(
            Const("← Назад"),
            id="button_text_back",
            state=AdminSG.broadcast_buttons,
        ),
        state=AdminSG.broadcast_button_text,
    ),
    Window(
        Const("Отправьте ссылку для кнопки: https://, http:// или tg://."),
        TextInput(
            id="broadcast_button_url_input",
            type_factory=button_url_factory,
            on_success=save_button_url,
            on_error=invalid_button_url,
        ),
        SwitchTo(
            Const("← Назад"),
            id="button_url_back",
            state=AdminSG.broadcast_button_text,
        ),
        state=AdminSG.broadcast_button_url,
    ),
    Window(
        Format("{confirm_text}"),
        Column(
            Button(
                Format("{repeat_button}"),
                id="cycle_broadcast_repeat",
                on_click=cycle_broadcast_repeat,
            ),
            Button(
                Const("Копировать"),
                id="preview_broadcast",
                on_click=preview_broadcast,
            ),
        ),
        Row(
            SwitchTo(
                Const("Отложить"),
                id="schedule_broadcast_btn",
                state=AdminSG.broadcast_schedule,
            ),
            Button(
                Const("Опубликовать"),
                id="start_broadcast",
                on_click=start_broadcast,
            ),
        ),
        SwitchTo(
            Const("← Назад"),
            id="confirm_back",
            state=AdminSG.broadcast_menu,
        ),
        getter=get_broadcast_confirm,
        state=AdminSG.broadcast_confirm,
    ),
    Window(
        Const(
            "Отправьте время отправки (по МСК) или задержку.\n\n"
            "Примеры: 30м, 2ч, 1д, 18:30, 25.12.2026 18:30"
        ),
        TextInput(
            id="broadcast_schedule_input",
            type_factory=schedule_time_factory,
            on_success=schedule_broadcast,
            on_error=invalid_schedule_time,
        ),
        SwitchTo(
            Const("← Назад"),
            id="schedule_back",
            state=AdminSG.broadcast_confirm,
        ),
        state=AdminSG.broadcast_schedule,
    ),
    on_close=reset_admin_dialog_data,
)
