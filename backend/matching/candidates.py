"""Authorization-safe candidate selection and revalidation for AI matching.

Reuses Phase 3 read boundaries (`public_found_items`, `public_images`,
`own_lost_reports`, `eligible_lost_report_locations`) without database writes,
scoring, or private-field exposure.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Prefetch, Q
from django.utils import timezone

from inventory.authorization import own_lost_reports, public_found_items
from inventory.image_access import public_images
from inventory.lost_reports import eligible_lost_report_locations
from inventory.models import Category, LostReport


class InvalidCandidateScopeError(ValidationError):
    """Raised when location, category, date, or report filters are invalid."""


@dataclass(frozen=True)
class CandidateFilter:
    location_ids: tuple[UUID | str, ...] | list[UUID | str] | None = None
    category_id: UUID | str | None = None
    found_from: date | str | None = None
    found_until: date | str | None = None
    include_unknown_dates: bool | None = None
    expanded: bool = False


@dataclass(frozen=True)
class EffectiveFilters:
    location_ids: tuple[UUID, ...]
    category_id: UUID | None
    found_from: date | None
    found_until: date | None
    include_unknown_dates: bool
    expanded: bool
    report_id: UUID | None


@dataclass(frozen=True)
class CandidatePreview:
    image_public_id: UUID
    preview_token: UUID
    position: int


@dataclass(frozen=True)
class CandidateItem:
    item_public_id: UUID
    publication_revision: UUID
    category_public_id: UUID
    category_code: str
    category_name_en: str
    category_name_ml: str
    description_en: str
    description_ml: str
    location_public_id: UUID
    location_label: str
    found_on: date | None
    has_photo_exception: bool
    previews: tuple[CandidatePreview, ...]


@dataclass(frozen=True)
class CandidateSnapshot:
    effective_filters: EffectiveFilters
    candidates: tuple[CandidateItem, ...]
    notices: tuple[str, ...] = ()


def _parse_uuid(value: UUID | str, *, field: str) -> UUID:
    if isinstance(value, UUID):
        return value
    if not isinstance(value, str):
        raise InvalidCandidateScopeError({field: "Provide a valid UUID."})
    try:
        return UUID(value.strip())
    except (ValueError, AttributeError) as exc:
        raise InvalidCandidateScopeError({field: "Provide a valid UUID."}) from exc


def _parse_date(value: date | str | None, *, field: str, today: date) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime) or isinstance(value, bool):
        raise InvalidCandidateScopeError({field: "Use an ISO calendar date (YYYY-MM-DD)."})
    if isinstance(value, date):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = date.fromisoformat(value.strip())
        except ValueError as exc:
            raise InvalidCandidateScopeError({field: "Use an ISO calendar date (YYYY-MM-DD)."}) from exc
    else:
        raise InvalidCandidateScopeError({field: "Use an ISO calendar date (YYYY-MM-DD)."})
    if parsed > today:
        raise InvalidCandidateScopeError({field: "Date filters cannot be in the future."})
    return parsed


def _require_active_actor(actor) -> None:
    if actor is None or not getattr(actor, "is_authenticated", False) or getattr(actor, "pk", None) is None:
        raise PermissionDenied("An active authenticated account is required.")
    if not get_user_model().objects.filter(pk=actor.pk, is_active=True).exists():
        raise PermissionDenied("An active authenticated account is required.")


def _validate_locations(raw_ids: Iterable[UUID | str] | None) -> tuple[UUID, ...]:
    if raw_ids is None:
        raise InvalidCandidateScopeError({"location_ids": "Select at least one valid location."})
    deduped: list[UUID] = []
    seen: set[UUID] = set()
    for raw in raw_ids:
        parsed = _parse_uuid(raw, field="location_ids")
        if parsed not in seen:
            seen.add(parsed)
            deduped.append(parsed)
    if not deduped:
        raise InvalidCandidateScopeError({"location_ids": "Select at least one valid location."})
    valid_set = set(
        eligible_lost_report_locations()
        .filter(public_id__in=deduped)
        .values_list("public_id", flat=True)
    )
    if len(valid_set) != len(deduped):
        # Generic error avoids confirming whether a restricted or inactive location exists.
        raise InvalidCandidateScopeError({"location_ids": "Choose valid, currently participating locations."})
    return tuple(deduped)


def _validate_category(raw_category_id: UUID | str | None) -> UUID | None:
    if raw_category_id is None or raw_category_id == "":
        return None
    cat_uuid = _parse_uuid(raw_category_id, field="category_id")
    if not Category.objects.filter(is_active=True, public_id=cat_uuid).exists():
        raise InvalidCandidateScopeError({"category_id": "Choose an active category."})
    return cat_uuid


def _resolve_dates(
    *,
    found_from: date | str | None,
    found_until: date | str | None,
    include_unknown_dates: bool | None,
) -> tuple[date | None, date | None, bool]:
    today = timezone.localdate()
    parsed_from = _parse_date(found_from, field="found_from", today=today)
    parsed_until = _parse_date(found_until, field="found_until", today=today)
    if parsed_from is not None and parsed_until is not None and parsed_from > parsed_until:
        raise InvalidCandidateScopeError({"found_until": "Latest found date must be on or after earliest date."})
    if include_unknown_dates is not None and type(include_unknown_dates) is not bool:
        raise InvalidCandidateScopeError({"include_unknown_dates": "Provide a boolean flag."})

    has_date_bound = parsed_from is not None or parsed_until is not None
    if include_unknown_dates is None:
        effective_unknown = not has_date_bound
    else:
        effective_unknown = include_unknown_dates
    return parsed_from, parsed_until, effective_unknown


def _resolve_report_context(
    *,
    actor,
    report_id: UUID | str,
    filters: CandidateFilter,
) -> tuple[UUID, tuple[UUID, ...], date | str | None, date | str | None, tuple[str, ...]]:
    report_uuid = _parse_uuid(report_id, field="report_id")
    report = (
        own_lost_reports(actor)
        .filter(public_id=report_uuid, status=LostReport.Status.OPEN)
        .prefetch_related("location_links__location")
        .first()
    )
    if report is None:
        raise InvalidCandidateScopeError({"report_id": "The selected lost report is unavailable for matching."})

    linked_public_ids = [link.location.public_id for link in report.location_links.all()]
    eligible_set = set(
        eligible_lost_report_locations()
        .filter(public_id__in=linked_public_ids)
        .values_list("public_id", flat=True)
    )
    still_eligible = tuple(uid for uid in linked_public_ids if uid in eligible_set)
    notices: list[str] = []
    if len(still_eligible) < len(linked_public_ids):
        notices.append("One or more previously selected locations on your report are no longer available.")

    if filters.location_ids is None:
        if not still_eligible:
            raise InvalidCandidateScopeError(
                {"location_ids": "No previously selected report locations remain available; choose an eligible location to search."}
            )
        resolved_locations = still_eligible
    else:
        resolved_locations = _validate_locations(filters.location_ids)
        if not filters.expanded and not set(resolved_locations).issubset(set(still_eligible)):
            raise InvalidCandidateScopeError(
                {"location_ids": "Requested locations exceed the saved report scope unless explicit expansion is enabled."}
            )

    # Normalize empty string date inputs to None before resolving against report scope
    raw_from = None if filters.found_from in (None, "") else filters.found_from
    raw_until = None if filters.found_until in (None, "") else filters.found_until

    today = timezone.localdate()
    parsed_req_from = _parse_date(raw_from, field="found_from", today=today)
    parsed_req_until = _parse_date(raw_until, field="found_until", today=today)
    if parsed_req_from is not None and parsed_req_until is not None and parsed_req_from > parsed_req_until:
        raise InvalidCandidateScopeError({"found_until": "Latest found date must be on or after earliest date."})

    if not filters.expanded:
        if report.lost_from is not None and parsed_req_from is not None and parsed_req_from < report.lost_from:
            raise InvalidCandidateScopeError(
                {"found_from": "Requested date range exceeds the saved report scope unless explicit expansion is enabled."}
            )
        if report.lost_until is not None and parsed_req_until is not None and parsed_req_until > report.lost_until:
            raise InvalidCandidateScopeError(
                {"found_until": "Requested date range exceeds the saved report scope unless explicit expansion is enabled."}
            )

    effective_from = parsed_req_from if parsed_req_from is not None else report.lost_from
    effective_until = parsed_req_until if parsed_req_until is not None else report.lost_until
    return report.public_id, resolved_locations, effective_from, effective_until, tuple(notices)


def _apply_date_filter(queryset, *, found_from: date | None, found_until: date | None, include_unknown_dates: bool):
    date_q = Q()
    if found_from is not None:
        date_q &= Q(found_on__gte=found_from)
    if found_until is not None:
        date_q &= Q(found_on__lte=found_until)

    if found_from is None and found_until is None:
        if include_unknown_dates:
            return queryset
        return queryset.filter(found_on__isnull=False)

    if include_unknown_dates:
        return queryset.filter(date_q | Q(found_on__isnull=True))
    return queryset.filter(date_q & Q(found_on__isnull=False))


def _build_candidate_item(item) -> CandidateItem:
    review = item.publication_review
    previews = tuple(
        CandidatePreview(
            image_public_id=img.public_id,
            preview_token=img.preview_token,
            position=img.position,
        )
        for img in getattr(item, "approved_previews", ())
    )
    return CandidateItem(
        item_public_id=item.public_id,
        publication_revision=review.revision,
        category_public_id=item.category.public_id,
        category_code=item.category.code,
        category_name_en=item.category.name_en,
        category_name_ml=item.category.name_ml,
        description_en=review.description_en,
        description_ml=review.description_ml,
        location_public_id=item.custody_location.public_id,
        location_label=review.location_label,
        found_on=item.found_on,
        has_photo_exception=bool(review.sensitive and review.exception_by_id),
        previews=previews,
    )


def select_candidates(
    actor,
    filters: CandidateFilter | EffectiveFilters,
    *,
    report_id: UUID | str | None = None,
) -> CandidateSnapshot:
    """Select currently eligible public candidates matching authorized location/date filters."""
    _require_active_actor(actor)
    if type(filters.expanded) is not bool:
        raise InvalidCandidateScopeError({"expanded": "Provide a boolean flag."})

    effective_report_id = report_id
    if isinstance(filters, EffectiveFilters) and effective_report_id is None:
        effective_report_id = filters.report_id

    notices: tuple[str, ...] = ()
    if effective_report_id is not None:
        parsed_report_id, effective_locations, raw_from, raw_until, notices = _resolve_report_context(
            actor=actor,
            report_id=effective_report_id,
            filters=filters if isinstance(filters, CandidateFilter) else CandidateFilter(
                location_ids=filters.location_ids,
                category_id=filters.category_id,
                found_from=filters.found_from,
                found_until=filters.found_until,
                include_unknown_dates=filters.include_unknown_dates,
                expanded=filters.expanded,
            ),
        )
    else:
        parsed_report_id = None
        effective_locations = _validate_locations(filters.location_ids)
        raw_from = filters.found_from
        raw_until = filters.found_until

    effective_category = _validate_category(filters.category_id)
    effective_from, effective_until, effective_unknown = _resolve_dates(
        found_from=raw_from,
        found_until=raw_until,
        include_unknown_dates=filters.include_unknown_dates,
    )

    base_qs = (
        public_found_items()
        .filter(custody_location__public_id__in=effective_locations)
    )
    if effective_category is not None:
        base_qs = base_qs.filter(category__public_id=effective_category)
    base_qs = _apply_date_filter(
        base_qs,
        found_from=effective_from,
        found_until=effective_until,
        include_unknown_dates=effective_unknown,
    )

    item_rows = list(
        base_qs.order_by("public_id")
        .distinct()
        .values_list(
            "id",
            "public_id",
            "publication_review__revision",
            "category__public_id",
            "category__code",
            "category__name_en",
            "category__name_ml",
            "publication_review__description_en",
            "publication_review__description_ml",
            "custody_location__public_id",
            "publication_review__location_label",
            "found_on",
            "publication_review__sensitive",
            "publication_review__exception_by_id",
        )
    )

    previews_by_item: dict[int, list[CandidatePreview]] = {}
    if item_rows:
        item_ids = [row[0] for row in item_rows]
        img_rows = (
            public_images()
            .filter(found_item_id__in=item_ids)
            .order_by("found_item_id", "position", "pk")
            .values_list("found_item_id", "public_id", "preview_token", "position")
        )
        for found_item_id, img_pub_id, preview_token, position in img_rows:
            previews_by_item.setdefault(found_item_id, []).append(
                CandidatePreview(
                    image_public_id=img_pub_id,
                    preview_token=preview_token,
                    position=position,
                )
            )

    candidates = tuple(
        CandidateItem(
            item_public_id=pub_id,
            publication_revision=pub_rev,
            category_public_id=cat_pub_id,
            category_code=cat_code,
            category_name_en=cat_en,
            category_name_ml=cat_ml,
            description_en=desc_en,
            description_ml=desc_ml,
            location_public_id=loc_pub_id,
            location_label=loc_label,
            found_on=found_on,
            has_photo_exception=bool(sensitive and exc_by_id),
            previews=tuple(previews_by_item.get(item_pk, ())),
        )
        for (
            item_pk,
            pub_id,
            pub_rev,
            cat_pub_id,
            cat_code,
            cat_en,
            cat_ml,
            desc_en,
            desc_ml,
            loc_pub_id,
            loc_label,
            found_on,
            sensitive,
            exc_by_id,
        ) in item_rows
    )
    effective = EffectiveFilters(
        location_ids=effective_locations,
        category_id=effective_category,
        found_from=effective_from,
        found_until=effective_until,
        include_unknown_dates=effective_unknown,
        expanded=filters.expanded,
        report_id=parsed_report_id,
    )
    return CandidateSnapshot(
        effective_filters=effective,
        candidates=candidates,
        notices=notices,
    )


def revalidate_candidates(actor, snapshot: CandidateSnapshot) -> CandidateSnapshot:
    """Re-verify actor, report, scope, descriptions, category, dates, revisions, and preview tokens.

    Excludes any candidate whose eligibility, scoring-relevant fields, publication
    revision, or approved preview token set changed since initial selection.
    """
    fresh = select_candidates(
        actor,
        snapshot.effective_filters,
        report_id=snapshot.effective_filters.report_id,
    )
    fresh_by_id = {c.item_public_id: c for c in fresh.candidates}

    unchanged: list[CandidateItem] = []
    for old_item in snapshot.candidates:
        current = fresh_by_id.get(old_item.item_public_id)
        if current is None or current != old_item:
            continue
        unchanged.append(current)

    return CandidateSnapshot(
        effective_filters=fresh.effective_filters,
        candidates=tuple(unchanged),
        notices=fresh.notices,
    )
