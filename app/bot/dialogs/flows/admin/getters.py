from html import escape

from aiogram.types import User
from aiogram_dialog import DialogManager

from app.bot.constants import OWNER_ID, is_owner
from app.bot.dialogs.flows.admin.albums import album_buffer
from app.bot.enums.roles import UserRole
from app.infrastructure.database.db import DB
from app.infrastructure.database.models.user import UserModel
from app.services.broadcasting import CONTENT_TYPE_LABELS

ROLE_LABELS = {
    UserRole.OWNER: "владелец",
    UserRole.ADMIN: "админ",
    UserRole.USER: "пользователь",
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
) -> dict[str, str]:
    name = escape(event_from_user.first_name or "админ", quote=False)
    return {
        "menu_text": (
            f"<b>Админ-панель SpotiSave</b>\n\nВы вошли как {name}.\nВыберите модуль:"
        )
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
            "🔴 Выключить режим обслуживания"
            if maintenance
            else "🟢 Включить режим обслуживания"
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
        "ban_button": "✅ Разблокировать" if user.banned else "🚫 Заблокировать",
        "admin_button": (
            "➖ Снять админа" if user.role == UserRole.ADMIN else "🛡 Назначить админом"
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
                    "label": f"➖ {raw_name} · {raw_username}",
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


async def get_broadcast_menu(dialog_manager: DialogManager, **kwargs) -> dict:
    draft = _draft(dialog_manager)
    buttons = dialog_manager.dialog_data.get("broadcast_buttons") or []
    kind = draft.get("kind", "—")
    content_label = CONTENT_TYPE_LABELS.get(kind, kind)
    content_text = _draft_text(draft).strip()
    snippet = escape(content_text[:250], quote=False) if content_text else "—"
    if len(content_text) > 250:
        snippet += "…"

    buttons_lines = []
    for index, button in enumerate(buttons, 1):
        text = escape(button["text"], quote=False)
        url = escape(button["url"], quote=True)
        icon = " · premium icon" if button.get("icon_custom_emoji_id") else ""
        buttons_lines.append(f"{index}. {text} — {url}{icon}")
    buttons_text = "\n".join(buttons_lines) if buttons_lines else "не добавлены"

    album_keyboard_note = ""
    if kind == "album" and buttons:
        album_keyboard_note = (
            "\n\n⚠️ Telegram не позволяет прикрепить inline-кнопки к самому альбому, "
            "поэтому они уйдут отдельным компактным сообщением сразу после него."
        )

    return {
        "broadcast_menu_text": (
            "<b>Конструктор рассылки</b>\n\n"
            f"Тип контента: <b>{content_label}</b>\n"
            f"Текст/описание:\n{snippet}\n\n"
            f"Кнопки:\n{buttons_text}"
            f"{album_keyboard_note}"
        ),
        "has_content_text": bool(content_text)
        or kind
        in {
            "text",
            "album",
            "photo",
            "video",
            "document",
            "audio",
            "animation",
            "voice",
        },
    }


async def get_broadcast_buttons(dialog_manager: DialogManager, **kwargs) -> dict:
    buttons = dialog_manager.dialog_data.get("broadcast_buttons") or []
    items = [
        {
            "index": index,
            "label": f"❌ {button['text']}",
        }
        for index, button in enumerate(buttons)
    ]
    return {
        "buttons_items": items,
        "has_buttons": bool(buttons),
        "buttons_text": (
            "<b>Кнопки рассылки</b>\n\n"
            f"Сейчас добавлено: <b>{len(buttons)}</b>.\n"
            "Нажмите на кнопку, чтобы удалить её, или добавьте новую."
        ),
    }


async def get_broadcast_confirm(dialog_manager: DialogManager, **kwargs) -> dict:
    recipients = await _db(dialog_manager).users.list_recipient_ids()
    buttons = dialog_manager.dialog_data.get("broadcast_buttons") or []
    draft = _draft(dialog_manager)
    kind = draft.get("kind", "—")
    return {
        "confirm_text": (
            "<b>Подтверждение рассылки</b>\n\n"
            f"Тип: <b>{CONTENT_TYPE_LABELS.get(kind, kind)}</b>\n"
            f"Кнопок: <b>{len(buttons)}</b>\n"
            f"Активных получателей: <b>{len(recipients)}</b>\n\n"
            "После запуска рассылка выполнится в фоне, а итог придёт в этот чат."
        )
    }
