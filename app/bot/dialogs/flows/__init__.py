from .admin.dialogs import admin_dialog
from .settings.dialogs import settings_dialog
from .start.dialogs import start_dialog

__all__ = ["dialogs"]

dialogs = [
    admin_dialog,
    settings_dialog,
    start_dialog,
]
