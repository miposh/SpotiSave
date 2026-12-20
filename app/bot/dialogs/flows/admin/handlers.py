import asyncio
import copy
import logging
import re
import time

from aiogram import Bot
from aiogram.enums import MessageEntityType
from aiogram.types import CallbackQuery, Message
from aiogram_dialog import DialogManager
from aiogram_dialog.widgets.input import ManagedTextInput, MessageInput
from aiogram_dialog.widgets.kbd import Button, Select

from app.bot.constants import OWNER_ID, is_owner
from app.bot.dialogs.flows.admin.albums import album_buffer, cleanup_album_buffer
from app.bot.dialogs.flows.admin.states import AdminSG
from app.bot.enums.roles import UserRole
from app.infrastructure.database.db import DB
from app.services.broadcasting import (
    broadcast_draft,
    extract_album_item,
    extract_single_draft,
    send_draft,
    serialize_entities,
)

logger = logging.getLogger(__name__)

BROADCAST_KEYS = (
    "broadcast_draft",
    "broadcast_buttons",
    "pending_button_text",
    "pending_button_icon",
    "album_media_group_id",
    "album_chat_id",
    "album_items_count",
)

broadcast_lock = asyncio.Lock()
broadcast_is_running = False
broadcast_tasks: set[asyncio.Task] = set()


def _db(dialog_manager: DialogManager) -> DB:
    return dialog_manager.middleware_data["db"]


def clear_buffered_album(dialog_manager: DialogManager) -> None:
    chat_id = dialog_manager.dialog_data.get("album_chat_id")
    media_group_id = dialog_manager.dialog_data.get("album_media_group_id")
    if chat_id is not None and media_group_id is not None:
        album_buffer.pop((int(chat_id), str(media_group_id)), None)


def reset_broadcast_data(dialog_manager: DialogManager) -> None:
    clear_buffered_album(dialog_manager)
    for key in BROADCAST_KEYS:
        dialog_manager.dialog_data.pop(key, None)


async def reset_admin_dialog_data(_, dialog_manager: DialogManager) -> None:
    reset_broadcast_data(dialog_manager)
    dialog_manager.dialog_data.pop("selected_user_id", None)


