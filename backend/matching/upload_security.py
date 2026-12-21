"""Request-level multipart spool isolation and bounded image upload handling (Phase 4.15).

Ensures `/api/v1/matching/search/` NEVER uses Django's shared `/tmp` `TemporaryFileUploadHandler`
nor allows unbounded buffering before size/field-count rejection, and cleans up spool files and
per-request `0o700` directories in `try/finally` on all success and error paths.
"""
from __future__ import annotations

import logging
import os
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Iterator

from django.conf import settings
from django.core.files.uploadhandler import FileUploadHandler, SkipFile, StopFutureHandlers, StopUpload
from django.core.files.uploadedfile import UploadedFile

from matching.image_preprocessing import (
    _QUERY_DIR_PREFIX,
    _QUERY_FILE_PREFIX,
    MAX_IMAGE_BYTES,
    ImagePreprocessingError,
    reconcile_stale_query_temp_dirs,
    query_directory_lease,
    validate_temp_root,
)

logger = logging.getLogger("matching.ephemeral")


class MatchingUploadError(Exception):
    """Typed upload validation error carrying HTTP status and safe public error code."""

    def __init__(self, failure_code: str, message: str, *, status_code: int) -> None:
        super().__init__(message)
        self.failure_code = failure_code
        self.status_code = status_code


def get_matching_temp_root(*, temp_root: Path | str | None = None) -> Path:
    """Return and validate the private matching temp root (outside web/media/git directories)."""
    raw = temp_root if temp_root is not None else getattr(settings, "MATCHING_QUERY_TEMP_ROOT", None)
    if raw is not None:
        root = Path(raw)
        if not root.exists():
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(root, 0o700)
    return validate_temp_root(raw)


class _PrivateSpooledUploadedFile(UploadedFile):
    """UploadedFile backed either in bounded memory or a private `0o600` file inside `0o700` dir."""

    def __init__(self, *, field_name: str, content_type: str | None, temp_dir: Path) -> None:
        super().__init__(name="upload", content_type=content_type, size=0, charset=None)
        self.field_name = field_name
        self._temp_dir = temp_dir
        self._mem = BytesIO()
        self._disk_path: Path | None = None
        self._disk_fh = None
        self._total = 0
        self._spool_threshold = 256 * 1024

    def write_chunk(self, raw_data: bytes) -> None:
        self._total += len(raw_data)
        if self._disk_fh is None and (self._total > self._spool_threshold):
            fd, path_str = tempfile.mkstemp(
                prefix=_QUERY_FILE_PREFIX,
                suffix=".part",
                dir=str(self._temp_dir),
            )
            self._disk_path = Path(path_str)
            try:
                os.chmod(self._disk_path, 0o600)
            except Exception:
                os.close(fd)
                raise
            self._disk_fh = os.fdopen(fd, "w+b")
            self._disk_fh.write(self._mem.getvalue())
            self._mem.close()
            self._mem = BytesIO()

        if self._disk_fh is not None:
            self._disk_fh.write(raw_data)
        else:
            self._mem.write(raw_data)

    def finalize_upload(self) -> None:
        self.size = self._total
        if self._disk_fh is not None:
            self._disk_fh.flush()
            self._disk_fh.seek(0)
            self.file = self._disk_fh
        else:
            self._mem.seek(0)
            self.file = self._mem

    def cleanup(self, diagnostics: list[str] | None = None) -> None:
        try:
            if self._disk_fh is not None:
                try:
                    self._disk_fh.close()
                except OSError:
                    pass
                self._disk_fh = None
            if not self._mem.closed:
                self._mem.close()
        finally:
            if self._disk_path is not None:
                try:
                    self._disk_path.unlink(missing_ok=True)
                except OSError:
                    if diagnostics is not None:
                        diagnostics.append("multipart_spool_unlink_failed")
                    logger.warning(
                        "Multipart spool cleanup failed",
                        extra={"failure_code": "multipart_spool_unlink_failed"},
                    )
                self._disk_path = None


