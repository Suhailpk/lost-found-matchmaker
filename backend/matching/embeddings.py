"""Transactional PostgreSQL embedding persistence and lifecycle services (Phase 4.10).

Enforces snapshot -> lock-free CPU inference -> locked revalidation commit so CPU
model execution never holds database row locks, stale/withdrawn records never pass
as ready, and failed/interrupted jobs recover safely under bounded retries.

Core validation logic uses only Python standard library (`math`, `hashlib`, `json`,
`struct`) so Django startup and `.venv` operations require no NumPy/PyTorch imports.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import struct
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable, Sequence

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from inventory.image_access import public_images
from inventory.models import FoundItem, ItemImage
from matching.encoders import (
    ENCODERS_VERSION,
    ArtifactVerificationError,
    EmbeddingValidationError,
    EncoderUnavailableError,
    MissingMLDependencyError,
    ModelRecipe,
    ModelRecipeError,
    get_shared_encoder,
)
from matching.image_preprocessing import (
    IMAGE_PREPROCESSING_VERSION,
    MAX_IMAGE_BYTES,
    ImagePreprocessingError,
    compute_bytes_sha256,
    read_bounded_stream,
)
from matching.models import EmbeddingModelVersion, ItemEmbedding
from matching.text_preprocessing import PREPROCESSING_VERSION as TEXT_PREPROCESSING_VERSION
from organizations.authorization import lock_organization_for_child_write

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
UNIT_NORM_TOLERANCE = 1e-5
ZERO_NORM_EPSILON = 1e-12
MAX_RETRY_ATTEMPTS = 5
RETRY_BACKOFF_SECONDS = (60, 300, 900, 3600)
STALE_PENDING_TIMEOUT = timedelta(minutes=15)
MISSING_INPUT_DIGEST = "0" * 64

ALLOWED_FAILURE_CODES = frozenset({
    "missing_derivative",
    "corrupt_image",
    "model_unavailable",
    "corrupt_model_artifact",
    "missing_ml_dependency",
    "invalid_dimensions",
    "nonfinite_vector",
    "invalid_norm",
    "inference_failed",
    "stale_publication",
    "stale_preview_token",
    "stale_digest",
    "interrupted_pending",
})


def compose_preprocessing_version(recipe: ModelRecipe) -> str:
    return (
        f"img:{IMAGE_PREPROCESSING_VERSION}"
        f"|enc:{ENCODERS_VERSION}"
        f"|txt:{TEXT_PREPROCESSING_VERSION}"
        f"|rec:{recipe.recipe_version}"
    )


def canonical_artifact_manifest_and_digest(recipe: ModelRecipe) -> tuple[dict[str, Any], str]:
    """Build sanitized recipe manifest (no paths/weights/secrets) and its canonical SHA-256."""
    manifest = {
        "recipe_version": recipe.recipe_version,
        "code": recipe.code,
        "model_name": recipe.model_name,
        "model_revision": recipe.model_revision,
        "image_encoder_id": recipe.image_encoder_id,
        "text_encoder_id": recipe.text_encoder_id,
        "artifact_sha256": dict(sorted(recipe.artifact_sha256.items())),
        "embedding_dimension": int(recipe.embedding_dimension),
        "image_resolution": int(recipe.image_resolution),
        "normalization_mean": [float(x) for x in recipe.normalization_mean],
        "normalization_std": [float(x) for x in recipe.normalization_std],
        "max_token_length": int(recipe.max_token_length),
        "numeric_dtype": recipe.numeric_dtype,
        "normalization": recipe.normalization,
        "license": recipe.license_name,
        "preprocessing_version": compose_preprocessing_version(recipe),
    }
    encoded = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return manifest, hashlib.sha256(encoded).hexdigest()


def validate_sha256_hex(value: str, label: str = "digest") -> str:
    if not isinstance(value, str) or not SHA256_RE.match(value):
        raise EmbeddingValidationError(f"{label} must be a 64-character lowercase SHA-256 hex string.")
    return value


def validate_embedding_vector_values(
    values: Sequence[float] | Any,
    *,
    expected_dimensions: int,
    norm_tolerance: float = UNIT_NORM_TOLERANCE,
    zero_norm_epsilon: float = ZERO_NORM_EPSILON,
) -> list[float]:
    """Validate 1-D finite FP32-precision L2 unit vector using stdlib only (no NumPy required)."""
    if expected_dimensions <= 0:
        raise EmbeddingValidationError("Expected embedding dimension must be positive.")
    try:
        seq = values.tolist() if hasattr(values, "tolist") else list(values)
    except TypeError as exc:
        raise EmbeddingValidationError("Embedding vector must be an iterable sequence.") from exc

    if len(seq) != expected_dimensions:
        raise EmbeddingValidationError(
            f"Expected {expected_dimensions} dimensions, received {len(seq)}."
        )

    cleaned: list[float] = []
    sq_sum = 0.0
    for item in seq:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise EmbeddingValidationError("Embedding vector components must be real numeric values.")
        val = float(item)
        if not math.isfinite(val):
            raise EmbeddingValidationError("Embedding vector contains NaN or Infinity.")
        # Normalize IEEE-754 representation to FP32 fidelity so PG doubles match runtime dtype.
        fp32_val = struct.unpack("!f", struct.pack("!f", val))[0]
        cleaned.append(fp32_val)
        sq_sum += fp32_val * fp32_val

    norm = math.sqrt(sq_sum)
    if not math.isfinite(norm) or norm <= zero_norm_epsilon:
        raise EmbeddingValidationError("Embedding vector norm is zero or near-zero.")
    if abs(norm - 1.0) > norm_tolerance:
        raise EmbeddingValidationError(f"Embedding L2 norm {norm:.7f} outside tolerance {norm_tolerance}.")
    return cleaned


def validate_embeddings_compatible(
    embeddings: Sequence[ItemEmbedding],
    *,
    expected_model_version: EmbeddingModelVersion | None = None,
) -> list[list[float]]:
    """Validate same-recipe homogeneity and FP32 unit vectors using pure Python stdlib."""
    if not embeddings:
        return []
    ref_mv = expected_model_version or embeddings[0].model_version
    rows: list[list[float]] = []
    for row in embeddings:
        if row.model_version_id != ref_mv.pk:
            raise ModelRecipeError(
                f"Incompatible model_version_id {row.model_version_id} mixed with {ref_mv.pk}."
            )
        rows.append(validate_embedding_vector_values(row.vector, expected_dimensions=ref_mv.dimensions))
    return rows


def _validate_vectors_numpy_batch(
    rows: Sequence[ItemEmbedding],
    *,
    expected_model_version: EmbeddingModelVersion,
):
    """Validate `(N, D)` finite FP32 unit vectors using NumPy when available, or return None."""
    try:
        import numpy as np
    except ImportError:
        return None
    if not rows:
        return np.zeros((0, expected_model_version.dimensions), dtype=np.float32)

    dims = int(expected_model_version.dimensions)
    if dims <= 0:
        raise EmbeddingValidationError("Expected embedding dimension must be positive.")

    raw_vecs = []
    for row in rows:
        if row.model_version_id != expected_model_version.pk:
            raise ModelRecipeError(
                f"Incompatible model_version_id {row.model_version_id} mixed with {expected_model_version.pk}."
            )
        vec = row.vector
        if not isinstance(vec, (list, tuple)) or len(vec) != dims:
            return None
        raw_vecs.append(vec)

    arr = np.asarray(raw_vecs)
    if arr.shape != (len(rows), dims) or arr.dtype.kind != "f":
        return None
    arr32 = arr.astype(np.float32, copy=False)
    if not np.all(np.isfinite(arr32)):
        return None
    norms = np.linalg.norm(arr32.astype(np.float64), axis=1)
    if not np.all(np.isfinite(norms)) or not np.all(norms > ZERO_NORM_EPSILON):
        return None
    if not np.all(np.abs(norms - 1.0) <= UNIT_NORM_TOLERANCE):
        return None
    return arr32


def vectors_as_float32(
    embeddings: Sequence[ItemEmbedding],
    *,
    expected_model_version: EmbeddingModelVersion | None = None,
    already_validated: bool = False,
):
    """Convert validated PostgreSQL FloatField arrays back into a compact `(N, D)` float32 array."""
    import numpy as np

    if not embeddings:
        dims = expected_model_version.dimensions if expected_model_version is not None else 0
        return np.zeros((0, dims), dtype=np.float32)

    ref_mv = expected_model_version or embeddings[0].model_version
    if already_validated:
        for row in embeddings:
            if row.model_version_id != ref_mv.pk:
                raise ModelRecipeError(
                    f"Incompatible model_version_id {row.model_version_id} mixed with {ref_mv.pk}."
                )
        return np.asarray([row.vector for row in embeddings], dtype=np.float32)

    fast_arr = _validate_vectors_numpy_batch(embeddings, expected_model_version=ref_mv)
    if fast_arr is not None:
        return fast_arr

    rows = validate_embeddings_compatible(embeddings, expected_model_version=ref_mv)
    return np.asarray(rows, dtype=np.float32)


def sanitize_failure_code(code: str) -> str:
    if code in ALLOWED_FAILURE_CODES:
        return code
    return "inference_failed"


def _compute_retry_after(attempts: int, now):
    if attempts >= MAX_RETRY_ATTEMPTS:
        return None
    idx = min(max(0, attempts - 1), len(RETRY_BACKOFF_SECONDS) - 1)
    return now + timedelta(seconds=RETRY_BACKOFF_SECONDS[idx])


def _read_derivative_bytes(image: ItemImage) -> tuple[bytes, str]:
    if not image.public_derivative:
        raise ImagePreprocessingError("missing_derivative", "Sanitized derivative key is empty.")
    try:
        if not image.public_derivative.storage.exists(image.public_derivative.name):
            raise ImagePreprocessingError("missing_derivative", "Sanitized derivative file not found.")
        with image.public_derivative.open("rb") as fh:
            data = read_bounded_stream(fh)
    except ImagePreprocessingError:
        raise
    except (FileNotFoundError, OSError) as exc:
        raise ImagePreprocessingError("missing_derivative", "Sanitized derivative could not be read.") from exc
    return data, compute_bytes_sha256(data)


@transaction.atomic
def register_model_version(recipe: ModelRecipe | None = None) -> tuple[EmbeddingModelVersion, bool]:
    """Idempotently register an immutable EmbeddingModelVersion from a validated ModelRecipe."""
    active = recipe or ModelRecipe.from_json_file()
    manifest, manifest_digest = canonical_artifact_manifest_and_digest(active)
    prep_version = compose_preprocessing_version(active)

    existing = EmbeddingModelVersion.objects.filter(code=active.code).first()
    if existing is not None:
        mismatches = []
        if existing.model_name != active.model_name:
            mismatches.append("model_name")
        if existing.model_revision != active.model_revision:
            mismatches.append("model_revision")
        if existing.artifact_digest != manifest_digest:
            mismatches.append("artifact_digest")
        if existing.preprocessing_version != prep_version:
            mismatches.append("preprocessing_version")
        if existing.dimensions != active.embedding_dimension:
            mismatches.append("dimensions")
        if existing.numeric_dtype != active.numeric_dtype:
            mismatches.append("numeric_dtype")
        if existing.normalization != active.normalization:
            mismatches.append("normalization")
        if mismatches:
            raise ModelRecipeError(
                f"Existing recipe code {active.code!r} is immutable and differs on: {', '.join(mismatches)}."
            )
        return existing, False

    created = EmbeddingModelVersion.objects.create(
        code=active.code,
        model_name=active.model_name,
        model_revision=active.model_revision,
        artifact_digest=manifest_digest,
        artifact_manifest=manifest,
        preprocessing_version=prep_version,
        dimensions=active.embedding_dimension,
        numeric_dtype=active.numeric_dtype,
        normalization=active.normalization,
    )
    return created, True


def select_eligible_images():
    """Return currently authorized found-item sanitized images reusing Phase 3 public scope."""
    return (
        ItemImage.objects.filter(pk__in=public_images().values("pk"))
        .select_related("found_item", "found_item__publication_review")
        .order_by("id")
    )


def _verify_derivative_file_sha256(image: Any, *, max_bytes: int = MAX_IMAGE_BYTES) -> str:
    """Compute live bounded SHA-256 of an approved derivative file without copying full bytes."""
    deriv = getattr(image, "public_derivative", None)
    if not deriv or not getattr(deriv, "name", ""):
        raise ImagePreprocessingError("missing_derivative", "Sanitized derivative key is empty.")
    deriv_name = deriv.name
    storage = getattr(deriv, "storage", None) or ItemImage._meta.get_field("public_derivative").storage

    def _open_stream():
        if hasattr(storage, "path"):
            try:
                return Path(storage.path(deriv_name)).open("rb")
            except (NotImplementedError, AttributeError):
                pass
        return storage.open(deriv_name, "rb")

    try:
        with _open_stream() as fh:
            try:
                size = fh.seek(0, 2)
                fh.seek(0)
            except (OSError, ValueError):
                size = None
            if size is not None:
                if size == 0:
                    raise ImagePreprocessingError("empty_image", "Image data is empty.")
                if size > max_bytes:
                    raise ImagePreprocessingError("file_too_large", "Image exceeds the 8 MiB maximum limit.")
                return hashlib.file_digest(fh, "sha256").hexdigest()

            hasher = hashlib.sha256()
            total = 0
            while True:
                chunk = fh.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ImagePreprocessingError("file_too_large", "Image exceeds the 8 MiB maximum limit.")
                hasher.update(chunk)
            if total == 0:
                raise ImagePreprocessingError("empty_image", "Image data is empty.")
            return hasher.hexdigest()
    except ImagePreprocessingError:
        raise
    except (FileNotFoundError, OSError) as exc:
        raise ImagePreprocessingError("missing_derivative", "Sanitized derivative could not be read.") from exc


@dataclass(slots=True)
class _LightweightDerivativeField:
    name: str
    storage: Any

    def __bool__(self) -> bool:
        return bool(self.name)


@dataclass(slots=True)
class _LightweightImageRef:
    pk: int
    public_derivative: _LightweightDerivativeField


@dataclass(slots=True)
class ReadyEmbeddingRecord:
    """Lightweight retrieval projection avoiding multi-table ORM model hydration."""

    id: int
    pk: int
    image_id: int
    model_version_id: int
    status: str
    input_digest: str
    publication_revision: Any
    preview_token: Any
    vector: Any
    image: _LightweightImageRef


def verify_ready_embedding_source(embedding: Any) -> tuple[bool, str]:
    """Verify live approved derivative bytes match `embedding.input_digest`."""
    try:
        live_digest = _verify_derivative_file_sha256(embedding.image)
    except ImagePreprocessingError as exc:
        return False, sanitize_failure_code(exc.failure_code)
    if live_digest != embedding.input_digest:
        return False, "stale_digest"
    return True, "ok"


@dataclass(frozen=True)
class FreshEmbeddingsResult:
    valid_embeddings: tuple[Any, ...]
    stale_checksum_image_ids: tuple[int, ...]
    missing_derivative_image_ids: tuple[int, ...]
    invalid_vector_image_ids: tuple[int, ...]


def get_valid_ready_embeddings(model_version: EmbeddingModelVersion, *, image_ids: Sequence[int] | None = None):
    """Return SQL-filtered currently eligible, revision/token-fresh ready embeddings.

    Use `get_fresh_ready_embeddings()` when live derivative SHA-256 checksum verification
    must be enforced on the bounded candidate image set before retrieval scoring.
    """
    qs = (
        ItemEmbedding.objects.filter(
            model_version=model_version,
            status=ItemEmbedding.Status.READY,
            image_id__in=public_images().values("pk"),
            publication_revision=F("image__found_item__publication_review__revision"),
            preview_token=F("image__preview_token"),
        )
        .select_related("image", "image__found_item", "image__found_item__publication_review", "model_version")
        .defer("model_version__artifact_manifest")
    )
    if image_ids is not None:
        qs = qs.filter(image_id__in=list(image_ids))
    return qs.order_by("id")


def get_fresh_ready_embeddings(
    model_version: EmbeddingModelVersion,
    *,
    image_ids: Sequence[int] | None = None,
    verify_checksums: bool = True,
) -> FreshEmbeddingsResult:
    """Return ready embeddings after bounded live derivative SHA-256 and vector checks."""
    if image_ids is not None and not list(image_ids):
        return FreshEmbeddingsResult((), (), (), ())

    qs = ItemEmbedding.objects.filter(
        model_version=model_version,
        status=ItemEmbedding.Status.READY,
        image_id__in=public_images().values("pk"),
        publication_revision=F("image__found_item__publication_review__revision"),
        preview_token=F("image__preview_token"),
    )
    if image_ids is not None:
        qs = qs.filter(image_id__in=list(image_ids))

    raw_rows = list(
        qs.order_by("id").values_list(
            "id",
            "image_id",
            "model_version_id",
            "input_digest",
            "publication_revision",
            "preview_token",
            "vector",
            "image__public_derivative",
        )
    )
    deriv_storage = ItemImage._meta.get_field("public_derivative").storage
    rows = [
        ReadyEmbeddingRecord(
            id=eid,
            pk=eid,
            image_id=img_id,
            model_version_id=mv_id,
            status=ItemEmbedding.Status.READY,
            input_digest=digest,
            publication_revision=pub_rev,
            preview_token=prev_tok,
            vector=vec,
            image=_LightweightImageRef(
                pk=img_id,
                public_derivative=_LightweightDerivativeField(name=deriv_name or "", storage=deriv_storage),
            ),
        )
        for (eid, img_id, mv_id, digest, pub_rev, prev_tok, vec, deriv_name) in raw_rows
    ]
    valid: list[ReadyEmbeddingRecord] = []
    stale_digest_ids: list[int] = []
    missing_ids: list[int] = []
    invalid_vec_ids: list[int] = []

    try:
        batch_ok = _validate_vectors_numpy_batch(rows, expected_model_version=model_version) is not None
    except ModelRecipeError:
        batch_ok = False

    for emb in rows:
        if not batch_ok:
            if emb.model_version_id != model_version.pk:
                invalid_vec_ids.append(emb.image_id)
                continue
            try:
                validate_embedding_vector_values(emb.vector, expected_dimensions=model_version.dimensions)
            except EmbeddingValidationError:
                invalid_vec_ids.append(emb.image_id)
                continue

        if verify_checksums:
            ok, reason = verify_ready_embedding_source(emb)
            if not ok:
                if reason == "missing_derivative":
                    missing_ids.append(emb.image_id)
                else:
                    stale_digest_ids.append(emb.image_id)
                continue

        valid.append(emb)

    return FreshEmbeddingsResult(
        valid_embeddings=tuple(valid),
        stale_checksum_image_ids=tuple(stale_digest_ids),
        missing_derivative_image_ids=tuple(missing_ids),
        invalid_vector_image_ids=tuple(invalid_vec_ids),
    )


@dataclass(frozen=True)
class PendingEmbeddingJob:
    embedding_id: int
    image_id: int
    item_id: int
    organization_id: int
    model_version_id: int
    expected_dimensions: int
    input_digest: str
    publication_revision: Any
    preview_token: Any
    snapshot_attempts: int
    derivative_bytes: bytes


@dataclass(frozen=True)
class ReconciliationCounts:
    marked_stale: int
    interrupted_pending: int


@dataclass(frozen=True)
class RefreshSummary:
    dry_run: bool
    eligible_count: int
    already_ready_count: int
    encoded_ready_count: int
    failed_count: int
    skipped_backoff_or_locked_count: int
    stale_reconciled_count: int
    interrupted_recovered_count: int


def _lock_image_and_parent(image_id: int) -> tuple[FoundItem, ItemImage] | None:
    scope = (
        ItemImage.objects.filter(pk=image_id, found_item__isnull=False)
        .values_list("found_item__organization_id", "found_item_id")
        .first()
    )
    if scope is None:
        return None
    organization_id, item_id = scope
    lock_organization_for_child_write(organization_id)
    item = FoundItem.objects.select_for_update(no_key=True).get(pk=item_id, organization_id=organization_id)
    image = ItemImage.objects.select_for_update(no_key=True).filter(pk=image_id, found_item=item).first()
    if image is None:
        return None
    return item, image


@transaction.atomic
def prepare_pending_embedding(
    image_id: int,
    model_version: EmbeddingModelVersion,
    *,
    now=None,
    allow_retry: bool = False,
    recover_stale_pending: bool = False,
) -> tuple[str, PendingEmbeddingJob | None]:
    """Step 1: Lock parent + image, verify public eligibility & freshness, mark pending, release locks."""
    now = now or timezone.now()
    locked = _lock_image_and_parent(image_id)
    if locked is None:
        return "ineligible", None
    item, image = locked

    if not public_images().filter(pk=image.pk).exists():
        ItemEmbedding.objects.filter(image=image, model_version=model_version, status=ItemEmbedding.Status.READY).update(
            status=ItemEmbedding.Status.STALE, vector=None, generated_at=None, updated_at=now
        )
        return "ineligible", None

    review = item.publication_review
    existing = ItemEmbedding.objects.select_for_update(no_key=True).filter(
        image=image, model_version=model_version
    ).first()

    if existing is not None and existing.status == ItemEmbedding.Status.PENDING:
        if not recover_stale_pending and existing.updated_at > now - STALE_PENDING_TIMEOUT:
            return "locked_or_inflight", None

    try:
        raw_bytes, input_digest = _read_derivative_bytes(image)
    except ImagePreprocessingError as exc:
        code = sanitize_failure_code(exc.failure_code)
        metadata_unchanged = (
            existing is not None
            and existing.publication_revision == review.revision
            and existing.preview_token == image.preview_token
        )
        if existing is not None and existing.status == ItemEmbedding.Status.FAILED and metadata_unchanged:
            if existing.attempts >= MAX_RETRY_ATTEMPTS:
                return "max_retries_exhausted", None
            if not allow_retry and existing.retry_after is not None and existing.retry_after > now:
                return "backoff_active", None

        if (
            existing is None
            or not metadata_unchanged
            or existing.status in {ItemEmbedding.Status.READY, ItemEmbedding.Status.STALE}
        ):
            attempts = 1
        else:
            attempts = existing.attempts + 1

        if attempts > MAX_RETRY_ATTEMPTS:
            attempts = MAX_RETRY_ATTEMPTS
        retry_at = _compute_retry_after(attempts, now)
        if existing is None:
            ItemEmbedding.objects.create(
                image=image,
                model_version=model_version,
                input_digest=MISSING_INPUT_DIGEST,
                publication_revision=review.revision,
                preview_token=image.preview_token,
                vector=None,
                status=ItemEmbedding.Status.FAILED,
                generated_at=None,
                attempts=attempts,
                retry_after=retry_at,
                failure_code=code,
            )
        else:
            existing.input_digest = MISSING_INPUT_DIGEST
            existing.vector = None
            existing.generated_at = None
            existing.status = ItemEmbedding.Status.FAILED
            existing.publication_revision = review.revision
            existing.preview_token = image.preview_token
            existing.attempts = attempts
            existing.retry_after = retry_at
            existing.failure_code = code
            existing.save()
        return "failed_missing_file", None

    if existing is not None:
        source_unchanged = (
            existing.input_digest != MISSING_INPUT_DIGEST
            and existing.input_digest == input_digest
            and existing.publication_revision == review.revision
            and existing.preview_token == image.preview_token
        )
        if existing.status == ItemEmbedding.Status.READY and source_unchanged:
            return "already_ready", None

        if existing.status == ItemEmbedding.Status.FAILED and source_unchanged:
            if existing.attempts >= MAX_RETRY_ATTEMPTS:
                return "max_retries_exhausted", None
            if not allow_retry and existing.retry_after is not None and existing.retry_after > now:
                return "backoff_active", None

        if not source_unchanged or existing.status in {ItemEmbedding.Status.READY, ItemEmbedding.Status.STALE}:
            next_attempts = 1
        else:
            next_attempts = existing.attempts + 1

        existing.input_digest = input_digest
        existing.publication_revision = review.revision
        existing.preview_token = image.preview_token
        existing.vector = None
        existing.generated_at = None
        existing.status = ItemEmbedding.Status.PENDING
        existing.failure_code = ""
        existing.retry_after = None
        existing.attempts = next_attempts
        existing.save()
        emb = existing
    else:
        emb = ItemEmbedding.objects.create(
            image=image,
            model_version=model_version,
            input_digest=input_digest,
            publication_revision=review.revision,
            preview_token=image.preview_token,
            vector=None,
            status=ItemEmbedding.Status.PENDING,
            generated_at=None,
            attempts=1,
            retry_after=None,
            failure_code="",
        )

    job = PendingEmbeddingJob(
        embedding_id=emb.pk,
        image_id=image.pk,
        item_id=item.pk,
        organization_id=item.organization_id,
        model_version_id=model_version.pk,
        expected_dimensions=model_version.dimensions,
        input_digest=input_digest,
        publication_revision=review.revision,
        preview_token=image.preview_token,
        snapshot_attempts=emb.attempts,
        derivative_bytes=raw_bytes,
    )
    return "pending", job


@transaction.atomic
def commit_ready_embedding(job: PendingEmbeddingJob, raw_vector: Any, *, now=None) -> str:
    """Step 3: Re-lock parent + image + embedding and persist vector only if snapshot is still exact."""
    now = now or timezone.now()
    validated = validate_embedding_vector_values(raw_vector, expected_dimensions=job.expected_dimensions)

    locked = _lock_image_and_parent(job.image_id)
    if locked is None:
        return "stale"
    item, image = locked
    emb = ItemEmbedding.objects.select_for_update(no_key=True).filter(pk=job.embedding_id).first()
    if emb is None:
        return "stale"

    # Prevent a stale worker from overwriting newer pending/ready generations.
    if emb.status != ItemEmbedding.Status.PENDING or emb.attempts != job.snapshot_attempts:
        return "stale_superseded"

    still_public = public_images().filter(pk=image.pk).exists()
    if not still_public:
        emb.status = ItemEmbedding.Status.STALE
        emb.vector = None
        emb.generated_at = None
        emb.failure_code = "stale_publication"
        emb.save()
        return "stale"

    review = item.publication_review
    if review.revision != job.publication_revision:
        emb.status = ItemEmbedding.Status.STALE
        emb.vector = None
        emb.generated_at = None
        emb.failure_code = "stale_publication"
        emb.save()
        return "stale"

    if image.preview_token != job.preview_token:
        emb.status = ItemEmbedding.Status.STALE
        emb.vector = None
        emb.generated_at = None
        emb.failure_code = "stale_preview_token"
        emb.save()
        return "stale"

    try:
        _, live_digest = _read_derivative_bytes(image)
    except ImagePreprocessingError:
        emb.status = ItemEmbedding.Status.STALE
        emb.vector = None
        emb.generated_at = None
        emb.failure_code = "missing_derivative"
        emb.save()
        return "stale"

    if live_digest != job.input_digest:
        emb.status = ItemEmbedding.Status.STALE
        emb.vector = None
        emb.generated_at = None
        emb.failure_code = "stale_digest"
        emb.save()
        return "stale"

    emb.vector = validated
    emb.status = ItemEmbedding.Status.READY
    emb.generated_at = now
    emb.failure_code = ""
    emb.retry_after = None
    emb.save()
    return "ready"


@transaction.atomic
def record_embedding_failure(job: PendingEmbeddingJob, failure_code: str, *, now=None) -> str:
    """Record bounded sanitized failure state if this worker's pending attempt is still current."""
    now = now or timezone.now()
    locked = _lock_image_and_parent(job.image_id)
    if locked is None:
        return "stale"
    emb = ItemEmbedding.objects.select_for_update(no_key=True).filter(pk=job.embedding_id).first()
    if emb is None or emb.status != ItemEmbedding.Status.PENDING or emb.attempts != job.snapshot_attempts:
        return "stale_superseded"

    code = sanitize_failure_code(failure_code)
    emb.status = ItemEmbedding.Status.FAILED
    emb.vector = None
    emb.generated_at = None
    emb.failure_code = code
    emb.retry_after = _compute_retry_after(emb.attempts, now)
    emb.save()
    return "failed"


