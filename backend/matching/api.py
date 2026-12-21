"""Authenticated, CSRF-enforced DRF endpoint for Phase 4.15 multimodal search (`POST /api/v1/matching/search/`)."""
from __future__ import annotations

import json
import logging
from typing import Any

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.http import HttpRequest, QueryDict
from django.http.multipartparser import MultiPartParserError
from django.views.decorators.cache import never_cache
from rest_framework import serializers as s
from rest_framework.exceptions import APIException, ParseError, UnsupportedMediaType
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from matching.search_service import (
    ALLOWED_API_MODES,
    MatchingSearchRequest,
    MatchingServiceError,
    execute_matching_search,
)
from matching.upload_security import BoundedPrivateUploadHandler, MatchingUploadError, matching_upload_scope

logger = logging.getLogger("matching.api")

_ALLOWED_REQUEST_FIELDS = frozenset({
    "mode",
    "query_text",
    "query_image",
    "lost_report_id",
    "location_ids",
    "category_id",
    "found_from",
    "found_until",
    "include_unknown_dates",
    "expanded",
})


def _error_response(
    *,
    code: str,
    detail: str,
    status_code: int,
    retry_after: int | None = None,
) -> Response:
    body: dict[str, Any] = {"detail": detail, "code": code}
    resp = Response(body, status=status_code)
    if retry_after is not None:
        resp["Retry-After"] = str(int(retry_after))
    resp["Cache-Control"] = "no-store, private"
    resp["Pragma"] = "no-cache"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


def _parse_bool_flag(raw: Any, *, field: str, default: bool | None, is_multipart: bool = False) -> bool | None:
    if raw is None:
        return default
    if type(raw) is bool:
        return raw
    if is_multipart and isinstance(raw, str):
        stripped = raw.strip().lower()
        if stripped == "":
            return default
        if stripped in {"true", "1"}:
            return True
        if stripped in {"false", "0"}:
            return False
    raise MatchingServiceError(
        "invalid_query",
        f"{field} must be a boolean.",
        status_code=400,
    )


def _parse_optional_str(raw: Any, *, field: str) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise MatchingServiceError("invalid_query", f"{field} must be a string.", status_code=400)
    return raw


def _parse_optional_uuid_str(raw: Any, *, field: str) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise MatchingServiceError("invalid_scope", f"{field} must be a UUID string.", status_code=400)
    stripped = raw.strip()
    if stripped == "":
        return None
    return stripped


def _parse_location_ids(data: Any) -> list[str] | None:
    if isinstance(data, QueryDict):
        if "location_ids" not in data:
            return None
        raw_list = data.getlist("location_ids")
        if len(raw_list) == 1 and isinstance(raw_list[0], str) and raw_list[0].strip().startswith("["):
            try:
                parsed = json.loads(raw_list[0])
            except json.JSONDecodeError as exc:
                raise MatchingServiceError(
                    "invalid_scope", "location_ids must be a list of valid UUID strings.", status_code=400
                ) from exc
            if not isinstance(parsed, list):
                raise MatchingServiceError(
                    "invalid_scope", "location_ids must be a list of valid UUID strings.", status_code=400
                )
            raw_list = parsed
        if not raw_list or any(not isinstance(item, str) for item in raw_list):
            raise MatchingServiceError(
                "invalid_scope", "location_ids must contain valid location UUID strings.", status_code=400
            )
        return [str(item) for item in raw_list]

    if "location_ids" not in data:
        return None
    raw = data.get("location_ids")
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw or any(not isinstance(item, str) for item in raw):
        raise MatchingServiceError(
            "invalid_scope", "location_ids must be a non-empty list of UUID strings.", status_code=400
        )
    return list(raw)


def _extract_search_request(request) -> MatchingSearchRequest:
    is_multipart = str(getattr(request, "content_type", "") or "").lower().startswith("multipart/form-data")
    raw_req = getattr(request, "_request", request)
    for handler in getattr(raw_req, "_upload_handlers", ()) or ():
        if isinstance(handler, BoundedPrivateUploadHandler) and handler.upload_error is not None:
            err = handler.upload_error
            raise MatchingServiceError(err.failure_code, str(err), status_code=err.status_code)
    try:
        data = request.data
    except MatchingUploadError as exc:
        raise MatchingServiceError(exc.failure_code, str(exc), status_code=exc.status_code) from exc
    except (MultiPartParserError, ParseError) as exc:
        raise MatchingServiceError("invalid_query", "Malformed search request payload.", status_code=400) from exc

    for handler in getattr(raw_req, "_upload_handlers", ()) or ():
        if isinstance(handler, BoundedPrivateUploadHandler) and handler.upload_error is not None:
            err = handler.upload_error
            raise MatchingServiceError(err.failure_code, str(err), status_code=err.status_code)

    if not hasattr(data, "keys"):
        raise MatchingServiceError("invalid_query", "Request payload must be a JSON object or multipart form.", status_code=400)

    files = getattr(request, "FILES", None)
    submitted_keys = set(data.keys())
    if files is not None:
        submitted_keys.update(files.keys())
    unexpected = submitted_keys - _ALLOWED_REQUEST_FIELDS
    if unexpected:
        raise MatchingServiceError("invalid_query", "Unexpected request fields.", status_code=400)

    mode = data.get("mode")
    if not isinstance(mode, str) or mode.strip() not in ALLOWED_API_MODES:
        raise MatchingServiceError(
            "unsupported_mode",
            "mode is required and must be one of: text, image, combined.",
            status_code=400,
        )
    mode = mode.strip()

    raw_query_image = None
    if files is not None and "query_image" in files:
        raw_files = files.getlist("query_image") if hasattr(files, "getlist") else [files["query_image"]]
        if len(raw_files) != 1:
            raise MatchingServiceError(
                "invalid_image", "Only one query_image file may be uploaded per search request.", status_code=400
            )
        raw_query_image = raw_files[0]
    elif "query_image" in data and data.get("query_image") is not None:
        val = data.get("query_image")
        if isinstance(val, UploadedFile):
            raw_query_image = val
        elif is_multipart and isinstance(val, str) and val == "":
            raw_query_image = None
        else:
            raise MatchingServiceError(
                "invalid_image",
                "query_image must be uploaded as a multipart JPEG or PNG file, never a URL or path.",
                status_code=400,
            )

    if is_multipart and "query_text" in data and isinstance(data.get("query_text"), str) and data.get("query_text") == "":
        raw_text = None
    else:
        raw_text = _parse_optional_str(data.get("query_text"), field="query_text")

    return MatchingSearchRequest(
        mode=mode,
        query_text=raw_text,
        query_image=raw_query_image,
        lost_report_id=_parse_optional_uuid_str(data.get("lost_report_id"), field="lost_report_id"),
        location_ids=_parse_location_ids(data),
        category_id=_parse_optional_uuid_str(data.get("category_id"), field="category_id"),
        found_from=data.get("found_from") if data.get("found_from") not in (None, "") else None,
        found_until=data.get("found_until") if data.get("found_until") not in (None, "") else None,
        include_unknown_dates=_parse_bool_flag(
            data.get("include_unknown_dates"),
            field="include_unknown_dates",
            default=None,
            is_multipart=is_multipart,
        ),
        expanded=bool(
            _parse_bool_flag(
                data.get("expanded"),
                field="expanded",
                default=False,
                is_multipart=is_multipart,
            )
        ),
    )


