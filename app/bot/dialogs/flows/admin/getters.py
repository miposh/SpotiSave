from html import escape

from aiogram.enums import ContentType
from aiogram.types import User
from aiogram_dialog import DialogManager
from aiogram_dialog.api.entities import MediaAttachment, MediaId

from app.bot.constants import OWNER_ID, is_owner
from app.bot.dialogs.flows.admin.albums import album_buffer
from app.bot.enums.roles import UserRole
from app.infrastructure.database.db import DB
from app.infrastructure.database.models.user import UserModel
from app.services.broadcasting import CONTENT_TYPE_LABELS, count_buttons

ROLE_LABELS = {
    UserRole.OWNER: "владелец",
    UserRole.ADMIN: "админ",
    UserRole.USER: "пользователь",
}


def format_repeat_interval(seconds: int | None) -> str:
    if not seconds:
        return "нет"
    if seconds % 86400 == 0:
        return f"каждые {seconds // 86400} дн"
    if seconds % 3600 == 0:
        return f"каждые {seconds // 3600} ч"
    if seconds % 60 == 0:
        return f"каждые {seconds // 60} мин"
    return f"каждые {seconds} сек"

MEDIA_CONTENT_TYPES = {
    "photo": ContentType.PHOTO,
    "video": ContentType.VIDEO,
    "document": ContentType.DOCUMENT,
    "audio": ContentType.AUDIO,
    "animation": ContentType.ANIMATION,
    "voice": ContentType.VOICE,
}

CAPTIONABLE_KINDS = {
    "photo",
    "video",
    "document",
    "audio",
    "animation",
    "voice",
    "album",
}


def display_name(user: UserModel) -> str:
    if user.first_name:
        return user.first_name
    if user.username:
        return f"@{user.username}"
    return str(user.user_id)


def username_line(user: UserModel) -> str:
    return f"@{user.username}" if user.username else "—"


def _db(dialog_manager: DialogManager) -> DB:
    return dialog_manager.middleware_data["db"]


def _draft(dialog_manager: DialogManager) -> dict:
    return dialog_manager.dialog_data.get("broadcast_draft") or {}


def _draft_text(draft: dict) -> str:
    if not draft:
        return ""
    if draft["kind"] == "text":
        return draft.get("text") or ""
    if draft["kind"] == "album":
        items = sorted(draft.get("items", []), key=lambda item: item["message_id"])
        if not items:
            return ""
        if draft.get("caption_edited"):
            return items[0].get("edited_caption") or ""
        return items[0].get("caption") or ""
    return draft.get("caption") or ""


async def get_admin_menu(
    dialog_manager: DialogManager, event_from_user: User, **kwargs
) -> dict:
    from app.bot.dialogs.flows.admin.handlers import scheduled_broadcast_tasks

    name = escape(event_from_user.first_name or "админ", quote=False)
    scheduled_count = len(scheduled_broadcast_tasks)
    return {
        "menu_text": (
            f"<b>Админ-панель SpotiSave</b>\n\nВы вошли как {name}.\nВыберите модуль:"
        ),
        "has_scheduled_broadcasts": scheduled_count > 0,
        "scheduled_broadcasts_button": (
            f"Остановить запланированные рассылки ({scheduled_count})"
        ),
    }


async def get_statistics(dialog_manager: DialogManager, **kwargs) -> dict[str, str]:
    stats = await _db(dialog_manager).users.get_statistics()
    inactive = stats.get("total", 0) - stats.get("active", 0)
    text = (
        "<b>Статистика пользователей</b>\n\n"
        f"Всего: <b>{stats.get('total', 0)}</b>\n"
        f"Активных: <b>{stats.get('active', 0)}</b>\n"
        f"Заблокировано ботом/неактивно: <b>{inactive}</b>\n"
        f"В бане: <b>{stats.get('banned', 0)}</b>\n"
        f"Админов и владельцев: <b>{stats.get('admins', 0)}</b>\n\n"
        f"Новых сегодня: <b>{stats.get('new_today', 0)}</b>\n"
        f"Новых за 7 дней: <b>{stats.get('new_week', 0)}</b>\n"
        f"Новых в этом месяце: <b>{stats.get('new_month', 0)}</b>"
    )
    return {"stats_text": text}


