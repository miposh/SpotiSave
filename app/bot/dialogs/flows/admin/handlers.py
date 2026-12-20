import asyncio
import copy
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone

from aiogram import Bot
from aiogram.enums import MessageEntityType
from aiogram.types import CallbackQuery, Message
from aiogram_dialog import DialogManager
from aiogram_dialog.widgets.input import ManagedTextInput, MessageInput
from aiogram_dialog.widgets.kbd import Button, ManagedCalendar, Select

from app.bot.constants import OWNER_ID, is_owner
from app.bot.dialogs.flows.admin.albums import album_buffer, cleanup_album_buffer
from app.bot.dialogs.flows.admin.getters import format_repeat_interval
from app.bot.dialogs.flows.admin.states import AdminSG
from app.bot.enums.roles import UserRole
from app.infrastructure.database.db import DB
from app.services.broadcasting import (
    broadcast_draft,
    extract_album_item,
    extract_single_draft,
    serialize_entities,
)

logger = logging.getLogger(__name__)

BROADCAST_KEYS = (
    "broadcast_draft",
    "broadcast_buttons",
    "broadcast_disable_notification",
    "broadcast_pin_message",
    "broadcast_repeat_seconds",
    "broadcast_schedule_date",
    "album_media_group_id",
    "album_chat_id",
    "album_items_count",
)

REPEAT_PRESETS: dict[str, int | None] = {
    "repeat_6h": 6 * 3600,
    "repeat_12h": 12 * 3600,
    "repeat_24h": 24 * 3600,
    "repeat_48h": 48 * 3600,
    "repeat_7d": 7 * 86400,
    "repeat_off": None,
}
SCHEDULE_TIME_PRESETS: dict[str, tuple[int, int]] = {
    "time_09_00": (9, 0),
    "time_12_00": (12, 0),
    "time_15_00": (15, 0),
    "time_18_00": (18, 0),
    "time_21_00": (21, 0),
}
MSK_TZ = timezone(timedelta(hours=3))

broadcast_lock = asyncio.Lock()
broadcast_is_running = False
broadcast_tasks: set[asyncio.Task] = set()
scheduled_broadcast_tasks: set[asyncio.Task] = set()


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


