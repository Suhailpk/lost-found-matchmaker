from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from operations import retention


class Command(BaseCommand):
    help = "Review prototype retention or process eligible leaf data when explicitly enabled."

    def add_arguments(self, parser):
        parser.add_argument("--execute", action="store_true")
        parser.add_argument("--batch-size", type=int, default=100)

    def handle(self, *args, **options):
        execute = options["execute"]
        size = options["batch_size"]
        if not 1 <= size <= 1000:
            raise CommandError("Batch size must be between 1 and 1,000.")
        if execute and not getattr(settings, "OPERATIONAL_RETENTION_EXECUTION_ENABLED", False):
            raise CommandError("Retention execution is disabled by the platform.")
        now = timezone.now()
        failures = 0
        self.stdout.write("Retention execute" if execute else "Retention dry run")
        operations = (
            ("evidence", retention.due_evidence(now), retention.retain_evidence),
            ("found_photos", retention.found_photo_candidates(now), retention.retain_found_photo),
            ("lost_reports", retention.lost_report_candidates(now), retention.retain_closed_report),
        )
        for name, candidates, operation in operations:
            if not execute:
                self.stdout.write(f"{name} due={candidates.count()} (before hold checks)")
                continue
            processed, skipped, errors = self._process(candidates, operation, now, size)
            failures += errors
            self.stdout.write(f"{name} processed={processed} skipped={skipped} errors={errors}")
        for name, count in retention.protected_history(now).items():
            self.stdout.write(f"{name}={count}")
        if failures:
            raise CommandError(f"{failures} retention operations failed and can be retried.")

    def _process(self, candidates, operation, now, size):
        last_id = processed = skipped = errors = 0
        while ids := list(candidates.filter(pk__gt=last_id).order_by("pk").values_list("pk", flat=True)[:size]):
            last_id = ids[-1]
            for pk in ids:
                try:
                    if operation(pk, now):
                        processed += 1
                    else:
                        skipped += 1
                except (OSError, DatabaseError, ProtectedError):
                    # Exceptions can contain storage paths or database values.
                    errors += 1
        return processed, skipped, errors
