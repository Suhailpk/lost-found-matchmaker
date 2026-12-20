"""Idempotent management command for PostgreSQL embedding persistence (Phase 4.10)."""
from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from matching.embeddings import refresh_embeddings_for_model, register_model_version
from matching.encoders import MissingMLDependencyError, ModelRecipe, ModelRecipeError
from matching.models import EmbeddingModelVersion


class Command(BaseCommand):
    help = "Register model recipes, reconcile stale embeddings, and generate missing gallery vectors."

    def add_arguments(self, parser):
        parser.add_argument(
            "--recipe-code",
            type=str,
            default=None,
            help="Recipe code to load (defaults to experiments/selected_model_recipe.json).",
        )
        parser.add_argument(
            "--recipe-file",
            type=str,
            default=None,
            help="Optional path to a JSON model recipe file.",
        )
        parser.add_argument("--limit", type=int, default=None, help="Maximum images to process.")
        parser.add_argument("--dry-run", action="store_true", help="Inspect pending work without DB writes.")
        parser.add_argument(
            "--register-recipe-only",
            action="store_true",
            help="Register/verify the EmbeddingModelVersion row and exit.",
        )
        parser.add_argument(
            "--reconcile-only",
            action="store_true",
            help="Exclude stale rows and mark interrupted pending jobs without inference.",
        )
        parser.add_argument("--retry-failed", action="store_true", help="Retry eligible failed jobs immediately.")
        parser.add_argument(
            "--recover-stale-pending",
            action="store_true",
            help="Reclaim stale pending jobs immediately.",
        )
        parser.add_argument(
            "--threads",
            type=int,
            default=2,
            help="Maximum CPU inference threads (capped at 2 on laptop baseline).",
        )

    def handle(self, *args, **options):
        recipe_file = options["recipe_file"]
        recipe_code = options["recipe_code"]
        limit = options["limit"]
        dry_run = options["dry_run"]

        if limit is not None and limit < 0:
            raise CommandError("--limit must be non-negative.")

        try:
            recipe = ModelRecipe.from_json_file(recipe_file)
            if recipe_code and recipe_code != recipe.code:
                model_version = EmbeddingModelVersion.objects.filter(code=recipe_code).first()
                if model_version is None:
                    raise CommandError(f"Unknown registered model version code: {recipe_code}")
                recipe = None
            else:
                if dry_run:
                    model_version = EmbeddingModelVersion.objects.filter(code=recipe.code).first()
                    if model_version is None:
                        self.stdout.write(json.dumps({
                            "dry_run": True,
                            "recipe_registered": False,
                            "recipe_code": recipe.code,
                        }))
                        return
                else:
                    model_version, created = register_model_version(recipe)
                    if options["register_recipe_only"]:
                        self.stdout.write(json.dumps({
                            "recipe_code": model_version.code,
                            "model_version_id": model_version.pk,
                            "created": created,
                            "artifact_digest": model_version.artifact_digest,
                        }))
                        return
        except ModelRecipeError as exc:
            raise CommandError(str(exc)) from exc

        try:
            summary = refresh_embeddings_for_model(
                model_version,
                recipe=recipe,
                limit=limit,
                dry_run=dry_run,
                retry_failed=options["retry_failed"],
                recover_stale_pending=options["recover_stale_pending"],
                reconcile_only=options["reconcile_only"],
                num_threads=min(2, max(1, options["threads"])),
            )
        except MissingMLDependencyError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(json.dumps({
            "dry_run": summary.dry_run,
            "recipe_code": model_version.code,
            "eligible_count": summary.eligible_count,
            "already_ready_count": summary.already_ready_count,
            "encoded_ready_count": summary.encoded_ready_count,
            "failed_count": summary.failed_count,
            "skipped_backoff_or_locked_count": summary.skipped_backoff_or_locked_count,
            "stale_reconciled_count": summary.stale_reconciled_count,
            "interrupted_recovered_count": summary.interrupted_recovered_count,
        }))
