"""File storage seam: uploads, exports and (later) dataset snapshots.

Local and CI use the filesystem under ESTIMATOR_STORAGE_DIR; the Google Cloud
Storage implementation attaches in Phase 5 behind the same two calls, and the
signed download token stands in for GCS signed URLs (TRD-EXP-001: exports are
served through a signed, expiring link).
"""
import hashlib
import hmac
import os
import time
import uuid
from pathlib import Path

_DEFAULT_DIR = Path(__file__).resolve().parent.parent.parent / "build" / "storage"


def _base_dir() -> Path:
    return Path(os.environ.get("ESTIMATOR_STORAGE_DIR", str(_DEFAULT_DIR)))


def save(data: bytes, category: str, filename: str) -> str:
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in filename)
    path = _base_dir() / category / f"{uuid.uuid4().hex[:8]}-{safe}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path.as_uri()


def load(uri: str) -> bytes:
    path = Path(uri.removeprefix("file://"))
    base = _base_dir().resolve()
    resolved = path.resolve()
    if not resolved.is_relative_to(base):
        raise ValueError("storage uri outside the storage directory")
    return resolved.read_bytes()


def _secret() -> bytes:
    secret = os.environ.get("ESTIMATOR_DOWNLOAD_SECRET")
    if not secret:
        # per-process secret: links survive only while the process does, which
        # is fine locally; cloud environments set the secret via Secret Manager
        secret = globals().setdefault("_process_secret", uuid.uuid4().hex)
    return secret.encode()


def sign_download(resource_id: str, ttl_seconds: int = 600) -> str:
    expires = int(time.time()) + ttl_seconds
    mac = hmac.new(_secret(), f"{resource_id}:{expires}".encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{mac}"


def verify_download(resource_id: str, token: str) -> bool:
    try:
        expires_s, mac = token.split(".", 1)
        expires = int(expires_s)
    except ValueError:
        return False
    if time.time() > expires:
        return False
    expected = hmac.new(_secret(), f"{resource_id}:{expires}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(mac, expected)
