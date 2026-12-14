import os

class UploadFilenameError(ValueError):
    """Raised when an uploaded filename cannot be turned into a safe path."""

def safe_upload_path(upload_dir: str, filename: str | None) -> str:
    if not isinstance(filename, str) or not filename.strip():
        raise UploadFilenameError("Uploaded file has no filename.")

    if "\x00" in filename:
        raise UploadFilenameError("Uploaded filename contains a null byte.")

    basename = os.path.basename(filename.replace("\\", "/")).strip()
    if basename in {"", ".", ".."}:
        raise UploadFilenameError("Uploaded filename is not a usable file name.")

    upload_root = os.path.realpath(upload_dir)
    candidate = os.path.realpath(os.path.join(upload_root, basename))
    if os.path.dirname(candidate) != upload_root:
        raise UploadFilenameError("Uploaded filename escapes the upload directory.")

    return candidate
