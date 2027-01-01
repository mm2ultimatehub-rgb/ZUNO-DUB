from rq import Worker

from app.queue import get_redis


if __name__ == "__main__":
    Worker(["zuno"], connection=get_redis()).work(with_scheduler=False)