@transaction.atomic
def reconcile_embeddings(
    model_version: EmbeddingModelVersion,
    *,
    now=None,
    verify_checksums: bool = True,
) -> ReconciliationCounts:
    """Exclude stale ready rows (even if signals missed) and mark stalled pending jobs failed."""
    now = now or timezone.now()
    eligible_ids = set(public_images().values_list("pk", flat=True))

    marked_stale = 0
    ready_rows = ItemEmbedding.objects.select_for_update(no_key=True, of=("self",)).filter(
        model_version=model_version, status=ItemEmbedding.Status.READY
    ).select_related("image", "image__found_item", "image__found_item__publication_review")

    for row in ready_rows:
        review = getattr(row.image.found_item, "publication_review", None) if row.image.found_item_id else None
        stale_reason = ""
        if row.image_id not in eligible_ids or review is None or row.publication_revision != review.revision:
            stale_reason = "stale_publication"
        elif row.preview_token != row.image.preview_token:
            stale_reason = "stale_preview_token"
        elif verify_checksums:
            ok, reason = verify_ready_embedding_source(row)
            if not ok:
                stale_reason = reason

        if stale_reason:
            row.status = ItemEmbedding.Status.STALE
            row.vector = None
            row.generated_at = None
            row.failure_code = sanitize_failure_code(stale_reason)
            row.save(update_fields=["status", "vector", "generated_at", "failure_code", "updated_at"])
            marked_stale += 1

    interrupted_pending = 0
    stale_cutoff = now - STALE_PENDING_TIMEOUT
    pending_rows = ItemEmbedding.objects.select_for_update(no_key=True).filter(
        model_version=model_version,
        status=ItemEmbedding.Status.PENDING,
        updated_at__lte=stale_cutoff,
    )
    for prow in pending_rows:
        prow.status = ItemEmbedding.Status.FAILED
        prow.vector = None
        prow.generated_at = None
        prow.failure_code = "interrupted_pending"
        prow.retry_after = _compute_retry_after(prow.attempts, now)
        prow.save(update_fields=["status", "vector", "generated_at", "failure_code", "retry_after", "updated_at"])
        interrupted_pending += 1

    return ReconciliationCounts(marked_stale=marked_stale, interrupted_pending=interrupted_pending)


