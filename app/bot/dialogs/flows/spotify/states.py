from aiogram.fsm.state import State, StatesGroup


class SpotifySG(StatesGroup):
    select_tracks = State()
    search = State()
