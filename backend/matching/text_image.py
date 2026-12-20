"""Authorization-safe multilingual text-to-image retrieval service (Phase 4.11).

Coordinates:
  1. Actor & scope selection via `candidates.select_candidates()`
  2. Multilingual normalization & bounded variants via `text_preprocessing.preprocess_text()`
  3. Registered recipe verification (`EmbeddingModelVersion` <-> frozen `ModelRecipe`)
  4. Lock-free CPU text encoding via Phase 4.9 `DualEncoder`
  5. Bounded PostgreSQL `ItemEmbedding` retrieval with live derivative checksum checks
  6. Vectorized cosine similarity (`similarity.py`), max-variant & item-level aggregation
  7. Final `candidates.revalidate_candidates()` + winning-source recheck before return
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable, Sequence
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
    canonical_artifact_manifest_and_digest,
    compose_preprocessing_version,
    get_fresh_ready_embeddings,
    vectors_as_float32,
    verify_ready_embedding_source,
)
from matching.encoders import (
    DEFAULT_MAX_THREADS,
    EncodedTextEmbeddings,
    ModelRecipe,
    ModelRecipeError,
    get_shared_encoder,
)
from matching.models import EmbeddingModelVersion, ItemEmbedding
from matching.similarity import (
    RecipeCompatibilityError,
    RecipeIdentity,
    assert_recipes_compatible,
    cosine_similarity_matrix,
    pool_query_variant_scores,
)
from matching.text_preprocessing import PREPROCESSING_VERSION as TEXT_PREPROCESSING_VERSION
from matching.text_preprocessing import PreprocessingError, preprocess_text

TEXT_IMAGE_VERSION = "4.11.0"
DEFAULT_RECIPE_CODE = "clip-vit-b32-laion2b-fp32"
SUPPORTED_IMAGE_AGGREGATIONS = ("max", "mean", "top2_mean")


class InvalidTextImageQueryError(ValueError):
    """Raised when the search query fails preprocessing validation."""


@dataclass(frozen=True)
class CandidateSignalDiagnostics:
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
    truncated_variants: tuple[bool, ...]


@dataclass(frozen=True)
class TextImageTimings:
    candidate_filter_ms: float
    preprocessing_ms: float
    text_encoding_ms: float
    db_retrieval_ms: float
    checksum_validation_ms: float
    similarity_scoring_ms: float
    aggregation_ms: float
    revalidation_ms: float
    total_ms: float
    db_queries: int


@dataclass(frozen=True)
class TextImageCandidateScore:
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
    winning_variant_index: int
    winning_variant_label: str
    matched_image_count: int


@dataclass(frozen=True)
class TextImageSearchResult:
    status: str  # ok | empty_candidates | no_image_signals
    recipe_code: str
    model_name: str
    model_revision: str
    artifact_digest: str
    preprocessing_version: str
    text_preprocessing_version: str
    effective_filters: EffectiveFilters
    ranked: tuple[TextImageCandidateScore, ...]
    candidate_count: int
    scored_item_count: int
    diagnostics: CandidateSignalDiagnostics
    timings: TextImageTimings
    notices: tuple[str, ...] = ()


def build_query_variants(query: str, *, use_alternatives: bool = True) -> tuple[str, ...]:
    """Validate and produce deduplicated bounded variants (<= 3) preserving original NFC text."""
    try:
        prep = preprocess_text(query)
    except (PreprocessingError, TypeError) as exc:
        raise InvalidTextImageQueryError(str(exc)) from exc

    raw_candidates = (prep.normalized_text, *prep.alternatives) if use_alternatives else (prep.normalized_text,)
    variants: list[str] = []
    for cand in raw_candidates:
        cleaned = cand.strip()
        if cleaned and cleaned not in variants:
            variants.append(cleaned)
        if len(variants) >= 3:
            break
    if not variants:
        raise InvalidTextImageQueryError("Query produced no usable text variants.")
    return tuple(variants)


def verify_model_version_compatible(
    model_version: EmbeddingModelVersion,
    recipe: ModelRecipe,
) -> RecipeIdentity:
    """Ensure DB `EmbeddingModelVersion` exactly matches active `ModelRecipe` contract."""
    _, expected_manifest_digest = canonical_artifact_manifest_and_digest(recipe)
    expected_prep_version = compose_preprocessing_version(recipe)
    expected_identity = RecipeIdentity(
        code=recipe.code,
        model_name=recipe.model_name,
        model_revision=recipe.model_revision,
        dimensions=int(recipe.embedding_dimension),
        numeric_dtype=recipe.numeric_dtype,
        normalization=recipe.normalization,
        artifact_digest=expected_manifest_digest,
        preprocessing_version=expected_prep_version,
    )
    return assert_recipes_compatible(model_version, expected_identity)


def _aggregate_photo_scores(
    photo_scores: Sequence[tuple[UUID, float]],
    *,
    mode: str,
) -> float:
    if mode not in SUPPORTED_IMAGE_AGGREGATIONS:
        raise ValueError(f"Unsupported image aggregation mode: {mode}")
    ordered_desc = sorted((float(s) for _, s in photo_scores), reverse=True)
    if mode == "max":
        return ordered_desc[0]
    if mode == "mean":
        return float(sum(ordered_desc) / len(ordered_desc))
    top_two = ordered_desc[:2]
    return float(sum(top_two) / len(top_two))


def _query_count_snapshot() -> int:
    from django.db import connection

    return len(connection.queries) if connection.queries_logged else 0


def search_text_to_image(
    actor,
    query: str,
    filters: CandidateFilter | EffectiveFilters,
    *,
    report_id: UUID | str | None = None,
    recipe_code: str = DEFAULT_RECIPE_CODE,
    recipe: ModelRecipe | None = None,
    use_alternatives: bool = True,
    image_aggregation: str = "max",
    verify_checksums: bool = True,
    num_threads: int = DEFAULT_MAX_THREADS,
    text_encode_fn: Callable[[str, bool], EncodedTextEmbeddings] | None = None,
    top_k: int | None = None,
) -> TextImageSearchResult:
    """Execute authorization-safe multilingual text-to-image retrieval over PostgreSQL embeddings."""
    if image_aggregation not in SUPPORTED_IMAGE_AGGREGATIONS:
        raise ValueError(f"Unsupported image_aggregation mode: {image_aggregation}")
    if top_k is not None and top_k < 0:
        raise ValueError("top_k cannot be negative.")

    t_total_start = time.perf_counter()
    q_start = _query_count_snapshot()

    # Step 1: Authorize actor and select eligible candidates BEFORE touching ML encoder or embeddings.
    t_cand_start = time.perf_counter()
    snapshot: CandidateSnapshot = select_candidates(actor, filters, report_id=report_id)
    candidate_filter_ms = (time.perf_counter() - t_cand_start) * 1000.0

    # Step 2: Validate & preprocess query text safely before model load.
    t_prep_start = time.perf_counter()
    variants = build_query_variants(query, use_alternatives=use_alternatives)
    preprocessing_ms = (time.perf_counter() - t_prep_start) * 1000.0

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

    # Step 3: Short-circuit empty authorized candidate scope cleanly without model loading.
    if not snapshot.candidates:
        total_ms = (time.perf_counter() - t_total_start) * 1000.0
        return TextImageSearchResult(
            status="empty_candidates",
            recipe_code=model_version.code,
            model_name=model_version.model_name,
            model_revision=model_version.model_revision,
            artifact_digest=model_version.artifact_digest,
            preprocessing_version=model_version.preprocessing_version,
            text_preprocessing_version=TEXT_PREPROCESSING_VERSION,
            effective_filters=snapshot.effective_filters,
            ranked=(),
            candidate_count=0,
            scored_item_count=0,
            diagnostics=CandidateSignalDiagnostics(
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
                truncated_variants=(),
            ),
            timings=TextImageTimings(
                candidate_filter_ms=candidate_filter_ms,
                preprocessing_ms=preprocessing_ms,
                text_encoding_ms=0.0,
                db_retrieval_ms=0.0,
                checksum_validation_ms=0.0,
                similarity_scoring_ms=0.0,
                aggregation_ms=0.0,
                revalidation_ms=0.0,
                total_ms=total_ms,
                db_queries=max(0, _query_count_snapshot() - q_start),
            ),
            notices=snapshot.notices,
        )

    # Step 4: Map candidate previews strictly from the authorized snapshot (never global lookup).
    candidate_by_id: dict[UUID, CandidateItem] = {c.item_public_id: c for c in snapshot.candidates}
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

    # Step 5: Retrieve bounded PG embeddings and enforce derivative checksum freshness.
    t_db_start = time.perf_counter()
    if preview_public_ids:
        img_rows = list(
            ItemImage.objects.filter(public_id__in=preview_public_ids).values("id", "public_id")
        )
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
        verify_checksums=verify_checksums,
    )
    checksum_validation_ms = (time.perf_counter() - t_chk_start) * 1000.0

    # Ensure embedding rows exactly match snapshot preview_token & publication_revision.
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
        total_ms = (time.perf_counter() - t_total_start) * 1000.0
        return TextImageSearchResult(
            status="no_image_signals",
            recipe_code=model_version.code,
            model_name=model_version.model_name,
            model_revision=model_version.model_revision,
            artifact_digest=model_version.artifact_digest,
            preprocessing_version=model_version.preprocessing_version,
            text_preprocessing_version=TEXT_PREPROCESSING_VERSION,
            effective_filters=snapshot.effective_filters,
            ranked=(),
            candidate_count=len(snapshot.candidates),
            scored_item_count=0,
            diagnostics=CandidateSignalDiagnostics(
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
                truncated_variants=(),
            ),
            timings=TextImageTimings(
                candidate_filter_ms=candidate_filter_ms,
                preprocessing_ms=preprocessing_ms,
                text_encoding_ms=0.0,
                db_retrieval_ms=db_retrieval_ms,
                checksum_validation_ms=checksum_validation_ms,
                similarity_scoring_ms=0.0,
                aggregation_ms=0.0,
                revalidation_ms=0.0,
                total_ms=total_ms,
                db_queries=max(0, _query_count_snapshot() - q_start),
            ),
            notices=snapshot.notices,
        )

    # Step 6: Encode query variants outside any database lock using shared lazy encoder.
    t_enc_start = time.perf_counter()
    if text_encode_fn is not None:
        encoded_text = text_encode_fn(query, use_alternatives)
    else:
        encoder = get_shared_encoder(recipe=active_recipe, num_threads=min(DEFAULT_MAX_THREADS, max(1, int(num_threads))))
        encoded_text = encoder.encode_text(query, use_alternatives=use_alternatives)
    if encoded_text.text_preprocessing_version != TEXT_PREPROCESSING_VERSION:
        raise ModelRecipeError(
            f"Text preprocessing version mismatch: {encoded_text.text_preprocessing_version!r} != {TEXT_PREPROCESSING_VERSION!r}."
        )
    assert_recipes_compatible(model_version, RecipeIdentity(
        code=encoded_text.recipe_code,
        model_name=encoded_text.model_name,
        model_revision=encoded_text.model_revision,
        dimensions=int(encoded_text.variant_vectors.shape[1]),
        numeric_dtype=model_version.numeric_dtype,
        normalization=model_version.normalization,
    ))
    text_encoding_ms = (time.perf_counter() - t_enc_start) * 1000.0
    variant_labels = encoded_text.encoded_variants or variants[: encoded_text.variant_vectors.shape[0]]

    # Step 7: Vectorized cosine similarity & query-variant max pooling.
    t_score_start = time.perf_counter()
    gallery_mat = vectors_as_float32(matched_embeddings, expected_model_version=model_version)
    sim_matrix = cosine_similarity_matrix(
        encoded_text.variant_vectors,
        gallery_mat,
        expected_dimensions=model_version.dimensions,
    )
    pooled_scores, winning_variant_idxs, winning_variant_strs = pool_query_variant_scores(
        sim_matrix, variant_labels=variant_labels
    )
    similarity_scoring_ms = (time.perf_counter() - t_score_start) * 1000.0

    # Step 8: Aggregate photo-level scores per distinct physical FoundItem.
    t_agg_start = time.perf_counter()
    per_item_photos: dict[UUID, list[tuple[ItemEmbedding, UUID, float, int, str]]] = {}
    for idx, emb in enumerate(matched_embeddings):
        img_pub_id = img_id_to_pub[emb.image_id]
        snap_cand, _ = preview_meta_by_img_pub_id[img_pub_id]
        per_item_photos.setdefault(snap_cand.item_public_id, []).append(
            (emb, img_pub_id, float(pooled_scores[idx]), winning_variant_idxs[idx], winning_variant_strs[idx])
        )
    aggregation_ms = (time.perf_counter() - t_agg_start) * 1000.0

    # Step 9: Final authorization, scope, revision, token, and winning-checksum revalidation.
    t_reval_start = time.perf_counter()
    revalidated = revalidate_candidates(actor, snapshot)
    valid_revalidated_by_id = {c.item_public_id: c for c in revalidated.candidates}

    results: list[TextImageCandidateScore] = []
    excluded_reval = 0
    for item_pub_id, photo_entries in per_item_photos.items():
        rev_cand = valid_revalidated_by_id.get(item_pub_id)
        if rev_cand is None:
            excluded_reval += 1
            continue

        # Sort photos deterministically: descending score, then ascending image UUID.
        photo_entries_sorted = sorted(photo_entries, key=lambda x: (-x[2], str(x[1])))
        if verify_checksums:
            verified_entries = [
                entry for entry in photo_entries_sorted if verify_ready_embedding_source(entry[0])[0]
            ]
        else:
            verified_entries = photo_entries_sorted
        if not verified_entries:
            excluded_reval += 1
            continue

        best_emb, best_img_pub_id, _, best_var_idx, best_var_label = verified_entries[0]
        agg_score = _aggregate_photo_scores(
            [(p[1], p[2]) for p in verified_entries],
            mode=image_aggregation,
        )
        results.append(
            TextImageCandidateScore(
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
                winning_variant_index=best_var_idx,
                winning_variant_label=best_var_label,
                matched_image_count=len(verified_entries),
            )
        )

    # Deterministic final ranking: descending score -> item UUID -> winning image UUID.
    results.sort(key=lambda r: (-r.score, str(r.item_public_id), str(r.winning_image_public_id)))
    if top_k is not None:
        results = results[:top_k]
    revalidation_ms = (time.perf_counter() - t_reval_start) * 1000.0
    total_ms = (time.perf_counter() - t_total_start) * 1000.0

    final_status = "ok" if results else "no_image_signals"
    return TextImageSearchResult(
        status=final_status,
        recipe_code=model_version.code,
        model_name=model_version.model_name,
        model_revision=model_version.model_revision,
        artifact_digest=model_version.artifact_digest,
        preprocessing_version=model_version.preprocessing_version,
        text_preprocessing_version=TEXT_PREPROCESSING_VERSION,
        effective_filters=revalidated.effective_filters,
        ranked=tuple(results),
        candidate_count=len(snapshot.candidates),
        scored_item_count=len(results),
        diagnostics=CandidateSignalDiagnostics(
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
            truncated_variants=tuple(bool(x) for x in getattr(encoded_text, "was_truncated", ())),
        ),
        timings=TextImageTimings(
            candidate_filter_ms=candidate_filter_ms,
            preprocessing_ms=preprocessing_ms,
            text_encoding_ms=text_encoding_ms,
            db_retrieval_ms=db_retrieval_ms,
            checksum_validation_ms=checksum_validation_ms,
            similarity_scoring_ms=similarity_scoring_ms,
            aggregation_ms=aggregation_ms,
            revalidation_ms=revalidation_ms,
            total_ms=total_ms,
            db_queries=max(0, _query_count_snapshot() - q_start),
        ),
        notices=revalidated.notices,
    )