class BoundedPrivateUploadHandler(FileUploadHandler):
    """Streaming upload handler allowing at most 1 bounded `query_image` into an isolated `0o700` dir."""

    def __init__(self, request=None, *, isolated_dir: Path, cleanup_diagnostics: list[str] | None = None) -> None:
        super().__init__(request)
        self._isolated_dir = isolated_dir
        self._cleanup_diagnostics = cleanup_diagnostics
        self._max_bytes = int(getattr(settings, "MATCHING_MAX_UPLOAD_BYTES", MAX_IMAGE_BYTES))
        self._max_multipart = int(
            getattr(settings, "MATCHING_MAX_MULTIPART_BYTES", self._max_bytes + 256 * 1024)
        )
        self._file_count = 0
        self._received_file_bytes = 0
        self._active_file: _PrivateSpooledUploadedFile | None = None
        self.tracked_files: list[_PrivateSpooledUploadedFile] = []
        self.upload_error: MatchingUploadError | None = None

    def _record_error(self, err: MatchingUploadError) -> None:
        if self.upload_error is None:
            self.upload_error = err

    def handle_raw_input(self, input_data, META, content_length, boundary, encoding=None):
        if content_length is not None and int(content_length) > self._max_multipart:
            self._record_error(
                MatchingUploadError(
                    "upload_too_large",
                    "Request payload exceeds the maximum permitted upload size.",
                    status_code=413,
                )
            )
            raise StopUpload(connection_reset=True)
        return None

    def new_file(self, field_name, file_name, content_type, content_length, charset=None, content_type_extra=None):
        if field_name != "query_image":
            self._record_error(
                MatchingUploadError(
                    "invalid_query",
                    "Unexpected file field in search request.",
                    status_code=400,
                )
            )
            raise SkipFile()
        self._file_count += 1
        if self._file_count > 1:
            self._record_error(
                MatchingUploadError(
                    "invalid_image",
                    "Only one query image may be uploaded per search request.",
                    status_code=400,
                )
            )
            raise SkipFile()
        if content_length is not None and int(content_length) > self._max_bytes:
            self._record_error(
                MatchingUploadError(
                    "upload_too_large",
                    "Uploaded image exceeds the 8 MiB maximum limit.",
                    status_code=413,
                )
            )
            raise StopUpload(connection_reset=True)
        self._received_file_bytes = 0
        fobj = _PrivateSpooledUploadedFile(
            field_name=field_name,
            content_type=content_type,
            temp_dir=self._isolated_dir,
        )
        self._active_file = fobj
        self.tracked_files.append(fobj)
        raise StopFutureHandlers()

    def receive_data_chunk(self, raw_data, start):
        if self._active_file is None:
            return None
        self._received_file_bytes += len(raw_data)
        if self._received_file_bytes > self._max_bytes:
            self._active_file.cleanup(self._cleanup_diagnostics)
            self._active_file = None
            self._record_error(
                MatchingUploadError(
                    "upload_too_large",
                    "Uploaded image exceeds the 8 MiB maximum limit.",
                    status_code=413,
                )
            )
            raise StopUpload(connection_reset=True)
        self._active_file.write_chunk(raw_data)
        return None

    def file_complete(self, file_size):
        fobj = self._active_file
        self._active_file = None
        if fobj is None:
            return None
        if fobj._total <= 0:
            fobj.cleanup(self._cleanup_diagnostics)
            self._record_error(
                MatchingUploadError(
                    "invalid_image",
                    "Uploaded image file is empty.",
                    status_code=400,
                )
            )
            return None
        fobj.finalize_upload()
        return fobj

    def upload_interrupted(self):
        self.cleanup_all()

    def cleanup_all(self) -> None:
        for fobj in self.tracked_files:
            fobj.cleanup(self._cleanup_diagnostics)
        self.tracked_files.clear()


@contextmanager
def matching_upload_scope(request, *, temp_root: Path | str | None = None) -> Iterator[list[str]]:
    """Attach isolated private multipart upload handler and clean spool/dir deterministically."""
    diagnostics: list[str] = []
    validated_root = get_matching_temp_root(temp_root=temp_root)
    isolated_dir = Path(tempfile.mkdtemp(prefix=_QUERY_DIR_PREFIX, dir=str(validated_root)))
    with query_directory_lease(isolated_dir) as acquired:
        if not acquired:
            raise ImagePreprocessingError("unsafe_temp_root", "Temporary query lease unavailable.")
        os.chmod(isolated_dir, 0o700)

        handler = BoundedPrivateUploadHandler(
            request=request,
            isolated_dir=isolated_dir,
            cleanup_diagnostics=diagnostics,
        )
        prev_handlers = getattr(request, "_upload_handlers", None)
        request._upload_handlers = [handler]
        try:
            yield diagnostics
        finally:
            try:
                handler.cleanup_all()
            finally:
                if prev_handlers is not None:
                    request._upload_handlers = prev_handlers
                else:
                    try:
                        delattr(request, "_upload_handlers")
                    except AttributeError:
                        pass
                try:
                    # Sweep any unexpected files if parser raised mid-file before file_complete.
                    if isolated_dir.exists():
                        for child in list(isolated_dir.iterdir()):
                            if not child.is_symlink() and child.is_file():
                                child.unlink(missing_ok=True)
                        isolated_dir.rmdir()
                except OSError:
                    diagnostics.append("multipart_dir_rmdir_failed")
                    logger.warning(
                        "Multipart request dir cleanup failed",
                        extra={"failure_code": "multipart_dir_rmdir_failed"},
                    )


