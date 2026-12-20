import logging
from datetime import datetime, timezone
from typing import Any

from app.bot.enums.roles import UserRole
from app.infrastructure.database.connection.base import BaseConnection
from app.infrastructure.database.models.user import UserModel
from app.infrastructure.database.query.results import SingleQueryResult
from app.infrastructure.database.tables.base import BaseTable
from app.infrastructure.database.tables.enums.users import UsersTableAction

logger = logging.getLogger(__name__)

USER_FIELDS = """
    id,
    user_id,
    first_name,
    username,
    created_at,
    tz_region,
    tz_offset,
    longitude,
    latitude,
    language,
    role,
    is_alive,
    banned
"""


class UsersTable(BaseTable):
    __tablename__ = "users"

    def __init__(self, connection: BaseConnection):
        self.connection = connection

    async def add(
        self,
        *,
        user_id: int,
        first_name: str | None,
        username: str | None,
        language: str,
        role: UserRole,
        is_alive: bool = True,
        banned: bool = False,
    ) -> None:
        await self.connection.execute(
            sql="""
                INSERT INTO users(
                    user_id, first_name, username, language, role, is_alive, banned
                )
                VALUES(%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    first_name = EXCLUDED.first_name,
                    username = EXCLUDED.username,
                    is_alive = TRUE;
            """,
            params=(user_id, first_name, username, language, role, is_alive, banned),
        )
        self._log(
            UsersTableAction.ADD,
            user_id=user_id,
            created_at=datetime.now(timezone.utc),
            first_name=first_name,
            username=username,
            language=language,
            role=role,
            is_alive=is_alive,
            banned=banned,
        )

    async def delete(self, *, user_id: int) -> None:
        await self.connection.execute(
            sql="""
                DELETE FROM users WHERE user_id = %s;
            """,
            params=(user_id,),
        )
        self._log(UsersTableAction.DELETE, user_id=user_id)

    async def get_user(self, *, user_id: int) -> UserModel | None:
        data: SingleQueryResult = await self.connection.fetchone(
            sql=f"""
                SELECT {USER_FIELDS}
                FROM users
                WHERE users.user_id = %s
            """,
            params=(user_id,),
        )
        user_model: UserModel | None = data.to_model(model=UserModel)

        self._log(UsersTableAction.GET_USER, user_id=user_id)

        return user_model

    async def update_profile(
        self, *, user_id: int, first_name: str | None, username: str | None
    ) -> None:
        await self.connection.execute(
            sql="""
                UPDATE users
                SET first_name = %s,
                    username = %s,
                    is_alive = TRUE
                WHERE user_id = %s
            """,
            params=(first_name, username, user_id),
        )
        self._log(
            UsersTableAction.UPDATE_PROFILE,
            user_id=user_id,
            first_name=first_name,
            username=username,
        )

    async def update_alive_status(self, *, user_id: int, is_alive: bool = True) -> None:
        await self.connection.execute(
            sql="""
                UPDATE users
                SET is_alive = %s
                WHERE user_id = %s
            """,
            params=(is_alive, user_id),
        )
        self._log(
            UsersTableAction.UPDATE_ALIVE_STATUS, user_id=user_id, is_alive=is_alive
        )

    async def update_user_lang(self, *, user_id: int, user_lang: str) -> UserModel:
        data = await self.connection.update_and_fetchone(
            sql="""
                UPDATE users
                SET language = %s
                WHERE user_id = %s
                RETURNING *;
            """,
            params=(user_lang, user_id),
        )
        self._log(
            UsersTableAction.UPDATE_USER_LANG, user_id=user_id, user_lang=user_lang
        )
        return data.to_model(model=UserModel, raise_if_empty=True)

    async def update_banned_status(self, *, user_id: int, banned: bool = False) -> None:
        await self.connection.execute(
            sql="""
                UPDATE users
                SET banned = %s
                WHERE user_id = %s
            """,
            params=(banned, user_id),
        )
        self._log(UsersTableAction.UPDATE_BANNED_STATUS, user_id=user_id, banned=banned)

    async def update_role(self, *, user_id: int, role: UserRole) -> None:
        await self.connection.execute(
            sql="""
                UPDATE users
                SET role = %s
                WHERE user_id = %s
            """,
            params=(role, user_id),
        )
        self._log(UsersTableAction.UPDATE_ROLE, user_id=user_id, role=role)

    async def get_statistics(self) -> dict[str, Any]:
        data = await self.connection.fetchone(
            sql="""
                SELECT
                    COUNT(*) AS total,
                    COUNT(*) FILTER (WHERE is_alive) AS active,
                    COUNT(*) FILTER (WHERE banned) AS banned,
                    COUNT(*) FILTER (WHERE role IN ('admin', 'owner')) AS admins,
                    COUNT(*) FILTER (
                        WHERE created_at >= date_trunc('day', NOW())
                    ) AS new_today,
                    COUNT(*) FILTER (
                        WHERE created_at >= NOW() - INTERVAL '7 days'
                    ) AS new_week,
                    COUNT(*) FILTER (
                        WHERE created_at >= date_trunc('month', NOW())
                    ) AS new_month
                FROM users;
            """
        )
        return data.as_dict()

    async def list_users(self, *, limit: int = 100) -> list[UserModel]:
        data = await self.connection.fetchmany(
            sql=f"""
                SELECT {USER_FIELDS}
                FROM users
                ORDER BY created_at DESC
                LIMIT %s;
            """,
            params=(limit,),
        )
        return data.to_models(model=UserModel) or []

    async def list_admins(self) -> list[UserModel]:
        data = await self.connection.fetchmany(
            sql=f"""
                SELECT {USER_FIELDS}
                FROM users
                WHERE role IN ('admin', 'owner')
                ORDER BY
                    CASE role WHEN 'owner' THEN 0 ELSE 1 END,
                    created_at;
            """
        )
        return data.to_models(model=UserModel) or []

    async def list_recipient_ids(self) -> list[int]:
        data = await self.connection.fetchmany(
            sql="""
                SELECT user_id
                FROM users
                WHERE is_alive = TRUE AND banned = FALSE
                ORDER BY id;
            """
        )
        return [row["user_id"] for row in data]
