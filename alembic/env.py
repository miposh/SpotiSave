from logging.config import fileConfig

from sqlalchemy import create_engine

from alembic import context
from app.config.loader import get_config
from app.infrastructure.database.migrations import build_postgres_url

config = context.config

if config.config_file_name is not None and not config.attributes.get(
    "application_logging_configured"
):
    fileConfig(config.config_file_name)

target_metadata = None


def get_database_url():
    return build_postgres_url(get_config().postgres)


def do_run_migrations(connection):
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_offline() -> None:
    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        do_run_migrations(connection)
        return

    engine = create_engine(get_database_url())
    try:
        with engine.connect() as connection:
            do_run_migrations(connection)
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