class MatchingSearchView(APIView):
    """Authenticated session + CSRF matching search endpoint (`POST /api/v1/matching/search/`)."""

    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONRenderer]
    parser_classes = [JSONParser, MultiPartParser]
    http_method_names = ["post", "options"]

    def post(self, request, *args, **kwargs):
        max_multipart = int(getattr(settings, "MATCHING_MAX_MULTIPART_BYTES", 8 * 1024 * 1024 + 256 * 1024))
        raw_cl = request.META.get("CONTENT_LENGTH")
        if raw_cl:
            try:
                if int(raw_cl) > max_multipart:
                    return _error_response(
                        code="upload_too_large",
                        detail="Request payload exceeds the maximum permitted upload size.",
                        status_code=413,
                    )
            except ValueError:
                return _error_response(code="invalid_query", detail="Invalid Content-Length header.", status_code=400)

        try:
            search_req = _extract_search_request(request)
            payload, http_status = execute_matching_search(request=request, search_req=search_req)
        except MatchingServiceError as exc:
            return _error_response(
                code=exc.failure_code,
                detail=exc.message,
                status_code=exc.status_code,
                retry_after=exc.retry_after,
            )
        except APIException:
            raise
        except Exception as exc:
            logger.error("matching_search_unexpected_error", extra={"outcome_code": "internal_error", "err_type": exc.__class__.__name__})
            return _error_response(
                code="internal_error",
                detail="An unexpected internal error occurred while processing the search.",
                status_code=500,
            )

        resp = Response(payload, status=http_status)
        resp["Cache-Control"] = "no-store, private"
        resp["Pragma"] = "no-cache"
        resp["X-Content-Type-Options"] = "nosniff"
        return resp

    def handle_exception(self, exc):
        if isinstance(exc, MatchingUploadError):
            resp = _error_response(code=exc.failure_code, detail=str(exc), status_code=exc.status_code)
            self.headers = self.default_response_headers
            return self.finalize_response(self.request, resp)
        if isinstance(exc, UnsupportedMediaType):
            resp = _error_response(
                code="unsupported_media_type",
                detail="Unsupported media type; send application/json or multipart/form-data.",
                status_code=415,
            )
            self.headers = self.default_response_headers
            return self.finalize_response(self.request, resp)
        resp = super().handle_exception(exc)
        if resp is not None:
            resp["Cache-Control"] = "no-store, private"
            resp["Pragma"] = "no-cache"
        return resp


_MATCHING_VIEW = MatchingSearchView.as_view()


@never_cache
def matching_search(request: HttpRequest, *args, **kwargs):
    """Wrap DRF dispatch inside an isolated private multipart spool directory & strict error cleanup."""
    is_multipart = str(request.META.get("CONTENT_TYPE", "") or "").lower().startswith("multipart/form-data")
    already_scoped = any(isinstance(h, BoundedPrivateUploadHandler) for h in getattr(request, "_upload_handlers", ()) or ())
    if request.method == "POST" and is_multipart and not already_scoped:
        try:
            with matching_upload_scope(request):
                return _MATCHING_VIEW(request, *args, **kwargs)
        except MatchingUploadError as exc:
            # Handles edge cases where middleware/auth touches request.POST outside APIView.post.
            from django.http import JsonResponse

            resp = JsonResponse({"detail": str(exc), "code": exc.failure_code}, status=exc.status_code)
            resp["Cache-Control"] = "no-store, private"
            resp["Pragma"] = "no-cache"
            resp["X-Content-Type-Options"] = "nosniff"
            return resp
        except Exception as exc:
            if getattr(exc, "failure_code", None) == "unsafe_temp_root":
                from django.http import JsonResponse

                resp = JsonResponse(
                    {"detail": "Matching service temporary storage configuration is unavailable.", "code": "matching_unavailable"},
                    status=503,
                )
                resp["Cache-Control"] = "no-store, private"
                resp["Pragma"] = "no-cache"
                return resp
            raise
    return _MATCHING_VIEW(request, *args, **kwargs)
