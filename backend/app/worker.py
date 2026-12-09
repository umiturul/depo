"""Celery worker ve zamanlayıcı (beat).

Çalıştırma:
    celery -A app.worker worker -B --loglevel=info
"""
from celery import Celery

from .config import get_settings
from .services import jobs

s = get_settings()
celery_app = Celery("entegre", broker=s.redis_url, backend=s.redis_url)
celery_app.conf.update(
    timezone="Europe/Istanbul",
    task_acks_late=True,  # worker çökerse görev kaybolmaz
    worker_prefetch_multiplier=1,
    task_default_retry_delay=30,
)

RETRY = dict(autoretry_for=(Exception,), retry_backoff=True, retry_backoff_max=600, max_retries=5)


@celery_app.task(name="catalog_sync", **RETRY)
def catalog_sync():
    return jobs.catalog_job()


@celery_app.task(name="listing_sync", **RETRY)
def listing_sync():
    return jobs.listings_job()


@celery_app.task(name="order_poll", **RETRY)
def order_poll():
    return jobs.orders_job()


@celery_app.task(name="health_check")
def health_check():
    return jobs.health_job()


celery_app.conf.beat_schedule = {
    "catalog": {"task": "catalog_sync", "schedule": float(s.catalog_sync_interval)},
    "listings": {"task": "listing_sync", "schedule": float(s.listing_sync_interval)},
    "orders": {"task": "order_poll", "schedule": float(s.order_poll_interval)},
    "health": {"task": "health_check", "schedule": 300.0},
}