async def toggle_maintenance_mode(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    db = _db(dialog_manager)
    enabled = await db.settings.get_value(key="maintenance_mode") == "1"
    await db.settings.set_value(key="maintenance_mode", value="0" if enabled else "1")
    await callback.answer(
        "Режим обслуживания выключен" if enabled else "Режим обслуживания включён"
    )


async def save_welcome_sticker(
    message: Message, widget: MessageInput, dialog_manager: DialogManager
) -> None:
    if message.sticker is None:
        await message.answer("Пришлите именно стикер.")
        return

    await _db(dialog_manager).settings.set_value(
        key="welcome_sticker_file_id", value=message.sticker.file_id
    )
    await message.answer("Приветственный стикер сохранён.")
    await dialog_manager.switch_to(AdminSG.settings)


async def delete_welcome_sticker(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    await _db(dialog_manager).settings.delete_value(key="welcome_sticker_file_id")
    await callback.answer("Приветственный стикер удалён")


def user_id_factory(value: str) -> int:
    user_id = int(value.strip())
    if user_id <= 0:
        raise ValueError("Telegram ID must be positive")
    return user_id


async def invalid_user_id(
    message: Message,
    widget: ManagedTextInput[int],
    dialog_manager: DialogManager,
    error: ValueError,
) -> None:
    await message.answer("Telegram ID должен быть положительным целым числом.")


async def open_user_by_id(
    message: Message,
    widget: ManagedTextInput[int],
    dialog_manager: DialogManager,
    user_id: int,
) -> None:
    user = await _db(dialog_manager).users.get_user(user_id=user_id)
    if user is None:
        await message.answer("Пользователь с таким Telegram ID не найден.")
        return

    dialog_manager.dialog_data["selected_user_id"] = user_id
    await dialog_manager.switch_to(AdminSG.user_detail)


async def open_selected_user(
    callback: CallbackQuery,
    widget: Select,
    dialog_manager: DialogManager,
    user_id: int,
) -> None:
    dialog_manager.dialog_data["selected_user_id"] = user_id
    await dialog_manager.switch_to(AdminSG.user_detail)


async def toggle_user_ban(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    user_id = int(dialog_manager.dialog_data["selected_user_id"])
    if user_id == OWNER_ID:
        await callback.answer("Владельца нельзя заблокировать", show_alert=True)
        return

    db = _db(dialog_manager)
    user = await db.users.get_user(user_id=user_id)
    if user is None:
        await callback.answer("Пользователь не найден", show_alert=True)
        return

    await db.users.update_banned_status(user_id=user_id, banned=not user.banned)
    await callback.answer(
        "Пользователь разблокирован" if user.banned else "Пользователь заблокирован"
    )


async def toggle_user_admin(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    if not is_owner(dialog_manager.middleware_data.get("user_row")):
        await callback.answer(
            "Только владелец может управлять админами", show_alert=True
        )
        return

    user_id = int(dialog_manager.dialog_data["selected_user_id"])
    if user_id == OWNER_ID:
        await callback.answer("Роль владельца изменить нельзя", show_alert=True)
        return

    db = _db(dialog_manager)
    user = await db.users.get_user(user_id=user_id)
    if user is None:
        await callback.answer("Пользователь не найден", show_alert=True)
        return

    new_role = UserRole.USER if user.role == UserRole.ADMIN else UserRole.ADMIN
    await db.users.update_role(user_id=user_id, role=new_role)
    await callback.answer(
        "Права админа сняты"
        if new_role == UserRole.USER
        else "Пользователь назначен админом"
    )


async def add_admin_by_id(
    message: Message,
    widget: ManagedTextInput[int],
    dialog_manager: DialogManager,
    user_id: int,
) -> None:
    if not is_owner(dialog_manager.middleware_data.get("user_row")):
        await message.answer("Только владелец может добавлять админов.")
        return
    if user_id == OWNER_ID:
        await message.answer("Этот пользователь уже является владельцем.")
        return

    db = _db(dialog_manager)
    user = await db.users.get_user(user_id=user_id)
    if user is not None and user.role in {UserRole.ADMIN, UserRole.OWNER}:
        await message.answer("Этот пользователь уже есть в списке админов.")
        return

    if user is None:
        await db.users.add(
            user_id=user_id,
            first_name=None,
            username=None,
            language=dialog_manager.middleware_data["default_locale"],
            role=UserRole.USER,
        )

    await db.users.update_role(user_id=user_id, role=UserRole.ADMIN)
    await message.answer("Админ добавлен.")


async def remove_admin(
    callback: CallbackQuery,
    widget: Select,
    dialog_manager: DialogManager,
    user_id: int,
) -> None:
    if not is_owner(dialog_manager.middleware_data.get("user_row")):
        await callback.answer(
            "Только владелец может управлять админами", show_alert=True
        )
        return
    if user_id == OWNER_ID:
        await callback.answer("Владельца удалить нельзя", show_alert=True)
        return

    await _db(dialog_manager).users.update_role(user_id=user_id, role=UserRole.USER)
    await callback.answer("Права админа сняты")


async def start_new_broadcast(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    reset_broadcast_data(dialog_manager)
    await dialog_manager.switch_to(AdminSG.broadcast_content)


async def cancel_broadcast(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    reset_broadcast_data(dialog_manager)
    await dialog_manager.switch_to(AdminSG.menu)
    await callback.answer("Рассылка отменена")


async def process_broadcast_content(
    message: Message, widget: MessageInput, dialog_manager: DialogManager
) -> None:
    if message.text and message.text.startswith("/"):
        await message.answer("Сначала завершите или отмените создание рассылки.")
        return

    if message.media_group_id:
        item = extract_album_item(message)
        if item is None:
            await message.answer(
                "Этот тип элемента нельзя отправить в медиагруппе. "
                "Поддерживаются фото, видео, документы и аудио."
            )
            return

        cleanup_album_buffer()
        media_group_id = str(message.media_group_id)
        key = (message.chat.id, media_group_id)
        entry = album_buffer.setdefault(
            key, {"items": [], "updated_at": time.monotonic()}
        )
        entry["updated_at"] = time.monotonic()
        items = entry["items"]
        items[:] = [
            existing
            for existing in items
            if existing["message_id"] != item["message_id"]
        ]
        items.append(item)

        dialog_manager.dialog_data["album_media_group_id"] = media_group_id
        dialog_manager.dialog_data["album_chat_id"] = message.chat.id
        dialog_manager.dialog_data["album_items_count"] = len(items)
        return

    draft = extract_single_draft(message)
    if draft is None:
        await message.answer(
            "Этот тип сообщения пока не поддерживается. Отправьте текст, фото, "
            "видео, документ, аудио, GIF, голосовое, видеосообщение, стикер или альбом."
        )
        return

    reset_broadcast_data(dialog_manager)
    dialog_manager.dialog_data["broadcast_draft"] = draft
    dialog_manager.dialog_data["broadcast_buttons"] = []
    await dialog_manager.switch_to(AdminSG.broadcast_menu)


async def finish_album(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    media_group_id = dialog_manager.dialog_data.get("album_media_group_id")
    chat_id = int(
        dialog_manager.dialog_data.get("album_chat_id") or callback.message.chat.id
    )
    entry = album_buffer.pop((chat_id, str(media_group_id)), None)
    items = sorted((entry or {}).get("items", []), key=lambda item: item["message_id"])
    if len(items) < 2:
        await callback.answer(
            "В альбоме должно быть минимум 2 элемента", show_alert=True
        )
        return

    dialog_manager.dialog_data["broadcast_draft"] = {
        "kind": "album",
        "items": items[:10],
        "caption_edited": False,
    }
    dialog_manager.dialog_data["broadcast_buttons"] = []
    dialog_manager.dialog_data.pop("album_media_group_id", None)
    dialog_manager.dialog_data.pop("album_chat_id", None)
    dialog_manager.dialog_data.pop("album_items_count", None)
    await dialog_manager.switch_to(AdminSG.broadcast_menu)


async def edit_broadcast_text(
    message: Message, widget: MessageInput, dialog_manager: DialogManager
) -> None:
    draft = dialog_manager.dialog_data.get("broadcast_draft")
    if not draft:
        await message.answer("Сначала загрузите контент рассылки.")
        await dialog_manager.switch_to(AdminSG.broadcast_content)
        return

    text = message.text or ""
    entities = serialize_entities(message.entities)
    kind = draft["kind"]

    if kind == "text":
        if len(text) > 4096:
            await message.answer("Текст сообщения не может быть длиннее 4096 символов.")
            return
        draft["text"] = text
        draft["entities"] = entities
    elif kind == "album":
        if len(text) > 1024:
            await message.answer(
                "Описание альбома не может быть длиннее 1024 символов."
            )
            return
        items = sorted(draft.get("items", []), key=lambda item: item["message_id"])
        if not items:
            await message.answer("Альбом пуст. Загрузите контент заново.")
            return
        items[0]["edited_caption"] = text
        items[0]["edited_caption_entities"] = entities
        draft["items"] = items
        draft["caption_edited"] = True
    elif kind in {"photo", "video", "document", "audio", "animation", "voice"}:
        if len(text) > 1024:
            await message.answer("Описание медиа не может быть длиннее 1024 символов.")
            return
        draft["caption"] = text
        draft["caption_entities"] = entities
    else:
        await message.answer(
            "К этому типу контента нельзя добавить текст или описание."
        )
        return

    await dialog_manager.switch_to(AdminSG.broadcast_menu)


def _utf16_index_map(text: str) -> list[int]:
    mapping: list[int] = []
    for index, char in enumerate(text):
        units = len(char.encode("utf-16-le")) // 2
        mapping.extend([index] * units)
    return mapping


def strip_custom_emoji_entities(
    text: str, entities: list[dict]
) -> tuple[str, str | None]:
    custom_entities = [
        entity
        for entity in entities
        if entity.get("type") == MessageEntityType.CUSTOM_EMOJI.value
    ]
    if not custom_entities:
        return re.sub(r"\s+", " ", text).strip(), None

    mapping = _utf16_index_map(text)
    ranges: list[tuple[int, int, str]] = []
    for entity in custom_entities:
        offset = int(entity["offset"])
        length = int(entity["length"])
        last_unit = offset + length - 1
        if offset >= len(mapping) or last_unit >= len(mapping):
            continue
        start = mapping[offset]
        end = mapping[last_unit] + 1
        ranges.append((start, end, entity["custom_emoji_id"]))

    icon_custom_emoji_id = ranges[0][2] if ranges else None
    cleaned = text
    for start, end, _ in sorted(ranges, reverse=True):
        cleaned = cleaned[:start] + cleaned[end:]
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned, icon_custom_emoji_id


async def process_button_text(
    message: Message, widget: MessageInput, dialog_manager: DialogManager
) -> None:
    text, icon_custom_emoji_id = strip_custom_emoji_entities(
        message.text or "", serialize_entities(message.entities)
    )
    if not text:
        await message.answer("Текст кнопки не может быть пустым.")
        return
    if len(text) > 64:
        await message.answer("Текст кнопки не может быть длиннее 64 символов.")
        return

    dialog_manager.dialog_data["pending_button_text"] = text
    dialog_manager.dialog_data["pending_button_icon"] = icon_custom_emoji_id
    await dialog_manager.switch_to(AdminSG.broadcast_button_url)


def button_url_factory(value: str) -> str:
    url = value.strip()
    if url.startswith(("https://", "http://", "tg://")):
        return url
    raise ValueError("Invalid button URL")


async def invalid_button_url(
    message: Message,
    widget: ManagedTextInput[str],
    dialog_manager: DialogManager,
    error: ValueError,
) -> None:
    await message.answer("Ссылка должна начинаться с https://, http:// или tg://.")


async def save_button_url(
    message: Message,
    widget: ManagedTextInput[str],
    dialog_manager: DialogManager,
    url: str,
) -> None:
    buttons = dialog_manager.dialog_data.setdefault("broadcast_buttons", [])
    buttons.append(
        {
            "text": dialog_manager.dialog_data["pending_button_text"],
            "url": url,
            "icon_custom_emoji_id": dialog_manager.dialog_data.get(
                "pending_button_icon"
            ),
        }
    )
    dialog_manager.dialog_data.pop("pending_button_text", None)
    dialog_manager.dialog_data.pop("pending_button_icon", None)
    await dialog_manager.switch_to(AdminSG.broadcast_buttons)


async def remove_broadcast_button(
    callback: CallbackQuery,
    widget: Select,
    dialog_manager: DialogManager,
    index: int,
) -> None:
    buttons = dialog_manager.dialog_data.get("broadcast_buttons") or []
    if 0 <= index < len(buttons):
        buttons.pop(index)
        await callback.answer("Кнопка удалена")
    else:
        await callback.answer("Кнопка уже удалена")


async def clear_broadcast_buttons(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    dialog_manager.dialog_data["broadcast_buttons"] = []
    await callback.answer("Все кнопки удалены")


async def preview_broadcast(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    draft = dialog_manager.dialog_data.get("broadcast_draft")
    if not draft:
        await callback.answer("Сначала загрузите контент", show_alert=True)
        return

    bot = dialog_manager.middleware_data["bot"]
    buttons = dialog_manager.dialog_data.get("broadcast_buttons") or []
    try:
        await send_draft(
            bot,
            chat_id=callback.message.chat.id,
            draft=copy.deepcopy(draft),
            buttons=copy.deepcopy(buttons),
        )
    except Exception as error:
        logger.exception("Broadcast preview failed")
        await callback.answer(f"Не удалось отправить превью: {error}", show_alert=True)
        return

    await callback.answer("Превью отправлено ниже")


async def _run_broadcast(
    *, bot: Bot, db: DB, draft: dict, buttons: list[dict], admin_id: int
) -> None:
    global broadcast_is_running
    try:
        async with broadcast_lock:
            try:
                await broadcast_draft(
                    bot=bot, db=db, draft=draft, buttons=buttons, admin_id=admin_id
                )
            except Exception:
                logger.exception("Broadcast task failed")
                try:
                    await bot.send_message(
                        chat_id=admin_id,
                        text=(
                            "Рассылка завершилась с ошибкой. "
                            "Подробности в логах бота."
                        ),
                    )
                except Exception:
                    logger.exception("Cannot notify admin about broadcast failure")
    finally:
        broadcast_is_running = False


async def start_broadcast(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    global broadcast_is_running
    if broadcast_is_running or broadcast_lock.locked():
        await callback.answer("Другая рассылка уже выполняется", show_alert=True)
        return

    draft = dialog_manager.dialog_data.get("broadcast_draft")
    if not draft:
        await callback.answer("Сначала загрузите контент", show_alert=True)
        return

    bot = dialog_manager.middleware_data["bot"]
    db = _db(dialog_manager)
    draft_copy = copy.deepcopy(draft)
    buttons_copy = copy.deepcopy(
        dialog_manager.dialog_data.get("broadcast_buttons") or []
    )
    admin_id = callback.from_user.id

    broadcast_is_running = True
    task = asyncio.create_task(
        _run_broadcast(
            bot=bot,
            db=db,
            draft=draft_copy,
            buttons=buttons_copy,
            admin_id=admin_id,
        )
    )
    broadcast_tasks.add(task)
    task.add_done_callback(broadcast_tasks.discard)
    reset_broadcast_data(dialog_manager)
    await callback.answer("Рассылка запущена в фоне")
    await dialog_manager.switch_to(AdminSG.menu)
