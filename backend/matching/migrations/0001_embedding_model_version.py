from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("inventory", "0011_guard_publication"),
        ("operations", "0002_guard_dispute_holds"),
    ]

    operations = [
        migrations.CreateModel(
            name="EmbeddingModelVersion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("code", models.SlugField(max_length=100, unique=True)),
                ("model_name", models.CharField(max_length=100)),
                ("model_revision", models.CharField(max_length=128)),
                ("artifact_digest", models.CharField(max_length=64)),
                ("artifact_manifest", models.JSONField()),
                ("preprocessing_version", models.CharField(max_length=64)),
                ("dimensions", models.PositiveIntegerField()),
                ("numeric_dtype", models.CharField(default="float32", max_length=16)),
                ("normalization", models.CharField(default="l2", max_length=16)),
            ],
            options={
                "ordering": ["-created_at", "-id"],
                "constraints": [
                    models.CheckConstraint(condition=~models.Q(("code", "")), name="emb_model_nonblank_code"),
                    models.CheckConstraint(condition=~models.Q(("model_name", "")), name="emb_model_nonblank_name"),
                    models.CheckConstraint(condition=~models.Q(("model_revision", "")), name="emb_model_nonblank_revision"),
                    models.CheckConstraint(
                        condition=~models.Q(("preprocessing_version", "")),
                        name="emb_model_nonblank_prep_version",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("artifact_digest__regex", "^[0-9a-f]{64}$")),
                        name="emb_model_valid_artifact_digest",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("dimensions__gt", 0), ("dimensions__lte", 4096)),
                        name="emb_model_valid_dimensions",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("numeric_dtype__in", ["float32"])),
                        name="emb_model_valid_dtype",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("normalization__in", ["l2"])),
                        name="emb_model_valid_normalization",
                    ),
                ],
            },
        ),
    ]
