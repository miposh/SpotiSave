from aiogram.fsm.state import State, StatesGroup


class AdminSG(StatesGroup):
    menu = State()
    statistics = State()
    settings = State()
    settings_sticker = State()
    users = State()
    user_detail = State()
    admins = State()
    broadcast_content = State()
    broadcast_menu = State()
    broadcast_media = State()
    broadcast_media_upload = State()
    broadcast_edit_text = State()
    broadcast_buttons = State()
    broadcast_confirm = State()
    broadcast_repeat = State()
    broadcast_schedule = State()
    broadcast_schedule_time = State()
