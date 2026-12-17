
import os
from pathlib import Path
from celery import Celery
from dotenv import load_dotenv

# BASE_DIR = Path(__file__).resolve().parent
# load_dotenv(BASE_DIR / ".env")
load_dotenv()

BROKER_URL = os.getenv(
    "RABBITMQ_URL",
    "amqp://guest:guest@rabbitmq:5672//",
)

celery_app = Celery(
    "openrag",
    broker=BROKER_URL,
    include=["tasks.chunking", "tasks.evals"],
)

celery_app.conf.update(
    # Reliability defaults
    task_acks_late=True,                # Acknowledge only after task finishes
    task_reject_on_worker_lost=True,    # Re-queue if worker crashes mid-task
    worker_prefetch_multiplier=1,       # Don't hoard tasks on one worker

    # Serialization
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,

    # Route heavy vs light tasks to separate queues on the SAME RabbitMQ broker
    task_routes={
        "tasks.chunking.*": {"queue": "chunking"},
        "tasks.evals.*": {"queue": "evals"},
    },
)

print("Celery Broker:", celery_app.conf.broker_url)