async def get_bot_settings(dialog_manager: DialogManager, **kwargs) -> dict:
    db = _db(dialog_manager)
    maintenance = await db.settings.get_value(key="maintenance_mode") == "1"
    sticker_id = await db.settings.get_value(key="welcome_sticker_file_id")
    sticker_status = "установлен" if sticker_id else "не установлен"
    text = (
        "<b>Настройки бота</b>\n\n"
        f"Режим обслуживания: <b>{'включён' if maintenance else 'выключен'}</b>\n"
        f"Приветственный стикер: <b>{sticker_status}</b>\n\n"
        "Стикер может быть обычным, анимированным или видео-стикером."
    )
    return {
        "settings_text": text,
        "maintenance_button": (
            "Выключить режим обслуживания"
            if maintenance
            else "Включить режим обслуживания"
        ),
        "has_welcome_sticker": bool(sticker_id),
    }


async def get_users(dialog_manager: DialogManager, **kwargs) -> dict:
    db = _db(dialog_manager)
    users = await db.users.list_users(limit=100)
    stats = await db.users.get_statistics()
    items = []
    for user in users:
        raw_name = display_name(user)
        raw_username = username_line(user)
        markers = []
        if user.banned:
            markers.append("бан")
        if user.role in {UserRole.ADMIN, UserRole.OWNER}:
            markers.append(ROLE_LABELS[user.role])
        suffix = f" · {' · '.join(markers)}" if markers else ""
        items.append(
            {
                "user_id": user.user_id,
                "label": f"{raw_name} · {raw_username}{suffix}",
            }
        )

    return {
        "users": items,
        "users_text": (
            "<b>Управление пользователями</b>\n\n"
            f"Всего пользователей: <b>{stats.get('total', 0)}</b>.\n"
            "Ниже — последние 100 регистраций.\n\n"
            "Отправьте Telegram ID пользователя, чтобы найти его вручную."
        ),
    }


async def get_user_detail(dialog_manager: DialogManager, **kwargs) -> dict:
    user_id = int(dialog_manager.dialog_data["selected_user_id"])
    user = await _db(dialog_manager).users.get_user(user_id=user_id)
    if user is None:
        return {
            "user_text": "Пользователь не найден.",
            "ban_button": "Заблокировать",
            "admin_button": "Назначить админом",
            "can_manage_target": False,
            "can_change_role": False,
        }

    name = escape(display_name(user), quote=False)
    username = escape(username_line(user), quote=False)
    role = ROLE_LABELS.get(user.role, user.role.value)
    text = (
        "<b>Карточка пользователя</b>\n\n"
        f"Имя: <b>{name}</b>\n"
        f"Username: <b>{username}</b>\n"
        f"Telegram ID: <code>{user.user_id}</code>\n"
        f"Роль: <b>{role}</b>\n"
        f"Активен: <b>{'да' if user.is_alive else 'нет'}</b>\n"
        f"Бан: <b>{'да' if user.banned else 'нет'}</b>\n"
        f"Регистрация: <b>{user.created_at.strftime('%d.%m.%Y %H:%M UTC')}</b>"
    )
    current_admin = is_owner(dialog_manager.middleware_data.get("user_row"))
    can_manage_target = user.user_id != OWNER_ID
    return {
        "user_text": text,
        "ban_button": "Разблокировать" if user.banned else "Заблокировать",
        "admin_button": (
            "Снять админа" if user.role == UserRole.ADMIN else "Назначить админом"
        ),
        "can_manage_target": can_manage_target,
        "can_change_role": can_manage_target and current_admin,
    }


async def get_admins(dialog_manager: DialogManager, **kwargs) -> dict:
    admins = await _db(dialog_manager).users.list_admins()
    removable = []
    lines = []
    for user in admins:
        raw_name = display_name(user)
        raw_username = username_line(user)
        name = escape(raw_name, quote=False)
        username = escape(raw_username, quote=False)
        role = ROLE_LABELS.get(user.role, user.role.value)
        protected = " · защищён" if user.user_id == OWNER_ID else ""
        lines.append(
            f"• {name} · {username} · <code>{user.user_id}</code> · {role}{protected}"
        )
        if user.user_id != OWNER_ID and user.role == UserRole.ADMIN:
            removable.append(
                {
                    "user_id": user.user_id,
                    "label": f"Убрать: {raw_name} · {raw_username}",
                }
            )

    admins_list = "\n".join(lines) if lines else "Список админов пуст."
    return {
        "admins_text": (
            "<b>Управление админами</b>\n\n"
            f"{admins_list}\n\n"
            "Отправьте Telegram ID, чтобы добавить админа. "
            "Нажмите на админа ниже, чтобы снять права."
        ),
        "removable_admins": removable,
    }


