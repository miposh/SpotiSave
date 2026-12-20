from aiogram.enums import ParseMode
from pydantic import BaseModel, ConfigDict, Field


class LogsConfig(BaseModel):
    level_name: str = Field(
        default="INFO", description="Log level name (e.g. DEBUG, INFO, WARNING, ERROR)."
    )
    format: str = Field(
        default="%(asctime)s [%(levelname)s] %(message)s",
        description="Log message format.",
    )


class I18nConfig(BaseModel):
    default_locale: str = Field(
        default="en", description="Default locale for the application."
    )
    locales: list[str] = Field(default=["en"], description="List of supported locales.")
    locales_map: dict[str, list[str]] = Field(
        ...,
        description="Mapping of base locales to their fallback locales (e.g. {'en': ['en', 'ru']}).",
    )


class BotConfig(BaseModel):
    token: str = Field(..., description="Telegram bot API token.")
    parse_mode: ParseMode = Field(
        ...,
        description="Default parse mode for sending messages (e.g. HTML, Markdown).",
    )


class PostgresConfig(BaseModel):
    # Dynaconf parses env values as TOML: POSTGRES_PASSWORD=123456 arrives as int.
    model_config = ConfigDict(coerce_numbers_to_str=True)

    name: str = Field(..., description="PostgreSQL database name.")
    host: str = Field(..., description="PostgreSQL server hostname.")
    port: int = Field(..., description="PostgreSQL server port.")
    user: str = Field(..., description="PostgreSQL username.")
    password: str = Field(..., description="PostgreSQL user password.")


class RedisConfig(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)

    host: str = Field(default="localhost", description="Redis server hostname.")
    port: int = Field(default=6379, description="Redis server port.")
    database: int = Field(default=0, description="Redis database index.")
    username: str | None = Field(None, description="Optional Redis username.")
    password: str | None = Field(None, description="Optional Redis password.")


class NatsConfig(BaseModel):
    servers: str | list[str] = Field(..., description="NATS servers.")
    delayed_consumer_subject: str = Field(
        ..., description="NATS subject for delayed consumer."
    )
    delayed_consumer_stream: str = Field(
        ..., description="NATS stream for delayed messages."
    )
    delayed_consumer_durable_name: str = Field(
        ..., description="Durable consumer name for delayed processing."
    )


class CacheConfig(BaseModel):
    use_cache: bool = Field(..., description="Enable or disable in-memory cache usage.")


class SpotifyConfig(BaseModel):
    metadata_url: str = Field(
        default="https://spotsaver.net/api/spotify/",
        description="SpotSaver metadata API endpoint.",
    )
    track_catalog_url: str = Field(
        default="https://muzkach.net/",
        description="HTTP track catalog base URL.",
    )
    album_catalog_url: str = Field(
        default="https://gogi.expert",
        description="HTTP album catalog base URL.",
    )
    http_timeout: float = Field(
        default=25.0,
        gt=0,
        description="HTTP timeout in seconds for Spotify metadata and catalog.",
    )
    max_audio_size: int = Field(
        default=50_000_000,
        gt=0,
        description="Maximum MP3 file size in bytes accepted for Telegram upload.",
    )
    max_concurrent_downloads: int = Field(
        default=1,
        ge=1,
        description="Maximum number of Spotify links processed concurrently.",
    )


class AppConfig(BaseModel):
    logs: LogsConfig
    i18n: I18nConfig
    bot: BotConfig
    postgres: PostgresConfig
    redis: RedisConfig
    nats: NatsConfig
    cache: CacheConfig
    spotify: SpotifyConfig = Field(default_factory=SpotifyConfig)
