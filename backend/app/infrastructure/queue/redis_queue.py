import logging
import threading
import uuid
from typing import Any

from fastapi import BackgroundTasks
from redis import ConnectionPool, Redis
from rq import Queue, Retry
from rq.exceptions import NoSuchJobError
from rq.job import Job

from app.core.config import settings
from app.infrastructure.queue.tasks import (
    mark_post_ai_pipeline_failed,
    run_post_ai_pipeline_job,
)

logger = logging.getLogger(__name__)


class AIJobQueue:
    """
    Adapter hàng đợi bất đồng bộ cho AI Pipeline (Detect -> CLIP -> OCR -> Matching).
    Hỗ trợ 3 chế độ QUEUE_BACKEND:
    - "redis": Bắt buộc đẩy job sang Redis RQ Worker (lỗi nếu Redis offline).
    - "background_tasks": Dùng FastAPI BackgroundTasks trong cùng tiến trình.
    - "auto": Ưu tiên Redis RQ; tự động fallback BackgroundTasks nếu Redis chưa bật.
    """

    def __init__(
        self,
        *,
        backend: str | None = None,
        redis_url: str | None = None,
        queue_name: str | None = None,
        job_timeout: int | None = None,
        max_retries: int | None = None,
    ) -> None:
        raw_backend = (backend or settings.QUEUE_BACKEND).strip().lower()
        if raw_backend not in {"redis", "background_tasks", "auto"}:
            logger.warning("Unknown QUEUE_BACKEND '%s', falling back to 'auto'", raw_backend)
            raw_backend = "auto"

        self.backend = raw_backend
        self.redis_url = redis_url or settings.REDIS_URL
        self.queue_name = queue_name or settings.AI_QUEUE_NAME
        self.job_timeout = int(
            job_timeout if job_timeout is not None else settings.AI_JOB_TIMEOUT_SECONDS
        )
        self.max_retries = max(
            0,
            int(max_retries if max_retries is not None else settings.AI_JOB_MAX_RETRIES),
        )
        self._conn_lock = threading.Lock()
        self._redis_pool: ConnectionPool | None = None
        self._redis_client: Redis | None = None

    @staticmethod
    def build_post_job_id(post_id: uuid.UUID) -> str:
        # RQ 3.x only permits letters, numbers, underscores, and dashes in custom job_id
        return f"post-ai-{post_id}"

    def _get_connection(self) -> Redis:
        if self._redis_client is None:
            with self._conn_lock:
                if self._redis_client is None:
                    self._redis_pool = ConnectionPool.from_url(
                        self.redis_url,
                        max_connections=20,
                        socket_connect_timeout=2,
                        socket_timeout=5,
                    )
                    self._redis_client = Redis(connection_pool=self._redis_pool)
        return self._redis_client

    def _get_queue(self, conn: Redis) -> Queue:
        return Queue(name=self.queue_name, connection=conn)

    def _enqueue_via_redis(
        self,
        post_id: uuid.UUID,
        *,
        force_reprocess: bool,
        run_matching: bool,
    ) -> dict[str, str]:
        conn = self._get_connection()
        conn.ping()
        queue = self._get_queue(conn)
        job_id = self.build_post_job_id(post_id)

        try:
            existing_job = Job.fetch(job_id, connection=conn)
            existing_status = existing_job.get_status(refresh=False)
            status_val = str(
                existing_status.value if hasattr(existing_status, "value") else existing_status
            )
            if status_val in {"queued", "started", "scheduled", "deferred"}:
                if not force_reprocess:
                    logger.info(
                        "Skipping duplicate enqueue for post %s (job %s already %s).",
                        post_id,
                        existing_job.id,
                        status_val,
                    )
                    return {"job_id": str(existing_job.id), "backend": "redis"}
                # Force reprocess while another job is active -> use distinct job_id instead of corrupting active job
                job_id = f"{job_id}-{uuid.uuid4().hex[:8]}"
            elif status_val in {"finished", "failed", "stopped", "canceled"}:
                existing_job.delete()
        except NoSuchJobError:
            pass

        retry_cfg = (
            Retry(max=self.max_retries, interval=[10, 30, 60][: self.max_retries] or [10])
            if self.max_retries > 0
            else None
        )
        job = queue.enqueue(
            run_post_ai_pipeline_job,
            str(post_id),
            force_reprocess=force_reprocess,
            run_matching=run_matching,
            job_id=job_id,
            job_timeout=self.job_timeout,
            retry=retry_cfg,
            on_failure=mark_post_ai_pipeline_failed,
            result_ttl=3600,
            failure_ttl=86400,
        )
        return {"job_id": str(job.id), "backend": "redis"}

    def cancel_post_job(self, post_id: uuid.UUID) -> bool:
        """Hủy và xóa job RQ (nếu còn tồn tại) khi bài đăng bị xóa."""
        if self.backend == "background_tasks":
            return False
        try:
            conn = self._get_connection()
            job = Job.fetch(self.build_post_job_id(post_id), connection=conn)
            try:
                job.cancel()
            except Exception:
                pass
            job.delete()
            return True
        except NoSuchJobError:
            return False
        except Exception as err:
            logger.debug("Could not cancel RQ job for post %s: %s", post_id, err)
            return False

    @staticmethod
    def _enqueue_via_background_tasks(
        post_id: uuid.UUID,
        *,
        background_tasks: BackgroundTasks | None,
        force_reprocess: bool,
        run_matching: bool,
    ) -> dict[str, str]:
        if background_tasks is None:
            run_post_ai_pipeline_job(
                str(post_id),
                force_reprocess=force_reprocess,
                run_matching=run_matching,
            )
            return {"job_id": f"sync-{post_id}", "backend": "sync_fallback"}

        background_tasks.add_task(
            run_post_ai_pipeline_job,
            str(post_id),
            force_reprocess=force_reprocess,
            run_matching=run_matching,
        )
        return {"job_id": f"bg-{post_id}", "backend": "background_tasks"}

    def enqueue_post_pipeline(
        self,
        post_id: uuid.UUID,
        *,
        background_tasks: BackgroundTasks | None = None,
        force_reprocess: bool = False,
        run_matching: bool = True,
    ) -> dict[str, str]:
        """Đẩy job xử lý AI cho một bài đăng vào Redis hoặc fallback sang BackgroundTasks."""
        if self.backend == "background_tasks":
            return self._enqueue_via_background_tasks(
                post_id,
                background_tasks=background_tasks,
                force_reprocess=force_reprocess,
                run_matching=run_matching,
            )

        try:
            return self._enqueue_via_redis(
                post_id,
                force_reprocess=force_reprocess,
                run_matching=run_matching,
            )
        except Exception as err:
            if self.backend == "redis":
                raise RuntimeError(f"Redis queue unavailable at {self.redis_url}: {err}") from err

            logger.warning(
                "Redis unavailable (%s), falling back to BackgroundTasks for post %s.",
                err,
                post_id,
            )
            return self._enqueue_via_background_tasks(
                post_id,
                background_tasks=background_tasks,
                force_reprocess=force_reprocess,
                run_matching=run_matching,
            )

    def get_post_job_status(self, post_id: uuid.UUID) -> str | None:
        """Tra cứu trạng thái job RQ của bài đăng trong Redis (None nếu không có hoặc Redis offline)."""
        if self.backend == "background_tasks":
            return None

        try:
            conn = self._get_connection()
            job = Job.fetch(self.build_post_job_id(post_id), connection=conn)
            status = job.get_status(refresh=False)
            return str(status.value if hasattr(status, "value") else status)
        except NoSuchJobError:
            return None
        except Exception as err:
            logger.debug("Could not fetch RQ job status for post %s: %s", post_id, err)
            return None

    def check_health(self) -> dict[str, Any]:
        """Kiểm tra trạng thái kết nối Redis và số lượng job đang chờ/lỗi."""
        if self.backend == "background_tasks":
            return {"backend": self.backend, "redis_connected": False}

        try:
            conn = self._get_connection()
            conn.ping()
            queue = self._get_queue(conn)
            return {
                "backend": self.backend,
                "redis_connected": True,
                "queue_name": self.queue_name,
                "queued_jobs": len(queue),
                "failed_jobs": len(queue.failed_job_registry),
            }
        except Exception as err:
            return {
                "backend": self.backend,
                "redis_connected": False,
                "error": str(err),
            }


ai_job_queue = AIJobQueue()