async def get_broadcast_content(dialog_manager: DialogManager, **kwargs) -> dict:
    media_group_id = dialog_manager.dialog_data.get("album_media_group_id")
    chat_id = dialog_manager.dialog_data.get("album_chat_id")
    count = 0
    if chat_id is not None and media_group_id is not None:
        entry = album_buffer.get((int(chat_id), str(media_group_id)))
        count = len((entry or {}).get("items", []))
    album_hint = (
        f"\n\nВ альбоме сейчас <b>{count}</b> элементов. "
        "Когда альбом загрузится, нажмите «Продолжить»."
        if count
        else ""
    )
    return {
        "broadcast_content_text": (
            "<b>Новая рассылка</b>\n\n"
            "Отправьте пост одним сообщением: текст, rich text с форматированием "
            "и премиум-эмодзи, изображение с описанием, видео, документ, аудио, "
            "GIF, стикер или альбом.\n\n"
            "Для альбома просто отправьте все элементы, затем нажмите «Продолжить»."
            f"{album_hint}"
        ),
        "has_album_items": count > 0,
    }


def _draft_preview(draft: dict) -> tuple[MediaAttachment | None, str]:
    kind = draft.get("kind", "text")
    content_text = _draft_text(draft)
    escaped_text = escape(content_text, quote=False)

    if kind in MEDIA_CONTENT_TYPES and draft.get("file_id"):
        return (
            MediaAttachment(
                MEDIA_CONTENT_TYPES[kind],
                file_id=MediaId(draft["file_id"]),
            ),
            escaped_text,
        )
    if kind == "text":
        return None, escaped_text or "—"
    if kind == "album":
        count = len(draft.get("items", []))
        header = f"<b>Альбом ({count} элементов)</b>"
        return None, f"{header}\n\n{escaped_text}" if escaped_text else header
    label = CONTENT_TYPE_LABELS.get(kind, kind)
    return None, f"<b>Пост ({label})</b>"


def _has_spoiler(draft: dict) -> bool:
    if draft.get("kind") == "album":
        return any(item.get("has_spoiler") for item in draft.get("items", []))
    return bool(draft.get("has_spoiler"))


async def get_broadcast_menu(dialog_manager: DialogManager, **kwargs) -> dict:
    draft = _draft(dialog_manager)
    buttons = dialog_manager.dialog_data.get("broadcast_buttons") or []
    disable_notification = bool(
        dialog_manager.dialog_data.get("broadcast_disable_notification", False)
    )
    pin_message = bool(dialog_manager.dialog_data.get("broadcast_pin_message", False))

    kind = draft.get("kind", "text")
    content_text = _draft_text(draft)
    post_media, post_text = _draft_preview(draft)

    is_text_post = kind == "text"
    is_captionable_media = kind in CAPTIONABLE_KINDS
    is_other_media = not is_text_post and not is_captionable_media

    caption_button = (
        "Изменить описание" if content_text.strip() else "Добавить описание"
    )
    total_buttons = count_buttons(buttons)
    buttons_label = f"Кнопки ({total_buttons})" if total_buttons else "Кнопки"

    return {
        "post_media": post_media,
        "post_text": post_text,
        "is_text_post": is_text_post,
        "is_captionable_media": is_captionable_media,
        "is_other_media": is_other_media,
        "caption_button": caption_button,
        "notification_button": (
            "Уведомление: выкл" if disable_notification else "Уведомление: вкл"
        ),
        "buttons_label": buttons_label,
        "pin_button": "Закрепить: да" if pin_message else "Закрепить: нет",
    }


async def get_broadcast_media(dialog_manager: DialogManager, **kwargs) -> dict:
    draft = _draft(dialog_manager)
    kind = draft.get("kind", "text")
    post_media, post_text = _draft_preview(draft)
    supports_spoiler = kind in {"photo", "video", "animation"} or (
        kind == "album"
        and any(
            item.get("kind") in {"photo", "video"} for item in draft.get("items", [])
        )
    )
    spoiler = _has_spoiler(draft)
    return {
        "post_media": post_media,
        "post_text": post_text,
        "supports_spoiler": supports_spoiler,
        "spoiler_button": "Спойлер: да" if spoiler else "Спойлер: нет",
    }


