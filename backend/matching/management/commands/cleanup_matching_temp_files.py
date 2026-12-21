"""Safely inspect or reconcile stale ephemeral matching upload directories (Phase 4.15)."""
from __future__ import annotations

import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from matching.image_preprocessing import ImagePreprocessingError
from matching.upload_security import cleanup_matching_temp_root


class Command(BaseCommand):
    help = "Reconcile abandoned ephemeral matching temporary directories past TTL without touching active leases."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Scan and report stale directory counts without deleting anything.",
        )
        parser.add_argument(
            "--ttl-seconds",
            type=int,
            default=None,
            help="Abandoned directory age threshold in seconds (defaults to settings.MATCHING_TEMP_TTL_SECONDS).",
        )
        parser.add_argument(
            "--temp-root",
            type=str,
            default=None,
            help="Optional dedicated temporary root override (validated for path safety and ownership).",
        )

    def handle(self, *args, **options):
        ttl = (
            options["ttl_seconds"]
            if options["ttl_seconds"] is not None
            else int(getattr(settings, "MATCHING_TEMP_TTL_SECONDS", 1800))
        )
        try:
            report = cleanup_matching_temp_root(
                temp_root=options["temp_root"],
                ttl_seconds=ttl,
                dry_run=bool(options["dry_run"]),
            )
        except ImagePreprocessingError as exc:
            raise CommandError(f"[{exc.failure_code}] {exc}") from exc

        self.stdout.write(json.dumps({
            "dry_run": report.dry_run,
            "ttl_seconds": report.ttl_seconds,
            "scanned_dirs": report.scanned_dirs,
            "eligible_stale_dirs": report.eligible_stale_dirs,
            "removed_files": report.removed_files,
            "removed_dirs": report.removed_dirs,
            "skipped_active": report.skipped_active,
            "skipped_unsafe": report.skipped_unsafe,
            "error_codes": list(report.error_codes),
        }))