async def cancel_scheduled_broadcasts(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    count = len(scheduled_broadcast_tasks)
    for task in list(scheduled_broadcast_tasks):
        task.cancel()
    scheduled_broadcast_tasks.clear()
    await callback.answer(f"Остановлено рассылок: {count}")


async def toggle_broadcast_spoiler(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    draft = dialog_manager.dialog_data.get("broadcast_draft")
    if not draft:
        await callback.answer("Сначала загрузите контент", show_alert=True)
        return

    if draft.get("kind") == "album":
        items = draft.get("items", [])
        currently = any(item.get("has_spoiler") for item in items)
        new_value = not currently
        for item in items:
            if item.get("kind") in {"photo", "video"}:
                item["has_spoiler"] = new_value
    else:
        new_value = not bool(draft.get("has_spoiler"))
        draft["has_spoiler"] = new_value

    await callback.answer("Спойлер включён" if new_value else "Спойлер выключен")


async def toggle_broadcast_notification(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    disabled = bool(
        dialog_manager.dialog_data.get("broadcast_disable_notification", False)
    )
    dialog_manager.dialog_data["broadcast_disable_notification"] = not disabled
    await callback.answer(
        "Уведомление включено" if disabled else "Отправка без звука"
    )


async def toggle_broadcast_pin(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    pinned = bool(dialog_manager.dialog_data.get("broadcast_pin_message", False))
    dialog_manager.dialog_data["broadcast_pin_message"] = not pinned
    await callback.answer(
        "Закрепление выключено" if pinned else "Пост будет закреплён"
    )


async def select_broadcast_repeat_preset(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    seconds = REPEAT_PRESETS.get(widget.widget_id)
    dialog_manager.dialog_data["broadcast_repeat_seconds"] = seconds
    label = format_repeat_interval(seconds)
    await callback.answer(f"Автоповтор: {label}")
    await dialog_manager.switch_to(AdminSG.broadcast_confirm)


def repeat_interval_factory(value: str) -> int:
    raw = value.strip().lower()
    if raw in {"0", "нет", "выкл", "off"}:
        return 0

    if raw.isdigit():
        hours = int(raw)
        if hours <= 0:
            raise ValueError("Interval must be positive")
        return hours * 3600

    match = re.fullmatch(r"(\d+)\s*(м|m|мин|ч|h|час|д|d|дн)", raw)
    if not match:
        raise ValueError("Invalid repeat interval")

    amount = int(match.group(1))
    unit = match.group(2)
    if amount <= 0:
        raise ValueError("Interval must be positive")
    if unit in {"м", "m", "мин"}:
        return amount * 60
    if unit in {"ч", "h", "час"}:
        return amount * 3600
    return amount * 86400


async def invalid_repeat_interval(
    message: Message,
    widget: ManagedTextInput[int],
    dialog_manager: DialogManager,
    error: ValueError,
) -> None:
    await message.answer(
        "Неверный формат интервала. Примеры: 30м, 3ч, 2д, 4 (часов) или 0 (выключить)."
    )


async def save_custom_repeat_interval(
    message: Message,
    widget: ManagedTextInput[int],
    dialog_manager: DialogManager,
    seconds: int,
) -> None:
    dialog_manager.dialog_data["broadcast_repeat_seconds"] = seconds or None
    await dialog_manager.switch_to(AdminSG.broadcast_confirm)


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


async def replace_broadcast_media(
    message: Message, widget: MessageInput, dialog_manager: DialogManager
) -> None:
    new_draft = extract_single_draft(message)
    if new_draft is None or new_draft["kind"] == "text":
        await message.answer(
            "Отправьте медиафайл: фото, видео, документ, аудио или GIF."
        )
        return

    old_draft = dialog_manager.dialog_data.get("broadcast_draft") or {}
    if not new_draft.get("caption") and new_draft["kind"] in {
        "photo",
        "video",
        "document",
        "audio",
        "animation",
        "voice",
    }:
        prev_text = ""
        prev_entities: list[dict] = []
        if old_draft.get("kind") == "text":
            prev_text = old_draft.get("text") or ""
            prev_entities = old_draft.get("entities") or []
        elif old_draft.get("kind") == "album":
            items = sorted(
                old_draft.get("items", []), key=lambda item: item["message_id"]
            )
            if items:
                if old_draft.get("caption_edited"):
                    prev_text = items[0].get("edited_caption") or ""
                    prev_entities = items[0].get("edited_caption_entities") or []
                else:
                    prev_text = items[0].get("caption") or ""
                    prev_entities = items[0].get("caption_entities") or []
        else:
            prev_text = old_draft.get("caption") or ""
            prev_entities = old_draft.get("caption_entities") or []

        if prev_text and len(prev_text) <= 1024:
            new_draft["caption"] = prev_text
            new_draft["caption_entities"] = prev_entities

    dialog_manager.dialog_data["broadcast_draft"] = new_draft
    await dialog_manager.switch_to(AdminSG.broadcast_menu)


async def remove_broadcast_media(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    draft = dialog_manager.dialog_data.get("broadcast_draft") or {}
    text = ""
    entities: list[dict] = []
    if draft.get("kind") == "album":
        items = sorted(draft.get("items", []), key=lambda item: item["message_id"])
        if items:
            if draft.get("caption_edited"):
                text = items[0].get("edited_caption") or ""
                entities = items[0].get("edited_caption_entities") or []
            else:
                text = items[0].get("caption") or ""
                entities = items[0].get("caption_entities") or []
    else:
        text = draft.get("caption") or ""
        entities = draft.get("caption_entities") or []

    if text.strip():
        dialog_manager.dialog_data["broadcast_draft"] = {
            "kind": "text",
            "text": text,
            "entities": entities,
        }
        await callback.answer("Медиа удалено")
        await dialog_manager.switch_to(AdminSG.broadcast_menu)
    else:
        reset_broadcast_data(dialog_manager)
        await callback.answer("Медиа удалено, отправьте новый пост")
        await dialog_manager.switch_to(AdminSG.broadcast_content)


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


BUTTON_COLOR_STYLES = {
    "!r": "danger",
    "!g": "success",
    "!b": "primary",
}
_BUTTON_SPEC_RE = re.compile(r"^(.*?)\s*-\s*((?:https?://|tg://)\S+)$")


def parse_url_buttons(
    text: str, entities: list[dict] | None = None
) -> list[list[dict]]:
    if not text or not text.strip():
        raise ValueError("Список кнопок пуст.")

    # Map character index -> custom_emoji_id for premium emoji icons
    emoji_at: dict[int, str] = {}
    if entities:
        mapping = _utf16_index_map(text)
        for entity in entities:
            if entity.get("type") != MessageEntityType.CUSTOM_EMOJI.value:
                continue
            offset = int(entity["offset"])
            length = int(entity["length"])
            last_unit = offset + length - 1
            if offset < len(mapping) and last_unit < len(mapping):
                start = mapping[offset]
                end = mapping[last_unit] + 1
                for idx in range(start, end):
                    emoji_at[idx] = entity["custom_emoji_id"]

    rows: list[list[dict]] = []
    cursor = 0
    for raw_line in text.splitlines(keepends=True):
        line_start = cursor
        cursor += len(raw_line)
        line = raw_line.strip()
        if not line:
            continue

        row: list[dict] = []
        search_from = line_start
        for raw_part in line.split("|"):
            part = raw_part.strip()
            if not part:
                raise ValueError(
                    "Пустой элемент вокруг разделителя «|». "
                    "Формат: Кнопка 1 - https://t.me | Кнопка 2 - https://t.me"
                )
            part_pos = text.find(part, search_from)
            search_from = part_pos + len(part) if part_pos >= 0 else search_from

            style: str | None = None
            match_color = re.match(r"^(!r|!g|!b)\s+(.+)$", part, flags=re.IGNORECASE)
            if match_color:
                style = BUTTON_COLOR_STYLES[match_color.group(1).lower()]
                spec = match_color.group(2).strip()
            else:
                spec = part

            match = _BUTTON_SPEC_RE.fullmatch(spec)
            if not match:
                raise ValueError(
                    f"Неверный формат кнопки: «{part}».\n"
                    "Используйте: Название - https://t.me"
                )

            raw_label, url = match.group(1).strip(), match.group(2).strip()
            icon_id: str | None = None
            if part_pos >= 0:
                label_pos = text.find(raw_label, part_pos)
                if label_pos >= 0:
                    cleaned_chars: list[str] = []
                    for offset_i, ch in enumerate(raw_label):
                        cid = emoji_at.get(label_pos + offset_i)
                        if cid:
                            if icon_id is None:
                                icon_id = cid
                        else:
                            cleaned_chars.append(ch)
                    raw_label = re.sub(r"\s+", " ", "".join(cleaned_chars)).strip()

            if not raw_label:
                raise ValueError("Текст кнопки не может быть пустым.")
            if len(raw_label) > 64:
                raise ValueError(
                    f"Текст кнопки «{raw_label[:20]}…» длиннее 64 символов."
                )

            row.append(
                {
                    "text": raw_label,
                    "url": url,
                    "style": style,
                    "icon_custom_emoji_id": icon_id,
                }
            )
        if row:
            rows.append(row)

    if not rows:
        raise ValueError("Список кнопок пуст.")
    return rows


async def process_broadcast_buttons(
    message: Message, widget: MessageInput, dialog_manager: DialogManager
) -> None:
    try:
        rows = parse_url_buttons(
            message.text or "", serialize_entities(message.entities)
        )
    except ValueError as error:
        await message.answer(str(error))
        return

    dialog_manager.dialog_data["broadcast_buttons"] = rows
    await dialog_manager.switch_to(AdminSG.broadcast_menu)


async def clear_broadcast_buttons(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    dialog_manager.dialog_data["broadcast_buttons"] = []
    await callback.answer("Все кнопки удалены")


async def _run_broadcast(
    *,
    bot: Bot,
    db: DB,
    draft: dict,
    buttons: list,
    admin_id: int,
    disable_notification: bool = False,
    pin_message: bool = False,
) -> None:
    global broadcast_is_running
    try:
        async with broadcast_lock:
            broadcast_is_running = True
            try:
                await broadcast_draft(
                    bot=bot,
                    db=db,
                    draft=draft,
                    buttons=buttons,
                    admin_id=admin_id,
                    disable_notification=disable_notification,
                    pin_message=pin_message,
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
    except asyncio.CancelledError:
        raise


async def _run_scheduled_loop(
    *,
    bot: Bot,
    db: DB,
    draft: dict,
    buttons: list,
    admin_id: int,
    disable_notification: bool,
    pin_message: bool,
    initial_delay: float,
    repeat_seconds: int | None,
) -> None:
    try:
        if initial_delay > 0:
            await asyncio.sleep(initial_delay)

        while True:
            await _run_broadcast(
                bot=bot,
                db=db,
                draft=copy.deepcopy(draft),
                buttons=copy.deepcopy(buttons),
                admin_id=admin_id,
                disable_notification=disable_notification,
                pin_message=pin_message,
            )
            if not repeat_seconds:
                return
            await asyncio.sleep(repeat_seconds)
    except asyncio.CancelledError:
        logger.info("Scheduled broadcast cancelled")


async def _launch_scheduled_broadcast(
    dialog_manager: DialogManager,
    *,
    admin_id: int,
    target_time: datetime,
) -> str | None:
    draft = dialog_manager.dialog_data.get("broadcast_draft")
    if not draft:
        return None

    delay = max(0.0, (target_time - datetime.now(MSK_TZ)).total_seconds())
    repeat_seconds = dialog_manager.dialog_data.get("broadcast_repeat_seconds")
    disable_notification = bool(
        dialog_manager.dialog_data.get("broadcast_disable_notification", False)
    )
    pin_message = bool(dialog_manager.dialog_data.get("broadcast_pin_message", False))

    task = asyncio.create_task(
        _run_scheduled_loop(
            bot=dialog_manager.middleware_data["bot"],
            db=_db(dialog_manager),
            draft=copy.deepcopy(draft),
            buttons=copy.deepcopy(
                dialog_manager.dialog_data.get("broadcast_buttons") or []
            ),
            admin_id=admin_id,
            disable_notification=disable_notification,
            pin_message=pin_message,
            initial_delay=delay,
            repeat_seconds=repeat_seconds,
        )
    )
    scheduled_broadcast_tasks.add(task)
    task.add_done_callback(scheduled_broadcast_tasks.discard)

    reset_broadcast_data(dialog_manager)
    repeat_note = (
        f" (автоповтор: {format_repeat_interval(repeat_seconds)})"
        if repeat_seconds
        else ""
    )
    formatted_time = target_time.strftime("%d.%m.%Y %H:%M")
    return f"Рассылка запланирована на {formatted_time} МСК{repeat_note}."


async def on_schedule_date_selected(
    callback: CallbackQuery,
    widget: ManagedCalendar,
    dialog_manager: DialogManager,
    selected_date: date,
) -> None:
    today_msk = datetime.now(MSK_TZ).date()
    if selected_date < today_msk:
        await callback.answer("Нельзя выбрать прошедшую дату", show_alert=True)
        return

    dialog_manager.dialog_data["broadcast_schedule_date"] = selected_date.isoformat()
    await dialog_manager.switch_to(AdminSG.broadcast_schedule_time)


def schedule_clock_factory(value: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip())
    if not match:
        raise ValueError("Invalid HH:MM")
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("Out of range HH:MM")
    return hour, minute


async def invalid_schedule_clock(
    message: Message,
    widget: ManagedTextInput[tuple[int, int]],
    dialog_manager: DialogManager,
    error: ValueError,
) -> None:
    await message.answer("Введите время в формате ЧЧ:ММ, например 18:45 (МСК).")


def _build_target_datetime(dialog_manager: DialogManager, hour: int, minute: int):
    raw_date = dialog_manager.dialog_data.get("broadcast_schedule_date")
    if not raw_date:
        return None
    picked = date.fromisoformat(raw_date)
    return datetime(picked.year, picked.month, picked.day, hour, minute, tzinfo=MSK_TZ)


async def select_schedule_time_preset(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    preset = SCHEDULE_TIME_PRESETS.get(widget.widget_id)
    if preset is None:
        return

    target = _build_target_datetime(dialog_manager, preset[0], preset[1])
    if target is None:
        await callback.answer("Сначала выберите дату", show_alert=True)
        await dialog_manager.switch_to(AdminSG.broadcast_schedule)
        return
    if target <= datetime.now(MSK_TZ):
        await callback.answer("Это время уже прошло", show_alert=True)
        return

    summary = await _launch_scheduled_broadcast(
        dialog_manager, admin_id=callback.from_user.id, target_time=target
    )
    if summary is None:
        await callback.answer("Сначала загрузите контент", show_alert=True)
        await dialog_manager.switch_to(AdminSG.broadcast_content)
        return

    await callback.message.answer(summary)
    await callback.answer("Рассылка запланирована")
    await dialog_manager.switch_to(AdminSG.menu)


async def save_custom_schedule_clock(
    message: Message,
    widget: ManagedTextInput[tuple[int, int]],
    dialog_manager: DialogManager,
    clock: tuple[int, int],
) -> None:
    target = _build_target_datetime(dialog_manager, clock[0], clock[1])
    if target is None:
        await message.answer("Сначала выберите дату в календаре.")
        await dialog_manager.switch_to(AdminSG.broadcast_schedule)
        return
    if target <= datetime.now(MSK_TZ):
        await message.answer("Выбранное время уже прошло. Укажите время в будущем.")
        return

    summary = await _launch_scheduled_broadcast(
        dialog_manager, admin_id=message.from_user.id, target_time=target
    )
    if summary is None:
        await message.answer("Сначала загрузите контент рассылки.")
        await dialog_manager.switch_to(AdminSG.broadcast_content)
        return

    await message.answer(summary)
    await dialog_manager.switch_to(AdminSG.menu)


async def start_broadcast(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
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
    disable_notification = bool(
        dialog_manager.dialog_data.get("broadcast_disable_notification", False)
    )
    pin_message = bool(dialog_manager.dialog_data.get("broadcast_pin_message", False))
    repeat_seconds = dialog_manager.dialog_data.get("broadcast_repeat_seconds")
    admin_id = callback.from_user.id

    if repeat_seconds:
        task = asyncio.create_task(
            _run_scheduled_loop(
                bot=bot,
                db=db,
                draft=draft_copy,
                buttons=buttons_copy,
                admin_id=admin_id,
                disable_notification=disable_notification,
                pin_message=pin_message,
                initial_delay=0.0,
                repeat_seconds=repeat_seconds,
            )
        )
        scheduled_broadcast_tasks.add(task)
        task.add_done_callback(scheduled_broadcast_tasks.discard)
    else:
        task = asyncio.create_task(
            _run_broadcast(
                bot=bot,
                db=db,
                draft=draft_copy,
                buttons=buttons_copy,
                admin_id=admin_id,
                disable_notification=disable_notification,
                pin_message=pin_message,
            )
        )
        broadcast_tasks.add(task)
        task.add_done_callback(broadcast_tasks.discard)

    reset_broadcast_data(dialog_manager)
    await callback.answer("Рассылка запущена в фоне")
    await dialog_manager.switch_to(AdminSG.menu)
