"""Authenticated API-facing search service connecting DRF views to `ranking.py` (Phase 4.15).

Enforces strict ordering:
  1. Runtime enablement, policy integrity, and provisional environment gates (no fallback thresholds).
  2. Active account & DRF request schema validation (no unexpected fields or source ambiguity).
  3. Per-account & per-IP sliding-window throttling BEFORE image decode, DB scan, or CLIP load.
  4. Owner-scoped LostReport resolution + bounded `query_text` / `query_image` validation.
  5. Bounded CPU concurrency admission (default immediate rejection when slot busy).
  6. `ranking.search_ranked()` execution + final post-ranking `public_items()` projection check.
  7. Privacy-safe telemetry (zero query text, filenames, raw tokens, paths, or `AuditLog` writes).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Mapping
from uuid import UUID

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Prefetch
from django.urls import reverse

from inventory import authorization as inv_scope, image_access
from inventory.models import FoundItem, LostReport
from matching.admission import (
    MatchingAdmissionError,
    ensure_single_process_limits_permitted,
    extract_client_ip,
    get_admission_gate,
    get_rate_limiter,
)
from matching.candidates import CandidateFilter, InvalidCandidateScopeError
from matching.encoders import MissingMLDependencyError, ModelRecipeError
from matching.hybrid import HybridEncoderError, InvalidHybridQueryError
from matching.image_image import InvalidQueryImageError
from matching.image_preprocessing import (
    MAX_IMAGE_BYTES,
    ImagePreprocessingError,
    MissingImageDependencyError,
    read_bounded_stream,
    validate_and_decode_rgb,
)
from matching.keywords import MissingMLDependencyError as MissingKeywordMLDependencyError
from matching.ranking import (
    InvalidThresholdConfigError,
    NO_CLOSE_MATCH_MESSAGE,
    RankedSearchResult,
    load_threshold_policy,
    search_ranked,
)
from matching.text_preprocessing import PreprocessingError, preprocess_text
from matching.upload_security import MatchingUploadError, get_matching_temp_root

logger = logging.getLogger("matching.api")

ALLOWED_API_MODES = ("text", "image", "combined")


class MatchingServiceError(Exception):
    """Controlled service exception mapped deterministically to safe HTTP responses."""

    def __init__(
        self,
        failure_code: str,
        message: str,
        *,
        status_code: int,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.failure_code = failure_code
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after


@dataclass(frozen=True)
class MatchingSearchRequest:
    mode: str
    query_text: str | None = None
    query_image: Any | None = None
    lost_report_id: UUID | str | None = None
    location_ids: tuple[UUID | str, ...] | list[UUID | str] | None = None
    category_id: UUID | str | None = None
    found_from: Any = None
    found_until: Any = None
    include_unknown_dates: bool | None = None
    expanded: bool = False


def _validate_policy_and_runtime():
    if not getattr(settings, "MATCHING_API_ENABLED", False):
        raise MatchingServiceError(
            "matching_unavailable",
            "Matching search service is disabled in the current configuration.",
            status_code=503,
        )
    try:
        ensure_single_process_limits_permitted()
    except MatchingAdmissionError as exc:
        raise MatchingServiceError(
            exc.failure_code,
            str(exc),
            status_code=exc.status_code,
            retry_after=exc.retry_after,
        ) from exc

    allow_provisional = bool(getattr(settings, "MATCHING_ALLOW_PROVISIONAL_POLICY", False))
    config_path = getattr(settings, "MATCHING_THRESHOLD_CONFIG_PATH", None)
    try:
        return load_threshold_policy(config_path=config_path, require_final_frozen=not allow_provisional)
    except InvalidThresholdConfigError as exc:
        raise MatchingServiceError(
            "matching_unavailable",
            "Matching threshold policy is unavailable or not cleared for this environment.",
            status_code=503,
        ) from exc


def _require_active_user(actor) -> None:
    if actor is None or not getattr(actor, "is_authenticated", False) or getattr(actor, "pk", None) is None:
        raise MatchingServiceError(
            "authentication_required",
            "Authentication credentials were not provided.",
            status_code=403,
        )
    if not get_user_model().objects.filter(pk=actor.pk, is_active=True).exists():
        raise MatchingServiceError(
            "account_inactive",
            "An active account is required to search.",
            status_code=403,
        )


def _derive_report_text(report: LostReport) -> str:
    parts = [p.strip() for p in (report.description_en or "", report.description_ml or "") if p and p.strip()]
    return " ".join(parts)


def _read_validate_and_keep_query_image(source: Any, *, max_bytes: int):
    if isinstance(source, (str, Path)):
        raise MatchingServiceError(
            "invalid_image",
            "Provide an uploaded JPEG or PNG file rather than a URL or filesystem path.",
            status_code=400,
        )
    try:
        if isinstance(source, (bytes, bytearray)):
            raw = bytes(source)
        elif hasattr(source, "read"):
            raw = read_bounded_stream(source, max_bytes=max_bytes)
        else:
            raise MatchingServiceError(
                "invalid_image",
                "Query image must be a valid JPEG or PNG upload.",
                status_code=400,
            )
        if not raw:
            raise MatchingServiceError("invalid_image", "Uploaded image file is empty.", status_code=400)
        if len(raw) > max_bytes:
            raise MatchingServiceError(
                "upload_too_large",
                "Uploaded image exceeds the 8 MiB maximum limit.",
                status_code=413,
            )
        clean_rgb, meta = validate_and_decode_rgb(raw, max_bytes=max_bytes)
        return raw, meta, clean_rgb
    except ImagePreprocessingError as exc:
        if exc.failure_code == "file_too_large":
            raise MatchingServiceError(
                "upload_too_large",
                "Uploaded image exceeds the 8 MiB maximum limit.",
                status_code=413,
            ) from exc
        raise MatchingServiceError(
            "invalid_image",
            "Upload a valid single-frame JPEG or PNG image within size and resolution limits.",
            status_code=400,
        ) from exc


def _read_and_validate_query_bytes(source: Any, *, max_bytes: int) -> bytes:
    raw, _meta, clean_rgb = _read_validate_and_keep_query_image(source, max_bytes=max_bytes)
    clean_rgb.close()
    return raw


def _project_safe_results(
    ranked: RankedSearchResult,
    *,
    request,
) -> list[dict[str, Any]]:
    if ranked.status != "matched" or not ranked.suggestions:
        return []

    wanted_ids = [s.item_public_id for s in ranked.suggestions]
    live_items = (
        inv_scope.public_found_items()
        .filter(public_id__in=wanted_ids)
        .select_related("category", "publication_review")
        .prefetch_related(
            Prefetch(
                "images",
                queryset=image_access.public_images()
                .only("public_id", "found_item", "position", "preview_token")
                .order_by("position", "pk"),
                to_attr="approved_previews",
            )
        )
    )
    by_pub_id = {item.public_id: item for item in live_items}

    projected: list[dict[str, Any]] = []
    for sugg in ranked.suggestions:
        item = by_pub_id.get(sugg.item_public_id)
        if item is None:
            continue
        review = item.publication_review
        if review.revision != sugg.publication_revision:
            continue
        previews = list(getattr(item, "approved_previews", ()))
        if sugg.winning_image_public_id is not None:
            matching_preview = next(
                (p for p in previews if p.public_id == sugg.winning_image_public_id),
                None,
            )
            if matching_preview is None or matching_preview.preview_token != sugg.winning_preview_token:
                continue

        preview_urls = [
            reverse("public-item-image", args=[review.revision, img.public_id])
            for img in previews
        ]
        projected.append({
            "item_id": str(item.public_id),
            "description_en": review.description_en,
            "description_ml": review.description_ml,
            "category": {
                "public_id": str(item.category.public_id),
                "name_en": item.category.name_en,
                "name_ml": item.category.name_ml,
            },
            "location": {
                "label": review.location_label,
            },
            "previews": preview_urls,
        })
        if len(projected) >= 3:
            break
    return projected


def execute_matching_search(
    *,
    request,
    search_req: MatchingSearchRequest,
    temp_root: Path | str | None = None,
    text_encode_fn=None,
    image_encode_fn=None,
    bypass_rate_limit: bool = False,
) -> tuple[dict[str, Any], int]:
    """Execute the full authenticated Phase 4.15 search flow returning `(payload, http_status)`."""
    t_start = time.perf_counter()
    actor = getattr(request, "user", None)
    outcome_code = "ok"

    try:
        # 1. Feature, single-process safety & threshold policy checks.
        policy = _validate_policy_and_runtime()

        # 2. Active authenticated user check.
        _require_active_user(actor)

        # 3. Validate explicit mode & source non-ambiguity before throttling/decoding.
        mode = str(search_req.mode or "").strip()
        if mode not in ALLOWED_API_MODES:
            raise MatchingServiceError(
                "unsupported_mode",
                "Mode must be one of: text, image, combined.",
                status_code=400,
            )

        has_report = search_req.lost_report_id is not None
        has_ad_hoc_text = search_req.query_text is not None and str(search_req.query_text).strip() != ""
        has_ad_hoc_image = search_req.query_image is not None

        if has_report:
            if search_req.query_text is not None or has_ad_hoc_image:
                raise MatchingServiceError(
                    "invalid_query",
                    "Do not combine lost_report_id with ad hoc query_text or query_image; submit one query source.",
                    status_code=400,
                )
        else:
            if mode == "text":
                if not has_ad_hoc_text:
                    raise MatchingServiceError("invalid_query", "query_text is required for text mode.", status_code=400)
                if has_ad_hoc_image:
                    raise MatchingServiceError(
                        "invalid_query", "query_image is not allowed in text mode.", status_code=400
                    )
            elif mode == "image":
                if not has_ad_hoc_image:
                    raise MatchingServiceError("invalid_query", "query_image is required for image mode.", status_code=400)
                if search_req.query_text is not None and str(search_req.query_text) != "":
                    raise MatchingServiceError(
                        "invalid_query", "query_text is not allowed in image mode.", status_code=400
                    )
            elif mode == "combined":
                if not has_ad_hoc_text or not has_ad_hoc_image:
                    raise MatchingServiceError(
                        "invalid_query",
                        "Both query_text and query_image are required for combined mode.",
                        status_code=400,
                    )

        max_query_chars = int(getattr(settings, "MATCHING_MAX_QUERY_TEXT_CHARS", 512))
        if search_req.query_text is not None and len(search_req.query_text) > max_query_chars:
            raise MatchingServiceError(
                "invalid_query",
                f"query_text exceeds the {max_query_chars}-character limit.",
                status_code=400,
            )

        # 4. Per-account & per-IP rate limiting BEFORE report queries, image decode, or model load.
        if not bypass_rate_limit:
            try:
                get_rate_limiter().consume(
                    user_id=actor.pk,
                    client_ip=extract_client_ip(request),
                )
            except MatchingAdmissionError as exc:
                raise MatchingServiceError(
                    exc.failure_code,
                    str(exc),
                    status_code=exc.status_code,
                    retry_after=exc.retry_after,
                ) from exc

        # 5. Resolve query text / image from either owner LostReport or bounded ad hoc upload.
        resolved_text: str | None = None
        resolved_image_bytes: bytes | None = None
        resolved_prevalidated_image = None
        max_upload_bytes = int(getattr(settings, "MATCHING_MAX_UPLOAD_BYTES", MAX_IMAGE_BYTES))

        if has_report:
            try:
                report_uuid = (
                    search_req.lost_report_id
                    if isinstance(search_req.lost_report_id, UUID)
                    else UUID(str(search_req.lost_report_id).strip())
                )
            except (ValueError, AttributeError) as exc:
                raise MatchingServiceError(
                    "invalid_scope", "Provide a valid lost_report_id UUID.", status_code=400
                ) from exc

            report = inv_scope.own_lost_reports(actor).filter(public_id=report_uuid).first()
            if report is None:
                # Privacy: nonexistent, cross-user, or inaccessible report returns generic 404.
                raise MatchingServiceError(
                    "lost_report_not_found",
                    "Requested lost report was not found.",
                    status_code=404,
                )
            if report.status != LostReport.Status.OPEN:
                raise MatchingServiceError(
                    "invalid_scope",
                    "Only open lost reports can be searched.",
                    status_code=400,
                )

            if mode in {"text", "combined"}:
                resolved_text = _derive_report_text(report)
                if not resolved_text:
                    raise MatchingServiceError(
                        "invalid_query",
                        "Selected lost report has no searchable description.",
                        status_code=400,
                    )
            if mode in {"image", "combined"}:
                owner_img = (
                    image_access.owner_images(actor)
                    .filter(lost_report=report)
                    .order_by("position", "pk")
                    .first()
                )
                if owner_img is None or not owner_img.original:
                    raise MatchingServiceError(
                        "invalid_image",
                        "Selected lost report has no active query image for visual search.",
                        status_code=400,
                    )
                try:
                    with owner_img.original.open("rb") as fh:
                        resolved_prevalidated_image = _read_validate_and_keep_query_image(
                            fh, max_bytes=max_upload_bytes
                        )
                        resolved_image_bytes = resolved_prevalidated_image[0]
                except OSError as exc:
                    raise MatchingServiceError(
                        "matching_unavailable",
                        "Saved report image could not be accessed.",
                        status_code=503,
                    ) from exc
        else:
            if search_req.location_ids is None or len(search_req.location_ids) == 0:
                raise MatchingServiceError(
                    "invalid_scope",
                    "Select at least one eligible location.",
                    status_code=400,
                )
            if mode in {"text", "combined"}:
                resolved_text = search_req.query_text
            if mode in {"image", "combined"}:
                resolved_prevalidated_image = _read_validate_and_keep_query_image(
                    search_req.query_image, max_bytes=max_upload_bytes
                )
                resolved_image_bytes = resolved_prevalidated_image[0]

        # Validate text safely (without storing raw query) before acquiring heavy inference slot.
        try:
            if resolved_text is not None:
                try:
                    preprocess_text(resolved_text)
                except PreprocessingError as exc:
                    raise MatchingServiceError(
                        "invalid_query",
                        "Query text is empty, too long, or contains unsupported control characters.",
                        status_code=400,
                    ) from exc

            # Validate temp root cleanly before concurrency gate when image is used.
            validated_temp_root = get_matching_temp_root(temp_root=temp_root)

            filters = CandidateFilter(
                location_ids=search_req.location_ids,
                category_id=search_req.category_id,
                found_from=search_req.found_from,
                found_until=search_req.found_until,
                include_unknown_dates=search_req.include_unknown_dates,
                expanded=search_req.expanded,
            )

            # 6. Acquire bounded CPU inference slot & run ranked retrieval.
            req_deadline = float(getattr(settings, "MATCHING_REQUEST_DEADLINE_SECONDS", 30.0) or 30.0)
            try:
                with get_admission_gate().acquire():
                    if (time.perf_counter() - t_start) > req_deadline:
                        raise MatchingServiceError(
                            "inference_capacity_exceeded",
                            "Search request exceeded the allowed processing budget.",
                            status_code=503,
                        )
                    ranked = search_ranked(
                        actor,
                        filters,
                        query_text=resolved_text,
                        image_source=resolved_image_bytes,
                        report_id=search_req.lost_report_id,
                        mode=mode,
                        policy=policy,
                        temp_root=validated_temp_root,
                        text_encode_fn=text_encode_fn,
                        image_encode_fn=image_encode_fn,
                        _prevalidated_image=resolved_prevalidated_image,
                    )
            except MatchingAdmissionError as exc:
                raise MatchingServiceError(
                    exc.failure_code,
                    str(exc),
                    status_code=exc.status_code,
                    retry_after=exc.retry_after,
                ) from exc
            except PermissionDenied as exc:
                raise MatchingServiceError(
                    "account_inactive",
                    "An active authenticated account is required.",
                    status_code=403,
                ) from exc
            except InvalidCandidateScopeError as exc:
                raise MatchingServiceError(
                    "invalid_scope",
                    "Requested search scope or filters are invalid or unavailable.",
                    status_code=400,
                ) from exc
            except (InvalidHybridQueryError, InvalidQueryImageError, ImagePreprocessingError, ValidationError) as exc:
                code = getattr(exc, "failure_code", "invalid_query")
                if code in {"unsafe_temp_root", "corrupt_or_missing_config"}:
                    raise MatchingServiceError(
                        "matching_unavailable",
                        "Matching service temporary configuration is unavailable.",
                        status_code=503,
                    ) from exc
                mapped_code = "invalid_image" if isinstance(exc, (InvalidQueryImageError, ImagePreprocessingError)) else "invalid_query"
                raise MatchingServiceError(
                    mapped_code,
                    "Search query input failed validation.",
                    status_code=400,
                ) from exc
            except (
                HybridEncoderError,
                MissingMLDependencyError,
                MissingImageDependencyError,
                MissingKeywordMLDependencyError,
                ModelRecipeError,
                InvalidThresholdConfigError,
            ) as exc:
                raise MatchingServiceError(
                    "matching_unavailable",
                    "AI matching models or dependencies are unavailable in this runtime.",
                    status_code=503,
                ) from exc
        finally:
            if resolved_prevalidated_image is not None:
                try:
                    resolved_prevalidated_image[2].close()
                except Exception:
                    pass
                resolved_prevalidated_image = None
            resolved_image_bytes = None
            resolved_text = None

        # 7. Final post-ranking public eligibility check & strict allowlist projection.
        results = _project_safe_results(ranked, request=request)
        # Native inference cannot be interrupted by a Python deadline. Discard a
        # late result after releasing the slot and cleaning temporary resources.
        if (time.perf_counter() - t_start) > req_deadline:
            raise MatchingServiceError(
                "inference_capacity_exceeded",
                "Search request exceeded the allowed processing budget.",
                status_code=503,
            )
        if results:
            status_str = "matched"
            message: str | None = None
        else:
            status_str = "no_match"
            message = NO_CLOSE_MATCH_MESSAGE

        eff = ranked.effective_filters
        payload: dict[str, Any] = {
            "status": status_str,
            "mode": ranked.matching_mode,
            "message": message,
            "result_count": len(results),
            "results": results,
            "effective_filters": {
                "location_ids": [str(uid) for uid in eff.location_ids],
                "category_id": str(eff.category_id) if eff.category_id else None,
                "found_from": eff.found_from.isoformat() if eff.found_from else None,
                "found_until": eff.found_until.isoformat() if eff.found_until else None,
                "include_unknown_dates": eff.include_unknown_dates,
                "expanded": eff.expanded,
                "report_id": str(eff.report_id) if eff.report_id else None,
            },
            "notices": list(ranked.notices),
            "requires_staff_verification": ranked.requires_staff_verification,
            "threshold_calibrated": ranked.threshold_calibrated,
            "policy_version": ranked.ranking_policy_version,
        }
        outcome_code = status_str
        return payload, 200
    except MatchingServiceError as exc:
        outcome_code = exc.failure_code
        raise
    finally:
        elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        logger.info(
            "matching_search_completed",
            extra={
                "matching_mode": str(getattr(search_req, "mode", "")),
                "outcome_code": outcome_code,
                "elapsed_ms": elapsed_ms,
            },
        )
