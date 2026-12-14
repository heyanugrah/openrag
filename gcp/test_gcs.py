
import os
from google.cloud import storage
BUCKET_NAME = os.getenv("GCS_BUCKET_NAME")

if not BUCKET_NAME:
    raise ValueError("GCS_BUCKET_NAME is not configured")

storage_client = storage.Client()

bucket = storage_client.get_bucket(BUCKET_NAME)

print("Successfully connected to Google Cloud Storage!")
print("Bucket:", bucket.name)