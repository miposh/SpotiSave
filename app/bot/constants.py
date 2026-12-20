from app.bot.enums.roles import UserRole
from app.infrastructure.database.models.user import UserModel

OWNER_ID = 340155573


def is_admin(user_row: UserModel | None) -> bool:
    if user_row is None:
        return False
    return user_row.user_id == OWNER_ID or user_row.role in {
        UserRole.ADMIN,
        UserRole.OWNER,
    }


def is_owner(user_row: UserModel | None) -> bool:
    if user_row is None:
        return False
    return user_row.user_id == OWNER_ID or user_row.role == UserRole.OWNER