async def get_broadcast_media_upload(dialog_manager: DialogManager, **kwargs) -> dict:
    draft = _draft(dialog_manager)
    has_media = draft.get("kind", "text") != "text"
    text = (
        "Отправьте новое медиа (фото, видео, документ, аудио или GIF), "
        "чтобы заменить текущее."
        if has_media
        else "Отправьте фото, видео, документ, аудио или GIF, "
        "чтобы прикрепить к тексту поста."
    )
    return {"media_upload_text": text}


async def get_broadcast_buttons(dialog_manager: DialogManager, **kwargs) -> dict:
    buttons = dialog_manager.dialog_data.get("broadcast_buttons") or []
    total = count_buttons(buttons)
    return {
        "has_buttons": total > 0,
        "buttons_text": (
            "<b>КНОПКИ: URL-кнопки</b>\n\n"
            "Отправьте боту список URL-кнопок в следующем формате:\n\n"
            "<blockquote>Кнопка 1 - http://t.me\n"
            "Кнопка 2 - http://t.me</blockquote>\n\n"
            "Чтобы поставить кнопки в один ряд, используйте разделитель «  |  »:\n\n"
            "<blockquote>Кнопка 1 - http://t.me | Кнопка 2 - http://t.me</blockquote>\n\n"
            "Чтобы установить цвет кнопке, добавьте «!r», «!g» или «!b» "
            "перед кнопкой:\n\n"
            "<blockquote>!r Красный - https://t.me | "
            "!g Зелёный - https://t.me</blockquote>"
        ),
    }


async def get_broadcast_confirm(dialog_manager: DialogManager, **kwargs) -> dict:
    recipients = await _db(dialog_manager).users.list_recipient_ids()
    buttons = dialog_manager.dialog_data.get("broadcast_buttons") or []
    total_buttons = count_buttons(buttons)
    draft = _draft(dialog_manager)
    kind = draft.get("kind", "—")
    disable_notification = bool(
        dialog_manager.dialog_data.get("broadcast_disable_notification", False)
    )
    pin_message = bool(dialog_manager.dialog_data.get("broadcast_pin_message", False))
    repeat_seconds = dialog_manager.dialog_data.get("broadcast_repeat_seconds")
    repeat_label = format_repeat_interval(repeat_seconds)

    album_note = ""
    if kind == "album" and total_buttons:
        album_note = (
            "\n\nПримечание: Telegram не прикрепляет inline-кнопки к альбому, "
            "поэтому они уйдут отдельным сообщением сразу после него."
        )

    return {
        "confirm_text": (
            "<b>НАСТРОЙКИ ОТПРАВКИ</b>\n\n"
            "Пост готов к рассылке.\n\n"
            f"Тип: <b>{CONTENT_TYPE_LABELS.get(kind, kind)}</b>\n"
            f"Получателей: <b>{len(recipients)}</b>\n"
            f"Уведомление: <b>{'выкл' if disable_notification else 'вкл'}</b>\n"
            f"Закрепить: <b>{'да' if pin_message else 'нет'}</b>\n"
            f"Кнопок: <b>{total_buttons}</b>"
            f"{album_note}"
        ),
        "repeat_button": f"Автоповтор: {repeat_label}",
    }


async def get_broadcast_repeat(dialog_manager: DialogManager, **kwargs) -> dict:
    repeat_seconds = dialog_manager.dialog_data.get("broadcast_repeat_seconds")
    current = format_repeat_interval(repeat_seconds)
    return {
        "repeat_text": (
            "<b>Автоповтор рассылки</b>\n\n"
            f"Текущий интервал: <b>{current}</b>\n\n"
            "Выберите вариант кнопкой ниже или отправьте свой интервал сообщением.\n"
            "Примеры: <code>30м</code>, <code>3ч</code>, <code>2д</code> "
            "(или число часов, например <code>4</code>)."
        ),
        "has_repeat": bool(repeat_seconds),
    }


async def get_broadcast_schedule_time(
    dialog_manager: DialogManager, **kwargs
) -> dict:
    raw_date = dialog_manager.dialog_data.get("broadcast_schedule_date") or ""
    if raw_date:
        parts = raw_date.split("-")
        formatted = f"{parts[2]}.{parts[1]}.{parts[0]}" if len(parts) == 3 else raw_date
    else:
        formatted = "не выбрана"
    return {
        "schedule_time_text": (
            "<b>Время отправки (МСК)</b>\n\n"
            f"Выбрана дата: <b>{formatted}</b>\n\n"
            "Выберите время кнопкой ниже или отправьте вручную в формате "
            "<code>ЧЧ:ММ</code> (например <code>18:45</code>)."
        )
    }
