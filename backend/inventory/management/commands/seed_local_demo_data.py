"""Idempotent local development demo-data command for Phase 5.6 AI search review.

Creates fictional participating organization data, active categories, participating
custody locations, synthetic Pillow-drawn sample inventory items, approved public
derivatives, and OpenCLIP embeddings without using personal/evaluation datasets
or fabricating claims, recoveries, or usage counts.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import timedelta
from io import BytesIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from audit.models import AuditLog
from audit.services import MANAGE_PLATFORM_ORGANIZATIONS
from inventory import image_services, publication, services as inv_services
from inventory.models import Category, FoundItem
from matching.embeddings import refresh_embeddings_for_model, register_model_version
from matching.encoders import MissingMLDependencyError, ModelRecipe, ModelRecipeError
from organizations import services as org_services
from organizations.models import Location, Organization, OrganizationMembership


DEMO_ORG_SLUG = "demo-campus-archive"
DEMO_ORG_NAME = "Demo Campus Archive"

CATEGORIES: tuple[tuple[str, str, str], ...] = (
    ("wallets", "Wallets & Cases", "വാലറ്റുകൾ"),
    ("bags", "Bags & Backpacks", "ബാഗുകൾ"),
    ("umbrellas", "Umbrellas", "കുടകൾ"),
    ("bottles", "Bottles & Drinkware", "കുപ്പികൾ"),
    ("earphones", "Earphones & Audio", "ഇയർഫോണുകൾ"),
    ("watches", "Watches & Jewelry", "വാച്ചുകൾ"),
    ("chargers", "Chargers & Cables", "ചാർജറുകൾ"),
    ("keys", "Keys & Cards", "താക്കോലുകൾ"),
)

LOCATIONS: tuple[tuple[str, str, str], ...] = (
    ("library-desk", "Central Library Desk", "Central Library Desk"),
    ("north-courtyard", "North Courtyard Desk", "North Courtyard Desk"),
    ("union-booth", "Student Union Booth", "Student Union Booth"),
)


@dataclass(frozen=True)
class DemoItemSpec:
    key: str
    category_code: str
    location_code: str
    days_ago: int
    description_en: str
    description_ml: str
    public_en: str
    public_ml: str


DEMO_ITEMS: tuple[DemoItemSpec, ...] = (
    DemoItemSpec(
        key="wallet",
        category_code="wallets",
        location_code="library-desk",
        days_ago=3,
        description_en="Brown bifold leather wallet with tonal stitched trim",
        description_ml="തവിട്ടു നിറമുള്ള തുകൽ വാലറ്റ്",
        public_en="Brown bifold leather wallet with stitched edges",
        public_ml="തവിട്ടു നിറമുള്ള തുകൽ വാലറ്റ്",
    ),
    DemoItemSpec(
        key="earbuds",
        category_code="earphones",
        location_code="north-courtyard",
        days_ago=2,
        description_en="Black wireless earbuds charging case matte finish",
        description_ml="കറുത്ത വയർലെസ് ഇയർബഡ്സ് കേസ്",
        public_en="Black matte wireless earbuds charging case",
        public_ml="കറുത്ത വയർലെസ് ഇയർബഡ്സ് കേസ്",
    ),
    DemoItemSpec(
        key="umbrella",
        category_code="umbrellas",
        location_code="union-booth",
        days_ago=4,
        description_en="Pink folding compact umbrella with wrist strap",
        description_ml="പിങ്ക് നിറമുള്ള മടക്കാവുന്ന ചെറിയ കുട",
        public_en="Pink compact folding umbrella with wrist strap",
        public_ml="പിങ്ക് നിറമുള്ള ചെറിയ കുട",
    ),
    DemoItemSpec(
        key="bottle",
        category_code="bottles",
        location_code="library-desk",
        days_ago=1,
        description_en="Silver stainless steel insulated water bottle",
        description_ml="വെള്ളി നിറമുള്ള സ്റ്റീൽ വാട്ടർ ബോട്ടിൽ",
        public_en="Silver stainless water bottle with dark cap",
        public_ml="വെള്ളി നിറമുള്ള വാട്ടർ ബോട്ടിൽ",
    ),
    DemoItemSpec(
        key="bag",
        category_code="bags",
        location_code="north-courtyard",
        days_ago=5,
        description_en="Black small canvas backpack with front zip pocket",
        description_ml="കറുത്ത ചെറിയ ക്യാൻവാസ് ബാഗ്",
        public_en="Black small canvas backpack with front pocket",
        public_ml="കറുത്ത ചെറിയ ബാഗ്",
    ),
    DemoItemSpec(
        key="watch",
        category_code="watches",
        location_code="library-desk",
        days_ago=6,
        description_en="Brass wristwatch with olive woven canvas strap",
        description_ml="ഒലിവ് സ്ട്രാപ്പുള്ള ബ്രാസ് റിസ്റ്റ് വാച്ച്",
        public_en="Brass wristwatch with olive woven strap",
        public_ml="ഒലിവ് സ്ട്രാപ്പുള്ള വാച്ച്",
    ),
)


def _render_synthetic_photo(kind: str) -> bytes:
    """Draw a clean, public-safe synthetic studio illustration PNG using Pillow only."""
    img = Image.new("RGB", (448, 448), (245, 242, 233))
    draw = ImageDraw.Draw(img)
    # Neutral tabletop pedestal
    draw.rectangle([28, 320, 420, 420], fill=(224, 222, 214))

    if kind == "wallet":
        draw.rounded_rectangle([96, 136, 352, 304], radius=16, fill=(134, 78, 44), outline=(74, 41, 21), width=5)
        draw.line([224, 140, 224, 300], fill=(92, 51, 27), width=3)
        draw.rectangle([272, 198, 352, 242], fill=(163, 98, 56), outline=(74, 41, 21), width=3)
    elif kind == "earbuds":
        draw.rounded_rectangle([144, 132, 304, 296], radius=48, fill=(32, 36, 38), outline=(12, 14, 16), width=5)
        draw.line([148, 200, 300, 200], fill=(82, 88, 92), width=4)
        draw.ellipse([216, 224, 232, 240], fill=(235, 245, 235))
    elif kind == "umbrella":
        draw.chord([84, 108, 364, 276], start=180, end=360, fill=(219, 118, 146), outline=(156, 68, 96), width=4)
        draw.line([224, 108, 224, 322], fill=(54, 58, 60), width=6)
        draw.arc([224, 292, 276, 344], start=0, end=180, fill=(54, 58, 60), width=6)
    elif kind == "bottle":
        draw.rectangle([188, 92, 260, 128], fill=(42, 48, 46))
        draw.rounded_rectangle([168, 126, 280, 324], radius=24, fill=(196, 204, 208), outline=(122, 132, 136), width=4)
        draw.rectangle([174, 184, 274, 232], fill=(29, 64, 53))
    elif kind == "bag":
        draw.arc([184, 80, 264, 152], start=180, end=360, fill=(28, 32, 34), width=10)
        draw.rounded_rectangle([120, 116, 328, 324], radius=32, fill=(38, 42, 44), outline=(18, 20, 22), width=5)
        draw.rounded_rectangle([152, 212, 296, 304], radius=16, fill=(52, 57, 60), outline=(92, 98, 102), width=3)
    else:  # watch
        draw.rectangle([196, 76, 252, 368], fill=(88, 104, 72), outline=(56, 68, 44), width=3)
        draw.ellipse([156, 156, 292, 292], fill=(184, 146, 74), outline=(108, 82, 32), width=6)
        draw.ellipse([170, 170, 278, 278], fill=(248, 245, 236))
        draw.line([224, 224, 224, 188], fill=(32, 36, 34), width=4)
        draw.line([224, 224, 254, 224], fill=(32, 36, 34), width=3)

    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _ensure_demo_user(username: str, email: str, first_name: str, last_name: str):
    User = get_user_model()
    user, created = User.objects.get_or_create(
        username=username,
        defaults={
            "email": email,
            "first_name": first_name,
            "last_name": last_name,
            "is_active": True,
        },
    )
    if created:
        user.set_unusable_password()
        user.save(update_fields=["password"])
    return user


class Command(BaseCommand):
    help = "Populate idempotent fictional local demo categories, locations, public-safe items, and embeddings."

    def add_arguments(self, parser):
        parser.add_argument(
            "--confirm-local-demo",
            action="store_true",
            help="Explicitly confirm populating demo records into the active local database.",
        )
        parser.add_argument(
            "--skip-embeddings",
            action="store_true",
            help="Create categories, locations, and published demo items without computing CLIP embeddings.",
        )
        parser.add_argument(
            "--allow-non-debug",
            action="store_true",
            help="Allow execution inside test runners where settings.DEBUG defaults to False.",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["allow_non_debug"]:
            raise CommandError("Demo-data seeding runs only in local DEBUG=1 environments.")
        if not options["confirm_local_demo"]:
            raise CommandError("Pass --confirm-local-demo explicitly to confirm local demo-data seeding.")

        skip_embeddings = options["skip_embeddings"]
        recipe = None
        if not skip_embeddings:
            try:
                recipe = ModelRecipe.from_json_file(None)
            except ModelRecipeError as exc:
                raise CommandError(str(exc)) from exc

        with transaction.atomic():
            operator = _ensure_demo_user("demo_platform_op", "demo-op@example.local", "Demo", "Operator")
            demo_admin = _ensure_demo_user("demo_archive_admin", "demo-admin@example.local", "Demo", "Admin")
            demo_staff = _ensure_demo_user("demo_archive_staff", "demo-staff@example.local", "Demo", "Staff")

            audit_ct = ContentType.objects.get_for_model(AuditLog)
            perm = Permission.objects.filter(
                content_type=audit_ct,
                codename=MANAGE_PLATFORM_ORGANIZATIONS,
            ).first()
            if perm is None:
                perm = Permission.objects.create(
                    content_type=audit_ct,
                    codename=MANAGE_PLATFORM_ORGANIZATIONS,
                    name="Can manage platform organizations",
                )
            operator.user_permissions.add(perm)

            cat_map: dict[str, Category] = {}
            cats_created = 0
            for code, name_en, name_ml in CATEGORIES:
                cat, created = Category.objects.get_or_create(
                    code=code,
                    defaults={"name_en": name_en, "name_ml": name_ml, "is_active": True},
                )
                if not cat.is_active:
                    cat.is_active = True
                    cat.save(update_fields=["is_active", "updated_at"])
                cat_map[code] = cat
                if created:
                    cats_created += 1

            org = Organization.objects.filter(slug=DEMO_ORG_SLUG).first()
            if org is None:
                org = org_services.create_organization(
                    actor=operator,
                    name=DEMO_ORG_NAME,
                    slug=DEMO_ORG_SLUG,
                    initial_admin_user_id=demo_admin.pk,
                )
                org_services.change_organization_status(
                    actor=operator,
                    organization_id=org.pk,
                    status=Organization.Status.ACTIVE,
                )
                org_services.set_public_catalog(actor=demo_admin, organization_id=org.pk, enabled=True)
            else:
                if org.status == Organization.Status.PENDING:
                    org_services.change_organization_status(
                        actor=operator,
                        organization_id=org.pk,
                        status=Organization.Status.ACTIVE,
                    )
                if not org.public_catalog_enabled:
                    org_services.set_public_catalog(actor=demo_admin, organization_id=org.pk, enabled=True)

            staff_membership = org.memberships.filter(user=demo_staff).first()
            if staff_membership is None:
                staff_membership = org_services.create_membership(
                    actor=demo_admin,
                    organization_id=org.pk,
                    user_id=demo_staff.pk,
                    role=OrganizationMembership.Role.STAFF,
                )

            loc_map: dict[str, Location] = {}
            locs_created = 0
            for code, name, public_label in LOCATIONS:
                loc = org.locations.filter(code=code).first()
                if loc is None:
                    loc = org_services.create_location(
                        actor=demo_admin,
                        organization_id=org.pk,
                        code=code,
                        name=name,
                        public_label=public_label,
                    )
                    locs_created += 1
                loc_map[code] = loc

            admin_membership = org.memberships.get(user=demo_admin)
            for membership in (staff_membership, admin_membership):
                for loc in loc_map.values():
                    assignment = org_services.create_assignment(
                        actor=demo_admin,
                        organization_id=org.pk,
                        membership_id=membership.pk,
                        location_id=loc.pk,
                    )
                    if not assignment.is_active:
                        org_services.set_assignment_active(
                            actor=demo_admin,
                            organization_id=org.pk,
                            assignment_id=assignment.pk,
                            is_active=True,
                        )

        now = timezone.now()
        today = timezone.localdate()
        items_created = 0
        for spec in DEMO_ITEMS:
            cat = cat_map[spec.category_code]
            loc = loc_map[spec.location_code]
            item = FoundItem.objects.filter(
                organization=org,
                category=cat,
                description_en=spec.description_en,
            ).first()
            if item is None:
                received_at = now - timedelta(days=spec.days_ago, hours=2)
                found_on = today - timedelta(days=spec.days_ago)
                item = inv_services.receive_found_item(
                    actor=demo_staff,
                    organization_id=org.pk,
                    custody_location_id=loc.pk,
                    category_id=cat.pk,
                    received_at=received_at,
                    description_en=spec.description_en,
                    description_ml=spec.description_ml,
                    found_location_id=loc.pk,
                    found_on=found_on,
                )
                items_created += 1

            if not item.images.exists():
                png_bytes = _render_synthetic_photo(spec.key)
                uploaded = SimpleUploadedFile(f"demo_{spec.key}.png", png_bytes, content_type="image/png")
                img_row = image_services.add_found_image(
                    actor=demo_staff,
                    organization_id=org.pk,
                    item_id=item.pk,
                    source=uploaded,
                )
                image_services.prepare_found_image_preview(
                    actor=demo_staff,
                    organization_id=org.pk,
                    image_id=img_row.pk,
                )
                img_row.refresh_from_db()
                image_services.approve_found_image(
                    actor=demo_staff,
                    organization_id=org.pk,
                    image_id=img_row.pk,
                    preview_token=img_row.preview_token,
                )

            if item.status != FoundItem.Status.LISTED:
                review = publication.request_publication(
                    actor=demo_staff,
                    organization_id=org.pk,
                    item_id=item.public_id,
                    description_en=spec.public_en,
                    description_ml=spec.public_ml,
                    sensitive=bool(cat.publication_admin_required),
                    reviewed=True,
                )
                publication.publish(
                    actor=demo_admin,
                    organization_id=org.pk,
                    item_id=item.public_id,
                    revision=review.revision,
                    sensitive=bool(review.sensitive),
                    reviewed=True,
                )

        embedding_summary = None
        if not skip_embeddings and recipe is not None:
            try:
                model_version, _ = register_model_version(recipe)
                summary_obj = refresh_embeddings_for_model(
                    model_version,
                    recipe=recipe,
                    num_threads=2,
                )
                embedding_summary = asdict(summary_obj)
            except MissingMLDependencyError as exc:
                raise CommandError(
                    "OpenCLIP/PyTorch dependencies are unavailable in this Python environment. "
                    "Re-run using `.venv-ai/bin/python backend/manage.py seed_local_demo_data --confirm-local-demo` "
                    "or pass `--skip-embeddings`."
                ) from exc

        self.stdout.write(
            json.dumps(
                {
                    "organization": org.slug,
                    "categories_created": cats_created,
                    "locations_created": locs_created,
                    "items_created": items_created,
                    "embeddings": embedding_summary,
                },
                indent=2,
            )
        )
