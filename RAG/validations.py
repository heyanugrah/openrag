import hashlib
import uuid
import fitz
from pathlib import Path
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException
from database import Base, SessionLocal, engine
from gcp.gcs_storage import upload_to_gcs, delete_from_gcs
from rag.model.document_model import DocumentModel
from tasks.chunking import chunking_task

Base.metadata.create_all(engine)

#storage config
BASE_STORAGE_DIR = Path("storage/documents")
PERMANENT_DIR = BASE_STORAGE_DIR / "permanent"
TEMP_DIR = BASE_STORAGE_DIR / "temporary"
TEMP_DIR.mkdir(parents=True, exist_ok=True)
PERMANENT_DIR.mkdir(parents=True, exist_ok=True)

#upload config
CHUNK_SIZE = 1024 * 1024
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_PDF_PAGES = 500

# Magic byte signatures for common document formats
SIGNATURES = {
    # PDF
    ".pdf": b"%PDF-",

    # Microsoft Office Open XML (ZIP-based containers)
    ".docx": b"PK\x03\x04",
    ".xlsx": b"PK\x03\x04",
    ".pptx": b"PK\x03\x04",
    ".odt": b"PK\x03\x04",   # OpenDocument Text
    ".ods": b"PK\x03\x04",   # OpenDocument Spreadsheet
    ".odp": b"PK\x03\x04",   # OpenDocument Presentation
    ".epub": b"PK\x03\x04",  # EPUB eBook

    # Legacy Microsoft Office (OLE2 Compound File Binary Format)
    ".doc": b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1",
    ".xls": b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1",
    ".ppt": b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1",
    ".msg": b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1",

    # Rich Text & Markup / Web
    ".rtf": b"{\\rtf1",
    ".xml": b"<?xml",
    ".html": b"<!DOCTYPE html",  # Note: HTML files may also start with <html or whitespace

    # Common Scanned / Embedded Document Images
    ".png": b"\x89PNG\r\n\x1a\n",
    ".jpg": b"\xFF\xD8\xFF",
    ".jpeg": b"\xFF\xD8\xFF",
    ".tiff": b"II*\x00",  # Little-endian TIFF (big-endian uses b"MM\x00*")
    ".tif": b"II*\x00",
}

