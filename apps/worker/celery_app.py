from celery import Celery
from apps.api.core.config import settings

celery_app = Celery(
    "meeting_worker",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=["apps.worker.tasks.process_meeting"],
)
