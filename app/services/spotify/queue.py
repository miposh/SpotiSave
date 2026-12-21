"""NATS JetStream work-queue producer and async worker pool for Spotify downloads."""

import asyncio
import json
import logging
from dataclasses import asdict, dataclass
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import FSInputFile
from fluentogram import TranslatorHub, TranslatorRunner
from httpx import HTTPError
from nats.aio.msg import Msg
from nats.errors import TimeoutError as NatsTimeoutError
from nats.js.api import ConsumerConfig, RetentionPolicy, StorageType, StreamConfig
from nats.js.client import JetStreamContext
from nats.js.errors import NotFoundError

from app.services.spotify.downloader import (
    DownloadedTrack,
    SpotifyDownloadService,
    TrackUnavailable,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SpotifyDownloadJob:
    chat_id: int
    user_id: int
    locale: str
    kind: str
    title: str | None
    items: list[dict[str, object]]
    track_url: str | None = None

    def to_bytes(self) -> bytes:
        return json.dumps(asdict(self), ensure_ascii=False).encode("utf-8")

    @classmethod
    def from_bytes(cls, payload: bytes) -> "SpotifyDownloadJob":
        raw = json.loads(payload.decode("utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Download job payload must be a JSON object")
        items = raw.get("items")
        if not isinstance(items, list):
            items = []
        return cls(
            chat_id=int(raw["chat_id"]),
            user_id=int(raw["user_id"]),
            locale=str(raw.get("locale") or "ru"),
            kind=str(raw.get("kind") or "track"),
            title=str(raw["title"]) if raw.get("title") else None,
            items=[item for item in items if isinstance(item, dict)],
            track_url=str(raw["track_url"]) if raw.get("track_url") else None,
        )


async def ensure_spotify_download_stream(
    js: JetStreamContext,
    *,
    stream: str,
    subject: str,
) -> None:
    try:
        await js.stream_info(stream)
        return
    except NotFoundError:
        pass

    stream_config = StreamConfig(
        name=stream,
        subjects=[subject],
        retention=RetentionPolicy.WORK_QUEUE,
        storage=StorageType.FILE,
        max_age=24 * 60 * 60,
    )
    await js.add_stream(stream_config)
    logger.info("Created NATS JetStream stream `%s`", stream)


class SpotifyDownloadQueue:
    def __init__(self, js: JetStreamContext, subject: str) -> None:
        self._js = js
        self._subject = subject

    async def enqueue(self, job: SpotifyDownloadJob) -> int:
        ack = await self._js.publish(self._subject, job.to_bytes())
        return ack.seq


def _translate_track_error(i18n: TranslatorRunner, error: TrackUnavailable) -> str:
    return i18n.get(f"spotify-error-{error.code}") or str(error)


async def _send_audio_with_retry(
    bot: Bot, chat_id: int, track: DownloadedTrack
) -> None:
    audio = FSInputFile(track.path)
    for attempt in range(2):
        try:
            await bot.send_audio(
                chat_id=chat_id,
                audio=audio,
                title=track.title,
                performer=track.artist,
                duration=track.duration,
            )
            return
        except TelegramRetryAfter as error:
            if attempt == 1:
                raise
            await asyncio.sleep(error.retry_after)


async def _safe_send_text(bot: Bot, chat_id: int, text: str) -> bool:
    try:
        await bot.send_message(chat_id=chat_id, text=text)
        return True
    except TelegramForbiddenError:
        return False
    except TelegramAPIError:
        logger.exception("Failed to send status message to chat_id=%s", chat_id)
        return False


class SpotifyDownloadWorker:
    def __init__(
        self,
        *,
        js: JetStreamContext,
        bot: Bot,
        downloader: SpotifyDownloadService,
        translator_hub: TranslatorHub,
        stream: str,
        subject: str,
        durable_name: str,
        concurrency: int = 3,
    ) -> None:
        self._js = js
        self._bot = bot
        self._downloader = downloader
        self._translator_hub = translator_hub
        self._stream = stream
        self._subject = subject
        self._durable_name = durable_name
        self._concurrency = max(1, concurrency)

    async def run(self) -> None:
        await ensure_spotify_download_stream(
            self._js, stream=self._stream, subject=self._subject
        )
        subscription = await self._js.pull_subscribe(
            subject=self._subject,
            durable=self._durable_name,
            stream=self._stream,
            config=ConsumerConfig(ack_wait=600, max_deliver=2),
        )
        logger.info(
            "Start Spotify download worker pool (concurrency=%s, stream=%s)",
            self._concurrency,
            self._stream,
        )
        workers = [
            asyncio.create_task(self._worker_loop(subscription, worker_id=idx))
            for idx in range(1, self._concurrency + 1)
        ]
        try:
            await asyncio.gather(*workers)
        except asyncio.CancelledError:
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            raise

    async def _worker_loop(self, subscription, *, worker_id: int) -> None:
        while True:
            try:
                messages = await subscription.fetch(1, timeout=2.0)
            except NatsTimeoutError:
                continue
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception(
                    "Spotify worker #%s failed fetching from NATS", worker_id
                )
                await asyncio.sleep(1.0)
                continue

            for msg in messages:
                await self._handle_message(msg)

    async def _handle_message(self, msg: Msg) -> None:
        try:
            job = SpotifyDownloadJob.from_bytes(msg.data)
        except (ValueError, KeyError, UnicodeDecodeError):
            logger.exception("Dropping malformed Spotify download job")
            await msg.term()
            return

        try:
            await self._process_job(job, msg)
        except asyncio.CancelledError:
            try:
                await msg.nak()
            except Exception:
                pass
            raise
        except Exception:
            logger.exception(
                "Unhandled error while processing Spotify download job for chat_id=%s",
                job.chat_id,
            )
            i18n = self._translator_hub.get_translator_by_locale(job.locale)
            await _safe_send_text(
                self._bot, job.chat_id, i18n.spotify.download.failed()
            )
        await msg.ack()

    async def _process_job(self, job: SpotifyDownloadJob, msg: Msg) -> None:
        i18n = self._translator_hub.get_translator_by_locale(job.locale)
        is_collection = job.kind in {"album", "playlist"}

        async with self._downloader.create_client() as client:
            items: list[dict[str, object]] = list(job.items)
            if not items and job.track_url:
                try:
                    collection = await self._downloader.get_spotify_items(
                        client, job.track_url
                    )
                except TrackUnavailable as error:
                    await _safe_send_text(
                        self._bot,
                        job.chat_id,
                        escape(_translate_track_error(i18n, error), quote=False),
                    )
                    return
                except (HTTPError, OSError, ValueError):
                    logger.exception("Spotify metadata lookup failed in worker")
                    await _safe_send_text(
                        self._bot, job.chat_id, i18n.spotify.metadata.failed()
                    )
                    return
                items = [
                    item for item in collection.items if isinstance(item, dict)
                ]

            if not items:
                await _safe_send_text(
                    self._bot, job.chat_id, i18n.spotify.error.no.tracks.found()
                )
                return

            total = len(items)
            width = max(2, len(str(total)))
            missing: list[str] = []

            for number, item in enumerate(items, start=1):
                try:
                    await msg.in_progress()
                except Exception:
                    pass

                try:
                    with TemporaryDirectory(prefix="spotsaver-bot-") as temp_dir:
                        prefix = f"{number:0{width}d} - " if is_collection else ""
                        track = await self._downloader.download_item(
                            client,
                            item,
                            Path(temp_dir),
                            prefix=prefix,
                        )
                        await _send_audio_with_retry(self._bot, job.chat_id, track)
                    continue
                except TelegramForbiddenError:
                    logger.info(
                        "Stopping Spotify job for chat_id=%s: bot blocked by user",
                        job.chat_id,
                    )
                    return
                except TrackUnavailable as error:
                    reason = _translate_track_error(i18n, error)
                except (HTTPError, OSError, ValueError):
                    logger.exception("HTTP audio download failed in worker")
                    reason = i18n.spotify.download.failed()
                except TelegramAPIError:
                    logger.exception("Telegram audio upload failed in worker")
                    reason = i18n.spotify.upload.failed()

                if not is_collection:
                    await _safe_send_text(
                        self._bot, job.chat_id, escape(reason, quote=False)
                    )
                    return

                raw_name = item.get("title")
                name = str(raw_name) if raw_name else i18n.spotify.untitled.track()
                missing.append(
                    f"{number:02d}. {escape(name[:120], quote=False)} — "
                    f"{escape(reason, quote=False)}"
                )

            if is_collection:
                await _safe_send_text(
                    self._bot,
                    job.chat_id,
                    i18n.spotify.collection.done(
                        downloaded=total - len(missing),
                        total=total,
                    ),
                )
                if missing:
                    missing_header = i18n.spotify.missing.header()
                    for start in range(0, len(missing), 10):
                        chunk = "\n".join(missing[start : start + 10])
                        await _safe_send_text(
                            self._bot, job.chat_id, f"{missing_header}\n{chunk}"
                        )
