import logging

from aiogram import Bot
from nats.aio.client import Client
from nats.js.api import RetentionPolicy, StorageType, StreamConfig
from nats.js.client import JetStreamContext
from nats.js.errors import NotFoundError

from app.services.delay_service.consumer import DelayedMessageConsumer

logger = logging.getLogger(__name__)


async def ensure_delayed_stream(
    js: JetStreamContext,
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
        max_age=30 * 24 * 60 * 60,
    )
    await js.add_stream(stream_config)
    logger.info("Created NATS JetStream stream `%s`", stream)


async def start_delayed_consumer(
    nc: Client,
    js: JetStreamContext,
    bot: Bot,
    subject: str,
    stream: str,
    durable_name: str,
) -> None:
    await ensure_delayed_stream(js=js, stream=stream, subject=subject)
    consumer = DelayedMessageConsumer(
        nc=nc, js=js, bot=bot, subject=subject, stream=stream, durable_name=durable_name
    )
    logger.info("Start delayed message consumer")
    await consumer.start()
