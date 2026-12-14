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
        pending = ItemImage.objects.filter(deletion_requested_at__isnull=False)
        ids = list(pending.order_by("deletion_requested_at", "pk").values_list("pk", flat=True)[:limit])
        failures = 0
        for image_id in ids:
            try:
                purge_requested_image(image_id)
            except OSError:
                failures += 1
                self.stderr.write(f"Image row {image_id} remains queued for deletion.")
        self.stdout.write(f"Processed {len(ids) - failures} deletion requests.")
        if failures:
            raise CommandError(f"{failures} storage deletions can be retried.")
