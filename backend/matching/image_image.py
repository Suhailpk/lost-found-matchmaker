"""Authorization-safe image-to-image retrieval service (Phase 4.12).

Coordinates:
  1. Actor, report, location, date & catalog authorization via `select_candidates()`
  2. Strict bounded byte/stream image validation & EXIF/alpha sanitization (never arbitrary paths)
  3. Registered recipe verification (`EmbeddingModelVersion` <-> frozen `ModelRecipe`)
  4. Bounded PostgreSQL `ItemEmbedding` lookup with mandatory live SHA-256 verification
  5. Ephemeral `0o700`/`0o600` temp-file encoding via `DualEncoder` with guaranteed `try/finally` cleanup
  6. Vectorized cosine similarity (`similarity.py`) and distinct item-level score aggregation
  7. Final `revalidate_candidates()` + per-contributing-photo checksum revalidation before return

Never persists query images, query embeddings, or retrieval history.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable, Sequence
from uuid import UUID

from inventory.models import ItemImage
from matching.candidates import (
    CandidateFilter,
    CandidateItem,
    CandidateSnapshot,
    EffectiveFilters,
    revalidate_candidates,
    select_candidates,
)
from matching.embeddings import (
    get_fresh_ready_embeddings,
    vectors_as_float32,
    verify_ready_embedding_source,
)
from matching.encoders import (
    DEFAULT_MAX_THREADS,
    EncodedImageEmbedding,
    ModelRecipe,
    ModelRecipeError,
    get_shared_encoder,
)
from matching.image_preprocessing import (
    IMAGE_PREPROCESSING_VERSION,
    MAX_IMAGE_BYTES,
    ImagePreprocessingError,
    PreprocessedImageMetadata,
    ephemeral_query_image_file,
    read_bounded_stream,
    validate_and_decode_rgb,
)
from matching.models import EmbeddingModelVersion, ItemEmbedding
from matching.similarity import (
    RecipeIdentity,
    assert_recipes_compatible,
    cosine_similarity_vector_vs_matrix,
    validate_unit_vector,
)
from matching.text_image import (
    DEFAULT_RECIPE_CODE,
    SUPPORTED_IMAGE_AGGREGATIONS,
    _aggregate_photo_scores,
    _query_count_snapshot,
    verify_model_version_compatible,
)

IMAGE_IMAGE_VERSION = "4.12.0"


class InvalidQueryImageError(ValueError):
    """Raised when uploaded query image input fails signature, format, size, or decode validation."""

    def __init__(self, failure_code: str, message: str) -> None:
        super().__init__(message)
        self.failure_code = failure_code


_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_APPROVED_PROVENANCE_TOKENS = frozenset({"yes", "approved", "true"})
_BLOCKED_PROVENANCE_TOKENS = frozenset({"pending", "no", "denied", "rejected", "unreviewed", "unknown", "quarantined", "excluded", "failed"})


@dataclass(frozen=True)
class EvaluationPhotoRecord:
    """Verified provenance descriptor for independent gallery vs query evaluation pairs."""

    image_id: str
    item_id: str
    original_capture_id: str = ""
    source_image_id: str = ""
    source_sha256: str = ""
    sanitized_sha256: str = ""
    derived_from_image_id: str = ""
    ancestry_ids: tuple[str, ...] = ()
    partition: str = ""
    quarantine_status: str = "active"
    rights_status: str = "approved"
    privacy_reviewed: str = "yes"
    independent_capture_confirmed: str = "yes"
    is_synthetic_augmentation: bool = False
    perceptual_dhash: str = ""


def _valid_hex64(value: str) -> bool:
    return bool(value and _HEX64_RE.fullmatch(value.strip().lower()))


def check_evaluation_pair_independence(
    query: EvaluationPhotoRecord,
    gallery: EvaluationPhotoRecord,
    *,
    require_same_item: bool = True,
    require_approved_provenance: bool = True,
    check_split_match: bool = True,
) -> tuple[bool, str | None]:
    """Verify sufficient verified provenance establishing two independent captures.

    Rejects incomplete/ambiguous provenance, synthetic augmentations, unapproved or
    quarantined records, cross-split leakage, exact duplicates, and direct or indirect
    derived-image ancestry. Never rejects independent photographs solely because their
    perceptual hashes look similar.
    """
    if query.is_synthetic_augmentation or gallery.is_synthetic_augmentation:
        return False, "synthetic_augmentation_not_independent"

    for rec in (query, gallery):
        if not (
            rec.image_id.strip()
            and rec.item_id.strip()
            and rec.original_capture_id.strip()
            and rec.source_image_id.strip()
            and rec.partition.strip()
            and _valid_hex64(rec.source_sha256)
            and _valid_hex64(rec.sanitized_sha256)
        ):
            return False, "incomplete_provenance"
        if rec.partition.strip().lower() == "excluded":
            return False, "excluded_partition"
        if rec.quarantine_status.strip().lower() in _BLOCKED_PROVENANCE_TOKENS - {"pending"}:
            return False, "quarantined_or_excluded_provenance"
        if rec.quarantine_status.strip().lower() not in {"active", "approved_pilot"}:
            return False, "incomplete_provenance"

        status_fields = (
            rec.rights_status.strip().lower(),
            rec.privacy_reviewed.strip().lower(),
            rec.independent_capture_confirmed.strip().lower(),
        )
        if any(val in _BLOCKED_PROVENANCE_TOKENS for val in status_fields):
            return False, "unapproved_or_pending_provenance"
        if require_approved_provenance and not all(val in _APPROVED_PROVENANCE_TOKENS for val in status_fields):
            return False, "unapproved_or_pending_provenance"

    if require_same_item and query.item_id.strip() != gallery.item_id.strip():
        return False, "item_id_mismatch"
    if check_split_match and query.partition.strip() != gallery.partition.strip():
        return False, "split_mismatch"

    if query.image_id == gallery.image_id:
        return False, "identical_image_id"
    if query.original_capture_id == gallery.original_capture_id:
        return False, "same_capture_identity"
    if query.source_image_id == gallery.source_image_id:
        return False, "same_original_source_image"

    q_src_sha = query.source_sha256.strip().lower()
    g_src_sha = gallery.source_sha256.strip().lower()
    q_san_sha = query.sanitized_sha256.strip().lower()
    g_san_sha = gallery.sanitized_sha256.strip().lower()
    if q_src_sha == g_src_sha:
        return False, "identical_source_sha256"
    if q_san_sha == g_san_sha:
        return False, "identical_derivative_sha256"
    if q_src_sha == g_san_sha or q_san_sha == g_src_sha:
        return False, "cross_hash_duplicate"

    q_lineage = {
        x.strip()
        for x in (
            query.image_id,
            query.source_image_id,
            query.derived_from_image_id,
            query.original_capture_id,
            *query.ancestry_ids,
        )
        if x and x.strip()
    }
    g_lineage = {
        x.strip()
        for x in (
            gallery.image_id,
            gallery.source_image_id,
            gallery.derived_from_image_id,
            gallery.original_capture_id,
            *gallery.ancestry_ids,
        )
        if x and x.strip()
    }
    if q_lineage & g_lineage:
        return False, "derived_transformation"

    # Perceptual hash similarity alone never rejects independently captured pairs with full verified provenance.
    return True, None


@dataclass(frozen=True)
class ImageImageDiagnostics:
    candidate_count: int
    candidates_with_ready_embeddings: int
    candidates_without_preview_count: int
    photo_exception_candidate_count: int
    ready_embedding_count: int
    missing_embedding_count: int
    failed_embedding_count: int
    stale_embedding_count: int
    stale_checksum_count: int
    missing_derivative_count: int
    invalid_vector_count: int
    excluded_during_revalidation_count: int
    exact_copy_match_count: int
    query_image_format: str
    query_original_dimensions: tuple[int, int]
    query_oriented_dimensions: tuple[int, int]
    query_had_exif_stripped: bool
    query_had_alpha_flattened: bool
    cleanup_error_codes: tuple[str, ...] = ()
    temp_cleanup_verified: bool = True


@dataclass(frozen=True)
class ImageImageTimings:
    candidate_filter_ms: float
    input_validation_ms: float
    image_preprocessing_ms: float
    query_encoding_ms: float
    db_retrieval_ms: float
    checksum_validation_ms: float
    similarity_scoring_ms: float
    aggregation_ms: float
    revalidation_ms: float
    cleanup_ms: float
    total_ms: float
    db_queries: int


@dataclass(frozen=True)
class ImageImageCandidateScore:
    item_public_id: UUID
    score: float
    signal_available: bool
    recipe_code: str
    model_name: str
    model_revision: str
    publication_revision: UUID
    winning_image_public_id: UUID
    winning_preview_token: UUID
    winning_input_digest: str
    matched_image_count: int
    exact_copy_detected: bool


@dataclass(frozen=True)
class ImageImageSearchResult:
    status: str  # ok | empty_candidates | no_image_signals
    recipe_code: str
    model_name: str
    model_revision: str
    artifact_digest: str
    preprocessing_version: str
    image_preprocessing_version: str
    effective_filters: EffectiveFilters
    ranked: tuple[ImageImageCandidateScore, ...]
    candidate_count: int
    scored_item_count: int
    diagnostics: ImageImageDiagnostics
    timings: ImageImageTimings
    notices: tuple[str, ...] = ()


def _read_and_validate_query_image(
    source: bytes | bytearray | BinaryIO,
) -> tuple[bytes, PreprocessedImageMetadata]:
    """Read bounded byte/stream upload (never arbitrary paths) and validate decoded RGB content."""
    if isinstance(source, (str, Path)):
        raise InvalidQueryImageError(
            "invalid_source",
            "Query image must be provided as bounded bytes or binary stream, not a filesystem path.",
        )
    try:
        if hasattr(source, "read"):
            raw = read_bounded_stream(source, max_bytes=MAX_IMAGE_BYTES)
        elif isinstance(source, (bytes, bytearray)):
            raw = bytes(source)
        else:
            raise InvalidQueryImageError(
                "invalid_source",
                "Query image source must be bytes or a readable binary stream.",
            )
        rgb, meta = validate_and_decode_rgb(raw)
        rgb.close()
        return raw, meta
    except InvalidQueryImageError:
        raise
    except ImagePreprocessingError as exc:
        raise InvalidQueryImageError(exc.failure_code, str(exc)) from exc


def search_image_to_image(
    actor,
    image_source: bytes | bytearray | BinaryIO,
    filters: CandidateFilter | EffectiveFilters,
    *,
    report_id: UUID | str | None = None,
    recipe_code: str = DEFAULT_RECIPE_CODE,
    recipe: ModelRecipe | None = None,
    image_aggregation: str = "max",
    num_threads: int = DEFAULT_MAX_THREADS,
    temp_root: Path | str | None = None,
    image_encode_fn: Callable[[Path], EncodedImageEmbedding] | None = None,
    top_k: int | None = None,
) -> ImageImageSearchResult:
    """Execute authorization-safe image-to-image retrieval over PG16 ItemEmbedding rows."""
    if image_aggregation not in SUPPORTED_IMAGE_AGGREGATIONS:
        raise ValueError(f"Unsupported image_aggregation mode: {image_aggregation}")
    if top_k is not None and top_k < 0:
        raise ValueError("top_k cannot be negative.")

    t_total_start = time.perf_counter()
    q_start = _query_count_snapshot()

    # Step 1: Authorize actor & scope BEFORE decoding query uploads or loading models.
    t_cand_start = time.perf_counter()
    snapshot: CandidateSnapshot = select_candidates(actor, filters, report_id=report_id)
    candidate_filter_ms = (time.perf_counter() - t_cand_start) * 1000.0

    # Step 2: Read bounded upload & validate actual decoded image content cleanly.
    t_val_start = time.perf_counter()
    raw_bytes, query_meta = _read_and_validate_query_image(image_source)
    input_validation_ms = (time.perf_counter() - t_val_start) * 1000.0

    active_recipe = recipe or ModelRecipe.from_json_file()
    if recipe_code and recipe_code != active_recipe.code:
        raise ModelRecipeError(
            f"Requested recipe_code {recipe_code!r} does not match pinned recipe {active_recipe.code!r}."
        )
    resolved_code = active_recipe.code

    model_version = EmbeddingModelVersion.objects.filter(code=resolved_code).first()
    if model_version is None:
        raise ModelRecipeError(f"EmbeddingModelVersion {resolved_code!r} is not registered in PostgreSQL.")
    verify_model_version_compatible(model_version, active_recipe)

    # Step 3: Short-circuit empty authorized candidate sets before DB embeddings or CLIP weights.
    if not snapshot.candidates:
        total_ms = (time.perf_counter() - t_total_start) * 1000.0
        return ImageImageSearchResult(
            status="empty_candidates",
            recipe_code=model_version.code,
            model_name=model_version.model_name,
            model_revision=model_version.model_revision,
            artifact_digest=model_version.artifact_digest,
            preprocessing_version=model_version.preprocessing_version,
            image_preprocessing_version=IMAGE_PREPROCESSING_VERSION,
            effective_filters=snapshot.effective_filters,
            ranked=(),
            candidate_count=0,
            scored_item_count=0,
            diagnostics=ImageImageDiagnostics(
                candidate_count=0,
                candidates_with_ready_embeddings=0,
                candidates_without_preview_count=0,
                photo_exception_candidate_count=0,
                ready_embedding_count=0,
                missing_embedding_count=0,
                failed_embedding_count=0,
                stale_embedding_count=0,
                stale_checksum_count=0,
                missing_derivative_count=0,
                invalid_vector_count=0,
                excluded_during_revalidation_count=0,
                exact_copy_match_count=0,
                query_image_format=query_meta.image_format,
                query_original_dimensions=(query_meta.original_width, query_meta.original_height),
                query_oriented_dimensions=(query_meta.oriented_width, query_meta.oriented_height),
                query_had_exif_stripped=query_meta.had_exif_or_metadata,
                query_had_alpha_flattened=query_meta.had_alpha,
            ),
            timings=ImageImageTimings(
                candidate_filter_ms=candidate_filter_ms,
                input_validation_ms=input_validation_ms,
                image_preprocessing_ms=0.0,
                query_encoding_ms=0.0,
                db_retrieval_ms=0.0,
                checksum_validation_ms=0.0,
                similarity_scoring_ms=0.0,
                aggregation_ms=0.0,
                revalidation_ms=0.0,
                cleanup_ms=0.0,
                total_ms=total_ms,
                db_queries=max(0, _query_count_snapshot() - q_start),
            ),
            notices=snapshot.notices,
        )

    # Step 4: Collect strictly authorized preview identifiers from snapshot.
    preview_public_ids: list[UUID] = []
    preview_meta_by_img_pub_id: dict[UUID, tuple[CandidateItem, UUID]] = {}
    no_preview_count = 0
    photo_exception_count = 0
    for cand in snapshot.candidates:
        if cand.has_photo_exception:
            photo_exception_count += 1
        if not cand.previews:
            no_preview_count += 1
            continue
        for p in cand.previews:
            preview_public_ids.append(p.image_public_id)
            preview_meta_by_img_pub_id[p.image_public_id] = (cand, p.preview_token)

    # Step 5: Retrieve bounded PG embeddings and enforce mandatory derivative SHA-256 verification.
    t_db_start = time.perf_counter()
    if preview_public_ids:
        img_rows = list(ItemImage.objects.filter(public_id__in=preview_public_ids).values("id", "public_id"))
        img_id_to_pub = {row["id"]: row["public_id"] for row in img_rows}
        bounded_db_image_ids = list(img_id_to_pub.keys())
        status_by_img_id = {
            row["image_id"]: row["status"]
            for row in ItemEmbedding.objects.filter(
                model_version=model_version, image_id__in=bounded_db_image_ids
            ).values("image_id", "status")
        }
    else:
        img_id_to_pub = {}
        bounded_db_image_ids = []
        status_by_img_id = {}
    db_retrieval_ms = (time.perf_counter() - t_db_start) * 1000.0

    t_chk_start = time.perf_counter()
    fresh_res = get_fresh_ready_embeddings(
        model_version,
        image_ids=bounded_db_image_ids,
        verify_checksums=True,
    )
    checksum_validation_ms = (time.perf_counter() - t_chk_start) * 1000.0

    matched_embeddings: list[ItemEmbedding] = []
    snapshot_mismatch_count = 0
    for emb in fresh_res.valid_embeddings:
        img_pub_id = img_id_to_pub.get(emb.image_id)
        if img_pub_id is None or img_pub_id not in preview_meta_by_img_pub_id:
            snapshot_mismatch_count += 1
            continue
        snap_cand, snap_token = preview_meta_by_img_pub_id[img_pub_id]
        if emb.publication_revision != snap_cand.publication_revision or emb.preview_token != snap_token:
            snapshot_mismatch_count += 1
            continue
        matched_embeddings.append(emb)

    missing_emb_count = sum(1 for img_id in bounded_db_image_ids if img_id not in status_by_img_id)
    failed_emb_count = sum(1 for st in status_by_img_id.values() if st == ItemEmbedding.Status.FAILED)
    stale_emb_count = (
        sum(1 for st in status_by_img_id.values() if st == ItemEmbedding.Status.STALE)
        + snapshot_mismatch_count
    )

    if not matched_embeddings:
        raw_bytes = b""
        total_ms = (time.perf_counter() - t_total_start) * 1000.0
        return ImageImageSearchResult(
            status="no_image_signals",
            recipe_code=model_version.code,
            model_name=model_version.model_name,
            model_revision=model_version.model_revision,
            artifact_digest=model_version.artifact_digest,
            preprocessing_version=model_version.preprocessing_version,
            image_preprocessing_version=IMAGE_PREPROCESSING_VERSION,
            effective_filters=snapshot.effective_filters,
            ranked=(),
            candidate_count=len(snapshot.candidates),
            scored_item_count=0,
            diagnostics=ImageImageDiagnostics(
                candidate_count=len(snapshot.candidates),
                candidates_with_ready_embeddings=0,
                candidates_without_preview_count=no_preview_count,
                photo_exception_candidate_count=photo_exception_count,
                ready_embedding_count=0,
                missing_embedding_count=missing_emb_count,
                failed_embedding_count=failed_emb_count,
                stale_embedding_count=stale_emb_count,
                stale_checksum_count=len(fresh_res.stale_checksum_image_ids),
                missing_derivative_count=len(fresh_res.missing_derivative_image_ids),
                invalid_vector_count=len(fresh_res.invalid_vector_image_ids),
                excluded_during_revalidation_count=0,
                exact_copy_match_count=0,
                query_image_format=query_meta.image_format,
                query_original_dimensions=(query_meta.original_width, query_meta.original_height),
                query_oriented_dimensions=(query_meta.oriented_width, query_meta.oriented_height),
                query_had_exif_stripped=query_meta.had_exif_or_metadata,
                query_had_alpha_flattened=query_meta.had_alpha,
            ),
            timings=ImageImageTimings(
                candidate_filter_ms=candidate_filter_ms,
                input_validation_ms=input_validation_ms,
                image_preprocessing_ms=0.0,
                query_encoding_ms=0.0,
                db_retrieval_ms=db_retrieval_ms,
                checksum_validation_ms=checksum_validation_ms,
                similarity_scoring_ms=0.0,
                aggregation_ms=0.0,
                revalidation_ms=0.0,
                cleanup_ms=0.0,
                total_ms=total_ms,
                db_queries=max(0, _query_count_snapshot() - q_start),
            ),
            notices=snapshot.notices,
        )

    # Step 6: Ephemeral temporary query file lifecycle + off-lock CPU vision encoding.
    cleanup_ms = 0.0
    t_exit_start = None
    encoded_query: EncodedImageEmbedding | None = None
    cleanup_errors: list[str] = []
    try:
        try:
            with ephemeral_query_image_file(
                raw_bytes,
                temp_root=temp_root,
                cleanup_diagnostics=cleanup_errors,
            ) as tmp_path:
                raw_bytes = b""
                if image_encode_fn is not None:
                    encoded_query = image_encode_fn(tmp_path)
                else:
                    encoder = get_shared_encoder(
                        recipe=active_recipe,
                        num_threads=min(DEFAULT_MAX_THREADS, max(1, int(num_threads))),
                    )
                    encoded_query = encoder.encode_image(tmp_path, allowed_root=tmp_path.parent)
                t_exit_start = time.perf_counter()
        except ImagePreprocessingError as exc:
            raise InvalidQueryImageError(exc.failure_code, str(exc)) from exc
        finally:
            raw_bytes = b""
            if t_exit_start is not None:
                cleanup_ms = (time.perf_counter() - t_exit_start) * 1000.0

        assert encoded_query is not None
        image_preprocessing_ms = float(encoded_query.preprocessing_ms)
        query_encoding_ms = float(encoded_query.encoding_ms)

        if encoded_query.metadata.preprocessing_version != IMAGE_PREPROCESSING_VERSION:
            raise ModelRecipeError(
                f"Image preprocessing version mismatch: {encoded_query.metadata.preprocessing_version!r} "
                f"!= {IMAGE_PREPROCESSING_VERSION!r}."
            )
        assert_recipes_compatible(
            model_version,
            RecipeIdentity(
                code=encoded_query.recipe_code,
                model_name=encoded_query.model_name,
                model_revision=encoded_query.model_revision,
                dimensions=int(len(encoded_query.vector)),
                numeric_dtype=model_version.numeric_dtype,
                normalization=model_version.normalization,
            ),
        )
        q_vec = validate_unit_vector(
            encoded_query.vector,
            expected_dimensions=model_version.dimensions,
            name="query_image_vector",
        )

        # Step 7: Vectorized cosine similarity (dot(Q, G) over unit vectors).
        t_score_start = time.perf_counter()
        gallery_mat = vectors_as_float32(matched_embeddings, expected_model_version=model_version)
        sim_scores = cosine_similarity_vector_vs_matrix(
            q_vec,
            gallery_mat,
            expected_dimensions=model_version.dimensions,
        )
        similarity_scoring_ms = (time.perf_counter() - t_score_start) * 1000.0

        # Step 8: Group photo-level scores by physical FoundItem.
        t_agg_start = time.perf_counter()
        per_item_photos: dict[UUID, list[tuple[ItemEmbedding, UUID, float]]] = {}
        for idx, emb in enumerate(matched_embeddings):
            img_pub_id = img_id_to_pub[emb.image_id]
            snap_cand, _ = preview_meta_by_img_pub_id[img_pub_id]
            per_item_photos.setdefault(snap_cand.item_public_id, []).append(
                (emb, img_pub_id, float(sim_scores[idx]))
            )
        aggregation_ms = (time.perf_counter() - t_agg_start) * 1000.0

        # Step 9: Final authorization, scope, revision, token, and per-photo checksum revalidation.
        t_reval_start = time.perf_counter()
        revalidated = revalidate_candidates(actor, snapshot)
        valid_revalidated_by_id = {c.item_public_id: c for c in revalidated.candidates}

        results: list[ImageImageCandidateScore] = []
        excluded_reval = 0
        exact_copy_count = 0
        for item_pub_id, photo_entries in per_item_photos.items():
            rev_cand = valid_revalidated_by_id.get(item_pub_id)
            if rev_cand is None:
                excluded_reval += 1
                continue

            photo_entries_sorted = sorted(photo_entries, key=lambda x: (-x[2], str(x[1])))
            verified_entries = [
                entry for entry in photo_entries_sorted if verify_ready_embedding_source(entry[0])[0]
            ]
            if not verified_entries:
                excluded_reval += 1
                continue

            best_emb, best_img_pub_id, _ = verified_entries[0]
            agg_score = _aggregate_photo_scores(
                [(p[1], p[2]) for p in verified_entries],
                mode=image_aggregation,
            )
            has_exact_copy = any(p[0].input_digest == query_meta.input_digest for p in verified_entries)
            if has_exact_copy:
                exact_copy_count += 1

            results.append(
                ImageImageCandidateScore(
                    item_public_id=item_pub_id,
                    score=agg_score,
                    signal_available=True,
                    recipe_code=model_version.code,
                    model_name=model_version.model_name,
                    model_revision=model_version.model_revision,
                    publication_revision=rev_cand.publication_revision,
                    winning_image_public_id=best_img_pub_id,
                    winning_preview_token=best_emb.preview_token,
                    winning_input_digest=best_emb.input_digest,
                    matched_image_count=len(verified_entries),
                    exact_copy_detected=has_exact_copy,
                )
            )

        # Deterministic sorting: descending score -> item UUID -> winning image UUID.
        results.sort(key=lambda r: (-r.score, str(r.item_public_id), str(r.winning_image_public_id)))
        if top_k is not None:
            results = results[:top_k]
        revalidation_ms = (time.perf_counter() - t_reval_start) * 1000.0
    finally:
        # Release ephemeral query/gallery vector references before exit.
        encoded_query = None
        q_vec = None
        gallery_mat = None
        sim_scores = None
        raw_bytes = b""

    total_ms = (time.perf_counter() - t_total_start) * 1000.0
    final_status = "ok" if results else "no_image_signals"
    return ImageImageSearchResult(
        status=final_status,
        recipe_code=model_version.code,
        model_name=model_version.model_name,
        model_revision=model_version.model_revision,
        artifact_digest=model_version.artifact_digest,
        preprocessing_version=model_version.preprocessing_version,
        image_preprocessing_version=IMAGE_PREPROCESSING_VERSION,
        effective_filters=revalidated.effective_filters,
        ranked=tuple(results),
        candidate_count=len(snapshot.candidates),
        scored_item_count=len(results),
        diagnostics=ImageImageDiagnostics(
            candidate_count=len(snapshot.candidates),
            candidates_with_ready_embeddings=len(per_item_photos),
            candidates_without_preview_count=no_preview_count,
            photo_exception_candidate_count=photo_exception_count,
            ready_embedding_count=len(matched_embeddings),
            missing_embedding_count=missing_emb_count,
            failed_embedding_count=failed_emb_count,
            stale_embedding_count=stale_emb_count,
            stale_checksum_count=len(fresh_res.stale_checksum_image_ids),
            missing_derivative_count=len(fresh_res.missing_derivative_image_ids),
            invalid_vector_count=len(fresh_res.invalid_vector_image_ids),
            excluded_during_revalidation_count=excluded_reval,
            exact_copy_match_count=exact_copy_count,
            query_image_format=query_meta.image_format,
            query_original_dimensions=(query_meta.original_width, query_meta.original_height),
            query_oriented_dimensions=(query_meta.oriented_width, query_meta.oriented_height),
            query_had_exif_stripped=query_meta.had_exif_or_metadata,
            query_had_alpha_flattened=query_meta.had_alpha,
            cleanup_error_codes=tuple(dict.fromkeys(cleanup_errors)),
            temp_cleanup_verified=not bool(cleanup_errors),
        ),
        timings=ImageImageTimings(
            candidate_filter_ms=candidate_filter_ms,
            input_validation_ms=input_validation_ms,
            image_preprocessing_ms=image_preprocessing_ms,
            query_encoding_ms=query_encoding_ms,
            db_retrieval_ms=db_retrieval_ms,
            checksum_validation_ms=checksum_validation_ms,
            similarity_scoring_ms=similarity_scoring_ms,
            aggregation_ms=aggregation_ms,
            revalidation_ms=revalidation_ms,
            cleanup_ms=cleanup_ms,
            total_ms=total_ms,
            db_queries=max(0, _query_count_snapshot() - q_start),
        ),
        notices=revalidated.notices,
    )
