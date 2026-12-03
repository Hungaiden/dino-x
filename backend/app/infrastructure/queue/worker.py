import logging
import os

from redis import Redis
from rq import Queue, SimpleWorker, Worker

from app.core.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("ai_worker")


def main() -> None:
    conn = Redis.from_url(settings.REDIS_URL)
    conn.ping()
    queue = Queue(name=settings.AI_QUEUE_NAME, connection=conn)
    worker_cls = Worker if hasattr(os, "fork") else SimpleWorker

    logger.info(
        "Starting %s listening on queue '%s' (%s)...",
        worker_cls.__name__,
        settings.AI_QUEUE_NAME,
        settings.REDIS_URL,
    )
    worker = worker_cls([queue], connection=conn)
    worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
