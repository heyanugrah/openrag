import os
from pathlib import Path

from dotenv import load_dotenv
from google.cloud import storage


# Load .env before reading environment variables
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


BUCKET_NAME = os.getenv("GCS_BUCKET_NAME")

storage_client = storage.Client()
load_dotenv()

if not BUCKET_NAME:
    raise ValueError("GCS_BUCKET_NAME is not configured")


def upload_to_gcs(source_file, object_name):

    bucket = storage_client.bucket(BUCKET_NAME)
    blob = bucket.blob(object_name)

    blob.upload_from_filename(
        str(source_file),
        content_type="application/pdf"
    )
    return object_name


def delete_from_gcs(object_name):

    bucket = storage_client.bucket(BUCKET_NAME)
    blob = bucket.blob(object_name)

    blob.delete()