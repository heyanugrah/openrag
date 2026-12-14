import os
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
    blob = bucket.blob(object_name)

    destination_path = Path(destination_path)

    # Create directory if it doesn't exist
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    blob.download_to_filename(str(destination_path))

    return str(destination_path)