@dataclass(frozen=True)
class TempCleanupReport:
    dry_run: bool
    ttl_seconds: int
    scanned_dirs: int
    eligible_stale_dirs: int
    removed_files: int
    removed_dirs: int
    skipped_active: int
    skipped_unsafe: int
    error_codes: tuple[str, ...]


def cleanup_matching_temp_root(
    *,
    temp_root: Path | str | None = None,
    ttl_seconds: int | None = None,
    dry_run: bool = False,
) -> TempCleanupReport:
    """Safely inspect or remove stale ephemeral matching directories under dedicated root."""
    ttl = (
        int(ttl_seconds)
        if ttl_seconds is not None
        else int(getattr(settings, "MATCHING_TEMP_TTL_SECONDS", 1800))
    )
    if ttl < 0:
        raise ImagePreprocessingError("invalid_ttl", "TTL seconds cannot be negative.")
    validated_root = get_matching_temp_root(temp_root=temp_root)

    if not dry_run:
        res = reconcile_stale_query_temp_dirs(validated_root, max_age_seconds=ttl)
        return TempCleanupReport(
            dry_run=False,
            ttl_seconds=ttl,
            scanned_dirs=res.scanned_dirs,
            eligible_stale_dirs=res.removed_dirs,
            removed_files=res.removed_files,
            removed_dirs=res.removed_dirs,
            skipped_active=res.skipped_active,
            skipped_unsafe=res.skipped_unsafe,
            error_codes=res.error_codes,
        )

    cutoff = time.time() - float(ttl)
    current_uid = os.geteuid() if hasattr(os, "geteuid") else None
    scanned = eligible = skipped_active = skipped_unsafe = 0
    error_codes: list[str] = []
    for entry in sorted(validated_root.iterdir(), key=lambda p: p.name):
        if not entry.name.startswith(_QUERY_DIR_PREFIX):
            continue
        scanned += 1
        try:
            if entry.is_symlink() or not entry.is_dir():
                skipped_unsafe += 1
                continue
            st = entry.lstat()
            if current_uid is not None and st.st_uid != current_uid:
                skipped_unsafe += 1
                continue
            if st.st_mtime >= cutoff:
                skipped_active += 1
            else:
                with query_directory_lease(entry) as acquired:
                    if acquired and entry.stat().st_mtime < cutoff:
                        eligible += 1
                    else:
                        skipped_active += 1
        except OSError:
            error_codes.append("temp_reconcile_stat_failed")

    return TempCleanupReport(
        dry_run=True,
        ttl_seconds=ttl,
        scanned_dirs=scanned,
        eligible_stale_dirs=eligible,
        removed_files=0,
        removed_dirs=0,
        skipped_active=skipped_active,
        skipped_unsafe=skipped_unsafe,
        error_codes=tuple(dict.fromkeys(error_codes)),
    )


class MatchingUploadSecurityMiddleware:
    """Install private bounded upload spooling BEFORE CsrfViewMiddleware can touch request.POST."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        is_matching_post = (
            request.method == "POST"
            and str(getattr(request, "path_info", "") or "").startswith("/api/v1/matching/")
            and str(request.META.get("CONTENT_TYPE", "") or "").lower().startswith("multipart/form-data")
        )
        if not is_matching_post:
            return self.get_response(request)

        from django.http import JsonResponse

        max_multipart = int(getattr(settings, "MATCHING_MAX_MULTIPART_BYTES", MAX_IMAGE_BYTES + 256 * 1024))
        raw_cl = request.META.get("CONTENT_LENGTH")
        if raw_cl:
            try:
                if int(raw_cl) > max_multipart:
                    resp = JsonResponse(
                        {"detail": "Request payload exceeds the maximum permitted upload size.", "code": "upload_too_large"},
                        status=413,
                    )
                    resp["Cache-Control"] = "no-store, private"
                    resp["Pragma"] = "no-cache"
                    resp["X-Content-Type-Options"] = "nosniff"
                    return resp
            except ValueError:
                pass

        try:
            with matching_upload_scope(request):
                return self.get_response(request)
        except MatchingUploadError as exc:
            resp = JsonResponse({"detail": str(exc), "code": exc.failure_code}, status=exc.status_code)
            resp["Cache-Control"] = "no-store, private"
            resp["Pragma"] = "no-cache"
            resp["X-Content-Type-Options"] = "nosniff"
            return resp
        except ImagePreprocessingError as exc:
            if exc.failure_code == "unsafe_temp_root":
                resp = JsonResponse(
                    {"detail": "Matching service temporary storage configuration is unavailable.", "code": "matching_unavailable"},
                    status=503,
                )
                resp["Cache-Control"] = "no-store, private"
                resp["Pragma"] = "no-cache"
                return resp
            raise
