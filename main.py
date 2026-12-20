import asyncio
import logging
from pathlib import Path

from app.bot.bot import main as start_bot
from app.config.loader import get_config
from app.config.models import AppConfig
from app.infrastructure.database.migrations import apply_pending_migrations


async def main() -> None:
    PROJECT_ROOT = Path(__file__).resolve().parent
    config: AppConfig = get_config()

    logging.basicConfig(
        level=config.logs.level_name.upper(),
        format=config.logs.format,
    )
    await apply_pending_migrations(project_root=PROJECT_ROOT, postgres=config.postgres)
    await start_bot(project_root=PROJECT_ROOT, config=config)


asyncio.run(main())
