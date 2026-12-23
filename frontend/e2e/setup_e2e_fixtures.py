"""Isolated disposable PostgreSQL 16 fixture setup for Playwright E2E tests.

Verifies the connection identity via experiments.db_safety.assert_disposable_test_database
before creating synthetic organizations, actors, and Pillow-drawn test assets.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.contrib.auth.models import Permission  # noqa: E402
from django.utils import timezone  # noqa: E402

from experiments.db_safety import assert_disposable_test_database  # noqa: E402
from inventory.models import Category, FoundItem  # noqa: E402
from organizations.models import (  # noqa: E402
    Location,
    Organization,
    OrganizationMembership,
    StaffLocationAssignment,
)


def make_synthetic_assets(assets_dir: Path) -> dict[str, str]:
    assets_dir.mkdir(parents=True, exist_ok=True)

    # 1. Valid synthetic brown wallet PNG
    wallet_path = assets_dir / "valid_wallet.png"
    img = Image.new("RGB", (640, 480), "#FAF8F3")
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([140, 120, 500, 360], radius=22, fill="#7B4B2A", outline="#4A2B16", width=6)
    draw.rounded_rectangle([156, 136, 484, 344], radius=16, outline="#BA6747", width=2)
    img.save(wallet_path, format="PNG")

    # 2. Valid synthetic bottle JPEG with harmless test EXIF metadata
    exif_jpg_path = assets_dir / "valid_exif.jpg"
    img2 = Image.new("RGB", (640, 480), "#F5F2E9")
    draw2 = ImageDraw.Draw(img2)
    draw2.rounded_rectangle([240, 90, 400, 390], radius=28, fill="#1D4035", outline="#13362C", width=5)
    exif = Image.Exif()
    exif[0x0131] = "SyntheticTestCam"
    exif[0x013B] = "E2E Synthetic Fixture"
    img2.save(exif_jpg_path, format="JPEG", exif=exif.tobytes(), quality=90)

    # 3. Invalid text file
    txt_path = assets_dir / "not_an_image.txt"
    txt_path.write_text("Plain text is not a supported image format.\n", encoding="utf-8")

    # 4. Disguised extension JPEG
    disguised_path = assets_dir / "disguised_fake.jpg"
    disguised_path.write_bytes(b"NOT_A_REAL_JPEG_CONTENT_0001")

    # 5. Corrupted PNG header
    corrupt_path = assets_dir / "corrupted.png"
    corrupt_path.write_bytes(b"\x89PNG\r\n\x1a\nCORRUPTED_DATA")

    # 6. Empty file
    empty_path = assets_dir / "empty.png"
    empty_path.write_bytes(b"")

    # 7. Oversized > 8.5 MiB invalid upload test file
    oversize_path = assets_dir / "oversize_upload.png"
    oversize_path.write_bytes(b"\x89PNG\r\n\x1a\n" + (b"\x00" * (9 * 1024 * 1024)))

    return {
        "validWalletPng": str(wallet_path),
        "validExifJpg": str(exif_jpg_path),
        "notAnImageTxt": str(txt_path),
        "disguisedFakeJpg": str(disguised_path),
        "corruptedPng": str(corrupt_path),
        "emptyPng": str(empty_path),
        "oversizePng": str(oversize_path),
    }


def main() -> None:
    manifest_path = Path(os.environ["PLAYWRIGHT_E2E_MANIFEST"])
    assets_dir = Path(os.environ["E2E_SYNTHETIC_ASSETS_DIR"])

    assert_disposable_test_database(
        expected_host="127.0.0.1",
        expected_port=os.environ.get("POSTGRES_PORT", "55444"),
        expected_db=os.environ.get("POSTGRES_DB", "matchmaker_test"),
        expected_user=os.environ.get("POSTGRES_USER", "matchmaker_test"),
    )

    User = get_user_model()
    password = os.environ["E2E_TEST_PASSWORD"]

    def upsert_user(username: str, first: str, last: str, *, is_staff: bool = False):
        user, _ = User.objects.get_or_create(
            username=username,
            defaults={
                "email": f"{username}@example.test",
                "first_name": first,
                "last_name": last,
                "is_active": True,
                "is_staff": is_staff,
            },
        )
        user.email = f"{username}@example.test"
        user.first_name = first
        user.last_name = last
        user.is_active = True
        user.is_staff = is_staff
        user.set_password(password)
        user.save()
        return user

    demo_org = Organization.objects.get(slug="demo-campus-archive")
    demo_locs = list(Location.objects.filter(organization=demo_org, is_active=True).order_by("code"))
    lib_loc = Location.objects.get(organization=demo_org, code="library-desk")
    north_loc = Location.objects.get(organization=demo_org, code="north-courtyard")

    harbor_org, _ = Organization.objects.get_or_create(
        slug="harbor-transit-e2e",
        defaults={"name": "Harbor Transit Custody", "status": "active", "public_catalog_enabled": True},
    )
    harbor_loc, _ = Location.objects.get_or_create(
        organization=harbor_org,
        code="harbor-counter",
        defaults={"name": "Harbor Main Counter", "public_label": "Harbor Main Counter", "is_active": True},
    )

    owner1 = upsert_user("e2e_owner1", "Ananya", "Menon")
    owner2 = upsert_user("e2e_owner2", "Rahul", "Menon")
    staff1 = upsert_user("e2e_staff1", "Karthik", "Varma")
    staff2 = upsert_user("e2e_staff2", "Meera", "Pillai")
    admin_assigned = upsert_user("e2e_admin_assigned", "Deepak", "Nair", is_staff=True)
    admin_unassigned = upsert_user("e2e_admin_unassigned", "Lakshmi", "Menon", is_staff=True)
    other_staff = upsert_user("e2e_other_staff", "Vikram", "Rao")
    platform_op = upsert_user("e2e_platform_op", "Suresh", "Kumar", is_staff=True)

    # Grant explicit platform permissions to e2e_platform_op
    platform_perms = Permission.objects.filter(
        codename__in=[
            "manage_platform_organizations",
            "view_platform_auditlog",
            "manage_owner_dispute_holds",
        ]
    )
    platform_op.user_permissions.add(*platform_perms)

    def ensure_member(user, org, role, assigned_locs):
        m, _ = OrganizationMembership.objects.get_or_create(
            user=user, organization=org, defaults={"role": role, "is_active": True}
        )
        m.role = role
        m.is_active = True
        m.save()
        for loc in assigned_locs:
            a, _ = StaffLocationAssignment.objects.get_or_create(
                membership=m, location=loc, organization=org, defaults={"is_active": True}
            )
            a.is_active = True
            a.save()

    ensure_member(staff1, demo_org, OrganizationMembership.Role.STAFF, demo_locs)
    ensure_member(staff2, demo_org, OrganizationMembership.Role.STAFF, [north_loc])
    ensure_member(admin_assigned, demo_org, OrganizationMembership.Role.ADMIN, [lib_loc, north_loc])
    ensure_member(admin_unassigned, demo_org, OrganizationMembership.Role.ADMIN, [])
    ensure_member(other_staff, harbor_org, OrganizationMembership.Role.STAFF, [harbor_loc])

    # Ensure harbor_org also has a private held item so cross-org reads can be tested directly
    wallet_cat = Category.objects.get(code="wallets")
    harbor_item = FoundItem.objects.filter(organization=harbor_org).first()
    if harbor_item is None:
        harbor_item = FoundItem.objects.create(
            organization=harbor_org,
            custody_location=harbor_loc,
            found_location=harbor_loc,
            category=wallet_cat,
            description_en="Navy transit card holder found at Pier B",
            description_ml="പിയർ ബിയിൽ നിന്ന് ലഭിച്ച നീല ട്രാൻസിറ്റ് കാർഡ് ഹോൾഡർ",
            received_by=other_staff,
            received_at=timezone.now(),
        )

    wallet_item = FoundItem.objects.get(
        organization=demo_org,
        description_en="Brown bifold leather wallet with tonal stitched trim",
    )
    watch_item = FoundItem.objects.get(
        organization=demo_org,
        description_en="Brass wristwatch with olive woven canvas strap",
    )
    bottle_item = FoundItem.objects.get(
        organization=demo_org,
        description_en="Silver stainless steel insulated water bottle",
    )

    assets = make_synthetic_assets(assets_dir)

    manifest = {
        "baseURL": os.environ["PLAYWRIGHT_BASE_URL"],
        "backendPort": os.environ["DJANGO_PORT"],
        "postgresPort": os.environ["POSTGRES_PORT"],
        "postgresDb": os.environ["POSTGRES_DB"],
        "mailDir": os.environ["AUTH_LOCAL_MAIL_DIR"],
        "queryTempRoot": os.environ["MATCHING_QUERY_TEMP_ROOT"],
        "password": password,
        "actors": {
            "owner1": owner1.username,
            "owner2": owner2.username,
            "staff1": staff1.username,
            "staff2": staff2.username,
            "adminAssigned": admin_assigned.username,
            "adminUnassigned": admin_unassigned.username,
            "otherStaff": other_staff.username,
            "platformOp": platform_op.username,
        },
        "orgs": {
            "demo": {
                "id": str(demo_org.public_id),
                "name": demo_org.name,
                "locations": {
                    "mainLibrary": {"id": str(lib_loc.public_id), "label": lib_loc.public_label},
                    "northGate": {"id": str(north_loc.public_id), "label": north_loc.public_label},
                },
            },
            "harbor": {
                "id": str(harbor_org.public_id),
                "name": harbor_org.name,
                "heldItemId": str(harbor_item.public_id),
                "locationId": str(harbor_loc.public_id),
            },
        },
        "categories": {
            c.code: {"id": str(c.public_id), "nameEn": c.name_en, "nameMl": c.name_ml}
            for c in Category.objects.filter(is_active=True)
        },
        "demoItems": {
            "wallet": {"id": str(wallet_item.public_id), "descEn": wallet_item.description_en},
            "watch": {"id": str(watch_item.public_id), "descEn": watch_item.description_en},
            "bottle": {"id": str(bottle_item.public_id), "descEn": bottle_item.description_en},
        },
        "assets": assets,
    }

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(manifest_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)

    print(f"E2E fixtures ready on {manifest['postgresDb']}:{manifest['postgresPort']}; manifest written securely.")


if __name__ == "__main__":
    main()
