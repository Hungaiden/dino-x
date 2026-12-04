import logging
import os

from redis import Redis
from rq import Queue, SimpleWorker, Worker

from app.core.config import settings
from app.infrastructure.queue import tasks as _preload_tasks  # noqa: F401

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("ai_worker")


def main() -> None:
    conn = Redis.from_url(settings.REDIS_URL)
    conn.ping()
    queue = Queue(name=settings.AI_QUEUE_NAME, connection=conn)

    # Dùng SimpleWorker khi AI_WORKER_SIMPLE=true (hoặc trên Windows không có fork)
    # để giữ CLIP ONNX model ấm trong RAM giữa các job thay vì cold-load ~350MB mỗi job.
    use_simple = os.environ.get("AI_WORKER_SIMPLE", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    worker_cls = SimpleWorker if (use_simple or not hasattr(os, "fork")) else Worker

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
