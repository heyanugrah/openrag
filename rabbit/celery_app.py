
import os
from pathlib import Path
from celery import Celery
from dotenv import load_dotenv

# BASE_DIR = Path(__file__).resolve().parent
# load_dotenv(BASE_DIR / ".env")
load_dotenv()

# RabbitMQ connection URL
RABBITMQ_URL = os.getenv("RABBITMQ_URL")

if not RABBITMQ_URL:
    raise ValueError("RABBITMQ_URL is not configured")

celery_app = Celery(
    "openrag",
    broker=RABBITMQ_URL,
    include=["tasks.ingestion_tasks"],
)

# Celery configuration
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_ignore_result=True,
)

print("Celery Broker:", celery_app.conf.broker_url)