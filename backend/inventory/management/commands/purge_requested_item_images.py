from django.core.management.base import BaseCommand, CommandError

from inventory.image_services import purge_requested_image
from inventory.models import ItemImage


class Command(BaseCommand):
    help = "Retry storage deletion for item images with committed deletion requests."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit < 1:
            raise CommandError("Limit must be positive.")
        pending = ItemImage.objects.filter(deletion_requested_at__isnull=False, retention_requested=False)
        processed = failures = held = last_id = 0
        while processed + failures < limit:
            size = min(100, limit - processed - failures)
            ids = list(pending.filter(pk__gt=last_id).order_by("pk").values_list("pk", flat=True)[:size])
            if not ids:
                break
            last_id = ids[-1]
            for image_id in ids:
                try:
                    if purge_requested_image(image_id):
                        processed += 1
                    else:
                        held += 1
                except OSError:
                    failures += 1
        self.stdout.write(f"Processed {processed} deletion requests. Skipped {held} held or missing requests.")
        if failures:
            raise CommandError(f"{failures} storage deletions can be retried.")
