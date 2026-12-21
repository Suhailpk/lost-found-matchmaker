import django.contrib.postgres.fields
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("matching", "0001_embedding_model_version"),
    ]

    operations = [
        migrations.CreateModel(
            name="ItemEmbedding",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("input_digest", models.CharField(max_length=64)),
                ("publication_revision", models.UUIDField()),
                ("preview_token", models.UUIDField()),
                (
                    "vector",
                    django.contrib.postgres.fields.ArrayField(
                        base_field=models.FloatField(), blank=True, null=True, size=None
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[("pending", "Pending"), ("ready", "Ready"), ("failed", "Failed"), ("stale", "Stale")],
                        default="pending",
                        max_length=16,
                    ),
                ),
                ("generated_at", models.DateTimeField(blank=True, null=True)),
                ("attempts", models.PositiveIntegerField(default=0)),
                ("retry_after", models.DateTimeField(blank=True, null=True)),
                ("failure_code", models.CharField(blank=True, default="", max_length=64)),
                (
                    "image",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="embeddings",
                        to="inventory.itemimage",
                    ),
                ),
                (
                    "model_version",
                    models.ForeignKey(
                        db_index=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="embeddings",
                        to="matching.embeddingmodelversion",
                    ),
                ),
            ],
            options={
                "ordering": ["id"],
                "indexes": [models.Index(fields=["model_version", "status"], name="item_embedding_version_status")],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("image", "model_version"),
                        name="item_embedding_unique_image_version",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("status__in", ["pending", "ready", "failed", "stale"])),
                        name="item_embedding_valid_status",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("input_digest__regex", "^[0-9a-f]{64}$")),
                        name="item_embedding_valid_input_digest",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("failure_code__regex", "^[a-z0-9_]*$")),
                        name="item_embedding_valid_failure_code",
                    ),
                    models.CheckConstraint(
                        condition=(
                            models.Q(
                                ("failure_code", ""),
                                ("generated_at__isnull", False),
                                ("status", "ready"),
                                ("vector__isnull", False),
                            )
                            | models.Q(
                                ("generated_at__isnull", True),
                                ("status__in", ["pending", "failed"]),
                                ("vector__isnull", True),
                            )
                            | models.Q(("status", "stale"))
                        ),
                        name="item_embedding_status_consistency",
                    ),
                ],
            },
        ),
    ]
