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


def delete(uri: str) -> None:
    """Remove an object this module wrote.

    Used to undo a write whose database record did not survive — see
    jobs/dataset_snapshot, where an orphaned object is a pseudonymised export
    of estimate data with nothing recording that it exists. Same containment
    check as load(): a uri outside the storage directory is refused rather than
    followed. Missing is success, because the goal is that it not be there.
    """
    path = Path(uri.removeprefix("file://"))
    base = _base_dir().resolve()
    try:
        resolved = path.resolve()
    except OSError:
        return
    if not resolved.is_relative_to(base):
        raise ValueError("storage uri outside the storage directory")
    resolved.unlink(missing_ok=True)


def _secret() -> bytes:
    secret = (os.environ.get("ESTIMATOR_DOWNLOAD_SECRET") or "").strip()
    if not secret:
        # A PER-PROCESS SECRET IS ONLY EVER RIGHT LOCALLY. Links then survive
        # exactly as long as the process, which is fine for one developer and
        # wrong for anything with more than one instance: with max_instance_count
        # at 4 a link signed by one instance is rejected by the other three, and
        # every restart invalidates the links already handed out — an
        # intermittent failure rather than a loud one. Terraform does set the
        # secret, so this only bites a hand-built or new environment, which is
        # precisely when nobody is looking for it.
        from . import config
        if config.env() != "local":
            raise config.ConfigurationError(
                "ESTIMATOR_DOWNLOAD_SECRET is not set. Download links would be signed with a "
                "per-process key, so they would fail across instances and after every restart.")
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