async def upload_validation(file, owner_user_id: str = "",tenant_id:str ="" ):

    db = None
    gcs_uploaded = False
    db_committed = False
    gcs_object_name = None

    filename = file.filename

    #filename is empty
    if not filename or not filename.strip():
        raise HTTPException(
            status_code=400,
            detail="Filename is required"
        )

    #file extension not ends with pdf
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are supported"
        )

    # document id (uuid)
    document_id = str(uuid.uuid4())
    temp_path = TEMP_DIR / f"{document_id}.tmp"
    total_size = 0

    try:
        # Db Session
        db = SessionLocal()

        #file duplicate identify based on content
        sha256_hash = hashlib.sha256()

        # Read and write the complete file in chunks
        with open(temp_path, "xb") as destination:

            while True:
                chunk = await file.read(CHUNK_SIZE)

                if not chunk:
                    break

                total_size += len(chunk)

                if total_size > MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="Maximum file size is 10 MB"
                    )

                sha256_hash.update(chunk)
                destination.write(chunk)

            destination.flush()

        # Reject empty files
        if total_size == 0:
            raise HTTPException(
                status_code=400,
                detail="upload file is empty"
            )

        # Check magic bytes of uploaded Temp file
        file_extension = Path(filename).suffix.lower()
        expected_signature = SIGNATURES.get(file_extension)

        if expected_signature is None:
                raise HTTPException(
                    status_code=400,
                    detail="Unsupported document format"
                )

        with open(temp_path, "rb") as signature_file:
            file_signature = signature_file.read(len(expected_signature))

        if file_signature != expected_signature:
            raise HTTPException(
                    status_code=400,
                    detail="Invalid document file signature"
            )

        # convert readable hexa decimal string
        checksum = sha256_hash.hexdigest()

        # Check duplicate document in PostgreSQL
        existing_document = (
            db.query(DocumentModel)
            .filter(
                DocumentModel.owner_user_id == owner_user_id,
                DocumentModel.tenant_id == tenant_id,
                DocumentModel.checksum == checksum,
            )
            .first()
        )

        if existing_document:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Document already exists",
                    "existing_document": existing_document.document_id
                }
            )

        # checking no of pages and password protected
        try:
            with fitz.open(temp_path) as document:

                if document.needs_pass:
                    raise HTTPException(
                        status_code=400,
                        detail="Password-protected PDF not supported"
                    )

                total_pages = len(document)

                if total_pages == 0:
                    raise HTTPException(
                        status_code=400,
                        detail="PDF contains no pages"
                    )

                if total_pages > MAX_PDF_PAGES:
                    raise HTTPException(
                        status_code=413,
                        detail="PDF exceeds the maximum page limit"
                    )

        except HTTPException:
            raise

        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail="Invalid PDF document"
            ) from exc

        # Verify file integrity by recalculating SHA-256 from the stored file
        # and comparing it with the checksum generated during upload.
        # This ensures the file written to disk matches the original uploaded content.
        file_hash = hashlib.sha256()

        with open(temp_path, "rb") as stored_file:
            while chunk := stored_file.read(CHUNK_SIZE):
                file_hash.update(chunk)

        stored_checksum = file_hash.hexdigest()

        if stored_checksum != checksum:
            raise HTTPException(
                status_code=500,
                detail="File integrity verification failed"
            )

        # Upload validated file to Google Cloud Storage
        gcs_object_name = f"documents/{document_id}.pdf"

        gcs_object_name = upload_to_gcs(
            temp_path,
            gcs_object_name
        )

        gcs_uploaded = True

        # Save document metadata in MySQL
        new_document = DocumentModel(
            document_id=document_id,
            owner_user_id=owner_user_id,
            tenant_id=tenant_id,
            file_path=gcs_object_name,
            gcs_object_name=gcs_object_name,
            checksum=checksum,
            total_pages=total_pages,
            status="UPLOADED",
            filename=filename,
            file_size=total_size
        )

        db.add(new_document)

        # when concurrent request will come and create race condition ,
        # db throw IntegrityError
        try:
            db.commit()
            db_committed = True

            # Trigger Celery after successful upload and DB commit
            try:
                task = chunking_task.delay(
                    document_id=document_id,
                    gcs_object_name=gcs_object_name,
                    tenant_id=tenant_id,
                    owner_user_id=owner_user_id
                )
                print("Task submitted successfully!")
                print("Task ID:", task.id)
            except Exception as exc:
                db.rollback()

                db.delete(new_document)
                db.commit()
                db_committed = True
                try:
                    delete_from_gcs(gcs_object_name)
                except Exception:
                    pass
                raise HTTPException(
                    status_code=503,
                    detail="Document stored but indexing could not be queued. Please retry.",
                ) from exc

        except IntegrityError as exc:
            db.rollback()

            error_code = exc.orig.args[0]
            error_message = str(exc.orig)

            # Check whether the checksum unique constraint failed
            #if contents are different but document id is same other error
            if (
                    error_code == 1062
                    and "uq_documents_checksum" in error_message
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Document already exists"
                ) from exc

            # Some other database constraint failed
            raise

        db.refresh(new_document)

        return {
            "document_id": new_document.document_id,
            "filename": new_document.filename,
            "status": new_document.status,
            "file_size": new_document.file_size,
            "total_pages": new_document.total_pages,
            "checksum": new_document.checksum,
            "gcs_object_name": new_document.gcs_object_name,
            "message": "Document uploaded successfully"
        }

    except Exception:

        #Transaction rollback
        if db is not None:
            db.rollback()

        # If metadata insertion failed after uploading the file,
        # remove the GCS object to avoid orphaned storage.
        if gcs_uploaded and not db_committed and gcs_object_name:
            try:
                delete_from_gcs(gcs_object_name)
            except Exception:
                # Cleanup failed; reconcile this GCS object separately.
                pass

        raise

    finally:
        #Clean up temporary file
        if temp_path.exists():
            temp_path.unlink()

        if db is not None:
            db.close()

        await file.close()
