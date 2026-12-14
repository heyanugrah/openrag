import os
from google.cloud import storage

BUCKET_NAME = os.getenv("GCS_BUCKET_NAME")

storage_client = storage.Client()
bucket = storage_client.bucket(BUCKET_NAME)

local_file = r"C:/Users/chethana/Desktop/genai/documents/sample.pdf"
object_name = "documents/sample.pdf"

blob = bucket.blob(object_name)

blob.upload_from_filename(
    local_file,
    content_type="application/pdf"
)

print("PDF uploaded successfully!")
print("GCS object:", object_name)