def _classify_exception_failure_code(exc: Exception) -> str:
    if isinstance(exc, ImagePreprocessingError):
        return sanitize_failure_code(exc.failure_code)
    if isinstance(exc, ArtifactVerificationError):
        return "corrupt_model_artifact"
    if isinstance(exc, MissingMLDependencyError):
        return "missing_ml_dependency"
    if isinstance(exc, EncoderUnavailableError):
        return "model_unavailable"
    if isinstance(exc, EmbeddingValidationError):
        msg = str(exc).lower()
        if "dimension" in msg or "shape" in msg:
            return "invalid_dimensions"
        if "nonfinite" in msg or "nan" in msg:
            return "nonfinite_vector"
        if "norm" in msg:
            return "invalid_norm"
        return "inference_failed"
    return "inference_failed"


def refresh_embeddings_for_model(
    model_version: EmbeddingModelVersion,
    *,
    encode_fn: Callable[[bytes], Any] | None = None,
    recipe: ModelRecipe | None = None,
    limit: int | None = None,
    dry_run: bool = False,
    retry_failed: bool = False,
    recover_stale_pending: bool = False,
    reconcile_only: bool = False,
    num_threads: int = 2,
    now=None,
) -> RefreshSummary:
    """Idempotent snapshot-inference-commit orchestrator for eligible gallery photos."""
    now = now or timezone.now()
    eligible = list(select_eligible_images())
    eligible_count = len(eligible)

    if dry_run:
        existing_by_img = {
            r.image_id: r
            for r in ItemEmbedding.objects.filter(model_version=model_version, image__in=eligible)
        }
        already_ready = 0
        pending_work = 0
        for img in eligible:
            ex = existing_by_img.get(img.pk)
            if ex is not None and ex.status == ItemEmbedding.Status.READY:
                try:
                    _, live_digest = _read_derivative_bytes(img)
                except ImagePreprocessingError:
                    pending_work += 1
                    continue
                rev = img.found_item.publication_review.revision
                if ex.input_digest == live_digest and ex.publication_revision == rev and ex.preview_token == img.preview_token:
                    already_ready += 1
                    continue
            pending_work += 1
        if limit is not None:
            pending_work = min(pending_work, max(0, int(limit)))
        return RefreshSummary(
            dry_run=True,
            eligible_count=eligible_count,
            already_ready_count=already_ready,
            encoded_ready_count=0,
            failed_count=0,
            skipped_backoff_or_locked_count=0,
            stale_reconciled_count=0,
            interrupted_recovered_count=0,
        )

    rec_counts = reconcile_embeddings(model_version, now=now)
    if reconcile_only:
        return RefreshSummary(
            dry_run=False,
            eligible_count=eligible_count,
            already_ready_count=get_valid_ready_embeddings(model_version).count(),
            encoded_ready_count=0,
            failed_count=0,
            skipped_backoff_or_locked_count=0,
            stale_reconciled_count=rec_counts.marked_stale,
            interrupted_recovered_count=rec_counts.interrupted_pending,
        )

    encoder = None
    if encode_fn is None:
        active_recipe = recipe or ModelRecipe.from_json_file()
        encoder = get_shared_encoder(active_recipe, num_threads=min(2, max(1, int(num_threads))))

        def _default_encode(raw_bytes: bytes):
            return encoder.encode_image(raw_bytes).vector

        encode_fn = _default_encode

    already_ready = 0
    encoded_ready = 0
    failed = 0
    skipped = 0
    processed = 0

    for img in eligible:
        if limit is not None and processed >= int(limit):
            break
        state, job = prepare_pending_embedding(
            img.pk,
            model_version,
            now=now,
            allow_retry=retry_failed,
            recover_stale_pending=recover_stale_pending,
        )
        if state == "already_ready":
            already_ready += 1
            continue
        if state in {"locked_or_inflight", "backoff_active", "max_retries_exhausted", "ineligible"}:
            skipped += 1
            continue
        if state == "failed_missing_file" or job is None:
            failed += 1
            processed += 1
            continue

        processed += 1
        try:
            # Step 2 runs completely outside any DB transaction/lock.
            vec = encode_fn(job.derivative_bytes)
            outcome = commit_ready_embedding(job, vec, now=now)
            if outcome == "ready":
                encoded_ready += 1
            else:
                skipped += 1
        except Exception as exc:
            code = _classify_exception_failure_code(exc)
            record_embedding_failure(job, code, now=now)
            failed += 1

    return RefreshSummary(
        dry_run=False,
        eligible_count=eligible_count,
        already_ready_count=already_ready,
        encoded_ready_count=encoded_ready,
        failed_count=failed,
        skipped_backoff_or_locked_count=skipped,
        stale_reconciled_count=rec_counts.marked_stale,
        interrupted_recovered_count=rec_counts.interrupted_pending,
    )
