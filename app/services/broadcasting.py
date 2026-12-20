import asyncio
import logging
from typing import Any

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaAudio,
    InputMediaDocument,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
    MessageEntity,
)

from app.infrastructure.database.db import DB

logger = logging.getLogger(__name__)

ALBUM_BUTTONS_TEXT = "⬆️"

CONTENT_TYPE_LABELS = {
    "text": "текст",
    "photo": "изображение",
    "video": "видео",
    "document": "документ",
    "audio": "аудио",
    "animation": "GIF/анимация",
    "voice": "голосовое сообщение",
    "video_note": "видеосообщение",
    "sticker": "стикер",
    "album": "альбом",
}


def serialize_entities(entities: list[MessageEntity] | None) -> list[dict[str, Any]]:
    return [
        entity.model_dump(mode="json", exclude_none=True) for entity in entities or []
    ]


def deserialize_entities(
    items: list[dict[str, Any]] | None,
) -> list[MessageEntity] | None:
    if not items:
        return None
    return [MessageEntity.model_validate(item) for item in items]


def _media_draft(kind: str, file_id: str, message: Message) -> dict[str, Any]:
    return {
        "kind": kind,
        "file_id": file_id,
        "caption": message.caption or "",
        "caption_entities": serialize_entities(message.caption_entities),
        "has_spoiler": message.has_media_spoiler,
        "show_caption_above_media": message.show_caption_above_media,
    }


def extract_single_draft(message: Message) -> dict[str, Any] | None:
    if message.media_group_id:
        return None

    if message.text:
        return {
            "kind": "text",
            "text": message.text,
            "entities": serialize_entities(message.entities),
        }
    if message.photo:
        return _media_draft("photo", message.photo[-1].file_id, message)
    if message.animation:
        return _media_draft("animation", message.animation.file_id, message)
    if message.video:
        return _media_draft("video", message.video.file_id, message)
    if message.document:
        return _media_draft("document", message.document.file_id, message)
    if message.audio:
        return _media_draft("audio", message.audio.file_id, message)
    if message.voice:
        return _media_draft("voice", message.voice.file_id, message)
    if message.video_note:
        return {
            "kind": "video_note",
            "file_id": message.video_note.file_id,
            "caption": "",
            "caption_entities": [],
        }
    if message.sticker:
        return {
            "kind": "sticker",
            "file_id": message.sticker.file_id,
            "caption": "",
            "caption_entities": [],
        }
    return None


def extract_album_item(message: Message) -> dict[str, Any] | None:
    item: dict[str, Any] | None = None
    if message.photo:
        item = _media_draft("photo", message.photo[-1].file_id, message)
    elif message.video:
        item = _media_draft("video", message.video.file_id, message)
    elif message.document:
        item = _media_draft("document", message.document.file_id, message)
    elif message.audio:
        item = _media_draft("audio", message.audio.file_id, message)

    if item is not None:
        item["message_id"] = message.message_id
    return item


def _build_inline_button(button: dict[str, Any]) -> InlineKeyboardButton:
    kwargs: dict[str, Any] = {
        "text": button["text"],
        "url": button["url"],
    }
    if button.get("icon_custom_emoji_id"):
        kwargs["icon_custom_emoji_id"] = button["icon_custom_emoji_id"]
    if button.get("style"):
        kwargs["style"] = button["style"]
    return InlineKeyboardButton(**kwargs)


def count_buttons(buttons: list[Any] | None) -> int:
    if not buttons:
        return 0
    total = 0
    for entry in buttons:
        if isinstance(entry, list):
            total += len(entry)
        elif isinstance(entry, dict):
            total += 1
    return total


def build_reply_markup(buttons: list[Any]) -> InlineKeyboardMarkup | None:
    if not buttons:
        return None

    keyboard: list[list[InlineKeyboardButton]] = []
    for entry in buttons:
        if isinstance(entry, list):
            row = [_build_inline_button(button) for button in entry]
            if row:
                keyboard.append(row)
        elif isinstance(entry, dict):
            keyboard.append([_build_inline_button(entry)])
    return InlineKeyboardMarkup(inline_keyboard=keyboard) if keyboard else None


def _caption_kwargs(
    caption: str | None, entities: list[dict[str, Any]] | None
) -> dict[str, Any]:
    if not caption:
        return {"caption": None, "caption_entities": None, "parse_mode": None}
    return {
        "caption": caption,
        "caption_entities": deserialize_entities(entities),
        "parse_mode": None,
    }


def _visual_media_kwargs(item: dict[str, Any]) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if item.get("has_spoiler") is not None:
        kwargs["has_spoiler"] = item["has_spoiler"]
    if item.get("show_caption_above_media") is not None:
        kwargs["show_caption_above_media"] = item["show_caption_above_media"]
    return kwargs


def _build_input_media(item: dict[str, Any], caption_edited: bool, is_first: bool):
    caption = item.get("caption") or ""
    entities = item.get("caption_entities")
    if caption_edited:
        caption = item.get("edited_caption", "") if is_first else ""
        entities = item.get("edited_caption_entities") if is_first else None

    kwargs = _caption_kwargs(caption, entities)
    kind = item["kind"]
    if kind == "photo":
        return InputMediaPhoto(
            media=item["file_id"], **kwargs, **_visual_media_kwargs(item)
        )
    if kind == "video":
        return InputMediaVideo(
            media=item["file_id"], **kwargs, **_visual_media_kwargs(item)
        )
    if kind == "document":
        return InputMediaDocument(media=item["file_id"], **kwargs)
    if kind == "audio":
        return InputMediaAudio(media=item["file_id"], **kwargs)
    raise ValueError(f"Unsupported album media kind: {kind}")


