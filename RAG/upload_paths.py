import os


class UploadFilenameError(ValueError):
    """Raised when an uploaded filename cannot be turned into a safe path."""


def safe_upload_path(upload_dir: str, filename: str | None) -> str:
    """Return a path inside ``upload_dir`` for an uploaded file's name.

    Multipart filenames are controlled by the client, so they may contain
    directory components (``../../etc/passwd``, ``/etc/passwd``,
    ``..\\..\\windows\\win.ini``). Only the base name is used and the result is
    checked to stay inside ``upload_dir`` before it is written to.
    """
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
