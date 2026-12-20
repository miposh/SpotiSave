import asyncio
import hashlib
import logging
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from alembic import command
from app.config.models import PostgresConfig

logger = logging.getLogger(__name__)


def build_postgres_url(config: PostgresConfig) -> URL:
    return URL.create(
        drivername="postgresql+psycopg",
        username=config.user,
        password=config.password,
        host=config.host,
        port=config.port,
        database=config.name,
    )


def _build_alembic_config(project_root: Path) -> Config:
    alembic_config = Config(str(project_root / "alembic.ini"))
    alembic_config.set_main_option("script_location", str(project_root / "alembic"))
    alembic_config.attributes["application_logging_configured"] = True
    return alembic_config


def _advisory_lock_key(database_name: str) -> int:
    digest = hashlib.sha256(database_name.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=True)


def _apply_pending_migrations_sync(
    project_root: Path, postgres: PostgresConfig
) -> list[str]:
    alembic_config = _build_alembic_config(project_root)
    script = ScriptDirectory.from_config(alembic_config)
    heads = script.get_heads()
    if len(heads) != 1:
        raise RuntimeError(
            f"Expected exactly one Alembic head, got {len(heads)}: {heads}"
        )

    head = heads[0]
    engine = create_engine(build_postgres_url(postgres), pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            lock_key = _advisory_lock_key(postgres.name)
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(%s)", (lock_key,))

            migration_context = MigrationContext.configure(connection)
            current = migration_context.get_current_revision()
            if current == head:
                logger.info(
                    "Database schema is already up to date at revision %s", current
                )
                return []

            pending = list(script.iterate_revisions(head, current))
            if not pending:
                raise RuntimeError(
                    f"Database revision {current!r} is not on the migration path "
                    f"to head {head!r}"
                )

            revision_ids = [revision.revision for revision in reversed(pending)]
            logger.info(
                "Applying %d pending database migration(s): %s",
                len(revision_ids),
                ", ".join(revision_ids),
            )
            alembic_config.attributes["connection"] = connection
            try:
                command.upgrade(alembic_config, "head")
            finally:
                alembic_config.attributes.pop("connection", None)

            logger.info("Database migrations applied successfully")
            return revision_ids
    except Exception:
        logger.exception("Cannot apply database migrations")
        raise
    finally:
        engine.dispose()


async def apply_pending_migrations(
    project_root: Path, postgres: PostgresConfig
) -> list[str]:
    return await asyncio.to_thread(
        _apply_pending_migrations_sync, project_root, postgres
    )