async def send_draft(
    bot: Bot,
    *,
    chat_id: int,
    draft: dict[str, Any],
    buttons: list[dict[str, Any]] | None = None,
    disable_notification: bool = False,
):
    reply_markup = build_reply_markup(buttons or [])
    kind = draft["kind"]

    if kind == "text":
        return await bot.send_message(
            chat_id=chat_id,
            text=draft.get("text") or "",
            entities=deserialize_entities(draft.get("entities")),
            parse_mode=None,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
        )

    if kind == "album":
        caption_edited = bool(draft.get("caption_edited"))
        items = sorted(draft.get("items", []), key=lambda item: item["message_id"])
        media = [
            _build_input_media(item, caption_edited, index == 0)
            for index, item in enumerate(items[:10])
        ]
        sent_messages = await bot.send_media_group(
            chat_id=chat_id,
            media=media,
            disable_notification=disable_notification,
        )
        # Telegram does not support inline keyboards on media groups. When an
        # album has buttons, they are sent immediately after it in a compact
        # separate message.
        if reply_markup:
            await bot.send_message(
                chat_id=chat_id,
                text=ALBUM_BUTTONS_TEXT,
                parse_mode=None,
                reply_markup=reply_markup,
                disable_notification=disable_notification,
            )
        return sent_messages

    file_id = draft["file_id"]
    caption_kwargs = _caption_kwargs(
        draft.get("caption") or "", draft.get("caption_entities")
    )
    visual_kwargs = _visual_media_kwargs(draft)

    if kind == "photo":
        return await bot.send_photo(
            chat_id=chat_id,
            photo=file_id,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
            **caption_kwargs,
            **visual_kwargs,
        )
    if kind == "video":
        return await bot.send_video(
            chat_id=chat_id,
            video=file_id,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
            **caption_kwargs,
            **visual_kwargs,
        )
    if kind == "document":
        return await bot.send_document(
            chat_id=chat_id,
            document=file_id,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
            **caption_kwargs,
        )
    if kind == "audio":
        return await bot.send_audio(
            chat_id=chat_id,
            audio=file_id,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
            **caption_kwargs,
        )
    if kind == "animation":
        return await bot.send_animation(
            chat_id=chat_id,
            animation=file_id,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
            **caption_kwargs,
            **visual_kwargs,
        )
    if kind == "voice":
        return await bot.send_voice(
            chat_id=chat_id,
            voice=file_id,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
            **caption_kwargs,
        )
    if kind == "video_note":
        return await bot.send_video_note(
            chat_id=chat_id,
            video_note=file_id,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
        )
    if kind == "sticker":
        return await bot.send_sticker(
            chat_id=chat_id,
            sticker=file_id,
            reply_markup=reply_markup,
            disable_notification=disable_notification,
        )

    raise ValueError(f"Unsupported broadcast content kind: {kind}")


async def _send_with_retry(
    bot: Bot,
    *,
    chat_id: int,
    draft: dict[str, Any],
    buttons: list[dict[str, Any]],
    disable_notification: bool = False,
):
    while True:
        try:
            return await send_draft(
                bot,
                chat_id=chat_id,
                draft=draft,
                buttons=buttons,
                disable_notification=disable_notification,
            )
        except TelegramRetryAfter as error:
            await asyncio.sleep(error.retry_after)


async def broadcast_draft(
    *,
    bot: Bot,
    db: DB,
    draft: dict[str, Any],
    buttons: list[dict[str, Any]],
    admin_id: int,
    disable_notification: bool = False,
    pin_message: bool = False,
) -> None:
    recipient_ids = await db.users.list_recipient_ids()
    sent = 0
    blocked = 0
    failed = 0

    for user_id in recipient_ids:
        try:
            result = await _send_with_retry(
                bot,
                chat_id=user_id,
                draft=draft,
                buttons=buttons,
                disable_notification=disable_notification,
            )
            sent += 1
            if pin_message:
                first_msg = result[0] if isinstance(result, list) and result else result
                if isinstance(first_msg, Message):
                    try:
                        await bot.pin_chat_message(
                            chat_id=user_id,
                            message_id=first_msg.message_id,
                            disable_notification=disable_notification,
                        )
                    except TelegramBadRequest:
                        pass
        except TelegramForbiddenError:
            blocked += 1
            await db.users.update_alive_status(user_id=user_id, is_alive=False)
        except TelegramBadRequest as error:
            failed += 1
            logger.warning("Broadcast to %s failed: %s", user_id, error)
        except Exception:
            failed += 1
            logger.exception("Unexpected broadcast error for user %s", user_id)
        await asyncio.sleep(0.04)

    content_label = CONTENT_TYPE_LABELS.get(draft["kind"], draft["kind"])
    await bot.send_message(
        chat_id=admin_id,
        text=(
            "Рассылка завершена.\n\n"
            f"Тип: {content_label}\n"
            f"Получателей в базе: {len(recipient_ids)}\n"
            f"Доставлено: {sent}\n"
            f"Бот заблокирован: {blocked}\n"
            f"Ошибок: {failed}"
        ),
    )
