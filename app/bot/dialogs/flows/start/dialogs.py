from pathlib import Path

from aiogram.enums import ContentType
from aiogram_dialog import Dialog, Window
from aiogram_dialog.widgets.media import StaticMedia
from aiogram_dialog.widgets.text import Format

from app.bot.dialogs.flows.start.getters import get_hello
from app.bot.dialogs.flows.start.states import StartSG
from app.bot.dialogs.widgets.i18n import I18nFormat

WELCOME_IMAGE_PATH = Path(__file__).resolve().parents[3] / "assets" / "welcome.png"

start_dialog = Dialog(
    Window(
        StaticMedia(
            path=WELCOME_IMAGE_PATH,
            type=ContentType.PHOTO,
        ),
        Format("{hello}"),
        I18nFormat("bot-desription"),
        getter=get_hello,
        state=StartSG.start,
    ),
)
