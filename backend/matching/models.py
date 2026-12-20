"""Versioned embedding model registry and PostgreSQL vector persistence (Phase 4.10)."""
from __future__ import annotations

from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.db import models

MAX_EMBEDDING_DIMENSIONS = 4096
VALID_FAILURE_CODE_REGEX = r"^[a-z0-9_]*$"
SHA256_HEX_REGEX = r"^[0-9a-f]{64}$"


class EmbeddingModelVersion(models.Model):
    """Immutable recipe identifying a compatible shared embedding space."""

    created_at = models.DateTimeField(auto_now_add=True)
    code = models.SlugField(max_length=100, unique=True)
    model_name = models.CharField(max_length=100)
    model_revision = models.CharField(max_length=128)
    artifact_digest = models.CharField(max_length=64)
    artifact_manifest = models.JSONField()
    preprocessing_version = models.CharField(max_length=64)
    dimensions = models.PositiveIntegerField()
    numeric_dtype = models.CharField(max_length=16, default="float32")
    normalization = models.CharField(max_length=16, default="l2")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(code=""), name="emb_model_nonblank_code"),
            models.CheckConstraint(condition=~models.Q(model_name=""), name="emb_model_nonblank_name"),
            models.CheckConstraint(condition=~models.Q(model_revision=""), name="emb_model_nonblank_revision"),
            models.CheckConstraint(
                condition=~models.Q(preprocessing_version=""), name="emb_model_nonblank_prep_version"
            ),
            models.CheckConstraint(
                condition=models.Q(artifact_digest__regex=SHA256_HEX_REGEX),
                name="emb_model_valid_artifact_digest",
            ),
            models.CheckConstraint(
                condition=models.Q(dimensions__gt=0, dimensions__lte=MAX_EMBEDDING_DIMENSIONS),
                name="emb_model_valid_dimensions",
            ),
            models.CheckConstraint(
                condition=models.Q(numeric_dtype__in=["float32"]),
                name="emb_model_valid_dtype",
            ),
            models.CheckConstraint(
                condition=models.Q(normalization__in=["l2"]),
                name="emb_model_valid_normalization",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("Registered EmbeddingModelVersion recipes are immutable.")
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.code} ({self.dimensions}d {self.numeric_dtype})"


class ItemEmbedding(models.Model):
    """Persisted candidate photo embedding tied to exact approval and recipe identity."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"
        STALE = "stale", "Stale"

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    image = models.ForeignKey(
        "inventory.ItemImage",
        on_delete=models.PROTECT,
        related_name="embeddings",
    )
    model_version = models.ForeignKey(
        EmbeddingModelVersion,
        on_delete=models.PROTECT,
        related_name="embeddings",
        db_index=False,
    )
    input_digest = models.CharField(max_length=64)
    publication_revision = models.UUIDField()
    preview_token = models.UUIDField()
    vector = ArrayField(models.FloatField(), null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status, default=Status.PENDING)
    generated_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    retry_after = models.DateTimeField(null=True, blank=True)
    failure_code = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["image", "model_version"],
                name="item_embedding_unique_image_version",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "ready", "failed", "stale"]),
                name="item_embedding_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(input_digest__regex=SHA256_HEX_REGEX),
                name="item_embedding_valid_input_digest",
            ),
            models.CheckConstraint(
                condition=models.Q(failure_code__regex=VALID_FAILURE_CODE_REGEX),
                name="item_embedding_valid_failure_code",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="ready",
                        vector__isnull=False,
                        generated_at__isnull=False,
                        failure_code="",
                    )
                    | models.Q(
                        status__in=["pending", "failed"],
                        vector__isnull=True,
                        generated_at__isnull=True,
                    )
                    | models.Q(status="stale")
                ),
                name="item_embedding_status_consistency",
            ),
        ]
        indexes = [
            models.Index(
                fields=["model_version", "status"],
                name="item_embedding_version_status",
            ),
        ]

    def __str__(self) -> str:
        return f"image={self.image_id} model={self.model_version_id} status={self.status}"
