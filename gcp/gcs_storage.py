import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv
from google.cloud import storage

# Load .env before reading environment variables
load_dotenv()
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
BUCKET_NAME = os.getenv("GCS_BUCKET_NAME")

storage_client = storage.Client()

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


def download_from_gcs(object_name, destination_path):

    bucket = storage_client.bucket(BUCKET_NAME)

    if not bucket:
        raise ValueError("GCS_BUCKET_NAME is not configured")

    blob = bucket.blob(object_name)

    destination_path = Path(destination_path)

    # Create directory if it doesn't exist
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    blob.download_to_filename(str(destination_path))

    return str(destination_path)


def generate_signed_url(gcs_object_name: str) -> str:

    bucket_name = storage_client.bucket(BUCKET_NAME)

    if not bucket_name:
        raise ValueError("GCS_BUCKET_NAME is not configured")

    if not gcs_object_name:
        raise ValueError("GCS object name is required")

    client = storage.Client()

    bucket = client.bucket(bucket_name)
    blob = bucket.blob(gcs_object_name)

    if not blob.exists():
        raise FileNotFoundError("Document not found in GCS")

    signed_url = blob.generate_signed_url(
        version="v4",
        expiration=timedelta(minutes=15),
        method="GET",
        response_disposition=f'attachment; filename="{os.path.basename(gcs_object_name)}"',
    )
    return signed_url
