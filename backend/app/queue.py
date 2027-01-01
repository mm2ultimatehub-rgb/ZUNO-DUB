from redis import Redis
from rq import Queue

from .config import settings


def get_redis() -> Redis:
    return Redis.from_url(settings.redis_url, decode_responses=False)


def get_queue() -> Queue:
    return Queue("zuno", connection=get_redis(), default_timeout=settings.rq_job_timeout_seconds)
