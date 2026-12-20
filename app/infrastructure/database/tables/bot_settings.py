from app.infrastructure.database.connection.base import BaseConnection
from app.infrastructure.database.tables.base import BaseTable


class BotSettingsTable(BaseTable):
    __tablename__ = "bot_settings"

    def __init__(self, connection: BaseConnection):
        self.connection = connection

    async def get_value(self, *, key: str) -> str | None:
        data = await self.connection.fetchone(
            sql="""
                SELECT value
                FROM bot_settings
                WHERE key = %s;
            """,
            params=(key,),
        )
        self._log("get_value", key=key)
        return data.as_dict().get("value")

    async def set_value(self, *, key: str, value: str) -> None:
        await self.connection.execute(
            sql="""
                INSERT INTO bot_settings(key, value)
                VALUES(%s, %s)
                ON CONFLICT (key) DO UPDATE SET
                    value = EXCLUDED.value,
                    updated_at = NOW();
            """,
            params=(key, value),
        )
        self._log("set_value", key=key, value=value)

    async def delete_value(self, *, key: str) -> None:
        await self.connection.execute(
            sql="""
                DELETE FROM bot_settings
                WHERE key = %s;
            """,
            params=(key,),
        )
        self._log("delete_value", key=key)
