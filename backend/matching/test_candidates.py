"""PostgreSQL integration tests for Phase 4.6 candidate location/date filtering."""
from __future__ import annotations

from datetime import date, timedelta
from io import BytesIO
from time import perf_counter
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from claims import services as claim_services, verification
from claims.models import VerificationRisk
from inventory import image_services, lost_reports, publication, services as inv_services
from inventory.models import Category, FoundItem, ItemPrivateDetail, PublicationReview
from inventory.test_item_images import ImageFixtures, picture
from matching.candidates import (
    CandidateFilter,
    InvalidCandidateScopeError,
    revalidate_candidates,
    select_candidates,
)
from organizations.models import Location, Organization, OrganizationMembership

User = get_user_model()


class CandidateFilteringTests(ImageFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()
        cls.user = User.objects.create_user("searcher", "searcher@example.test", "pass-1234")
        cls.other_user = User.objects.create_user("other_user", "other@example.test", "pass-1234")
        cls.inactive_user = User.objects.create_user(
            "inactive_user", "inactive@example.test", "pass-1234", is_active=False
        )

        cls.loc_a = cls.location
        cls.loc_a.public_label = "Main Desk"
        cls.loc_a.save(update_fields=["public_label"])

        cls.loc_b = cls.org.locations.create(code="loc_b", name="Library", public_label="Library Desk")
        cls.org.staff_location_assignments.create(membership=cls.membership, location=cls.loc_b)

        cls.org2 = Organization.objects.create(
            name="Transit Hub", slug="transit-hub", status=Organization.Status.ACTIVE, public_catalog_enabled=True,
        )
        cls.org2_admin = User.objects.create_user("org2_admin", "org2admin@example.test", "pass-1234")
        cls.org2_staff = User.objects.create_user("org2_staff", "org2staff@example.test", "pass-1234")
        cls.org2.memberships.create(user=cls.org2_admin, role=OrganizationMembership.Role.ADMIN)
        m2_staff = cls.org2.memberships.create(user=cls.org2_staff, role=OrganizationMembership.Role.STAFF)
        cls.loc_org2 = cls.org2.locations.create(code="gate_1", name="Gate One", public_label="Transit Gate")
        cls.org2.staff_location_assignments.create(membership=m2_staff, location=cls.loc_org2)

        cls.org_private = Organization.objects.create(
            name="Private Org", slug="private-org", status=Organization.Status.ACTIVE, public_catalog_enabled=False,
        )
        cls.loc_private = cls.org_private.locations.create(
            code="priv_desk", name="Private Desk", public_label="Private Desk"
        )
        cls.loc_inactive = cls.org.locations.create(
            code="closed_desk", name="Closed Desk", public_label="Closed Desk", is_active=False
        )

        cls.cat_bag = cls.item.category
        cls.cat_wallet = Category.objects.create(
            code="wallets", name_en="Wallet", name_ml="വാലറ്റ്", is_active=True, publication_admin_required=False
        )
        cls.cat_inactive = Category.objects.create(
            code="retired_cat", name_en="Retired", name_ml="പഴയത്", is_active=False, publication_admin_required=False
        )

    def setUp(self):
        self.use_private_storage()

    def _create_listed_item(
        self,
        *,
        org=None,
        custody_loc=None,
        found_loc=None,
        staff=None,
        admin=None,
        category=None,
        found_on=None,
        desc_en="Black bag",
        desc_ml="കറുത്ത ബാഗ്",
        sensitive=False,
        with_photo=True,
        photo_exception=False,
        publish_now=True,
    ):
        org = org or self.org
        custody_loc = custody_loc or self.loc_a
        staff = staff or self.staff
        admin = admin or self.unassigned_admin
        category = category or self.cat_bag

        item = inv_services.receive_found_item(
            actor=staff,
            organization_id=org.pk,
            category_id=category.pk,
            custody_location_id=custody_loc.pk,
            received_at=timezone.now(),
            found_location_id=(found_loc or custody_loc).pk,
            found_location_hint="Secret shelf hint",
            found_on=found_on,
            description_en=f"Private intake {desc_en}",
            description_ml=desc_ml,
        )
        ItemPrivateDetail.objects.create(
            found_item=item, serial_number="SN-PRIVATE-999", verification_notes="Private note"
        )
        if with_photo:
            raw = image_services.add_found_image(
                actor=staff, organization_id=org.pk, item_id=item.pk, source=BytesIO(picture())
            )
            prepared = image_services.prepare_found_image_preview(
                actor=staff, organization_id=org.pk, image_id=raw.pk
            )
            image_services.approve_found_image(
                actor=staff, organization_id=org.pk, image_id=prepared.pk, preview_token=prepared.preview_token
            )

        review = publication.request_publication(
            actor=staff,
            organization_id=org.pk,
            item_id=item.public_id,
            description_en=desc_en,
            description_ml=desc_ml,
            sensitive=sensitive,
            reviewed=True,
        )
        if sensitive and photo_exception and not with_photo:
            publication.approve_photo_exception(
                actor=admin,
                organization_id=org.pk,
                item_id=item.public_id,
                revision=review.revision,
                reason="unsafe_photo",
            )
        if publish_now:
            publication.publish(
                actor=admin if sensitive else staff,
                organization_id=org.pk,
                item_id=item.public_id,
                revision=review.revision,
                sensitive=sensitive,
                reviewed=True,
            )
        item.refresh_from_db()
        return item

    def test_unauthenticated_and_inactive_actors_denied(self):
        flt = CandidateFilter(location_ids=[self.loc_a.public_id])
        with self.assertRaises(PermissionDenied):
            select_candidates(AnonymousUser(), flt)
        with self.assertRaises(PermissionDenied):
            select_candidates(self.inactive_user, flt)

    def test_multi_org_location_dedup_custody_policy_and_staff_boundary(self):
        today = timezone.localdate()
        # Item found at loc_b but in custody at loc_a -> must only match loc_a!
        item_a = self._create_listed_item(
            custody_loc=self.loc_a, found_loc=self.loc_b, found_on=today, desc_en="Bag at A"
        )
        item_org2 = self._create_listed_item(
            org=self.org2, custody_loc=self.loc_org2, staff=self.org2_staff, admin=self.org2_admin,
            found_on=today, desc_en="Bag at second org",
        )
        # Held unpublished item at loc_a must NOT appear even for staff!
        self._create_listed_item(custody_loc=self.loc_a, found_on=today, desc_en="Unpublished bag", publish_now=False)

        snap = select_candidates(
            self.staff,
            CandidateFilter(location_ids=[self.loc_a.public_id, self.loc_a.public_id, self.loc_org2.public_id]),
        )
        self.assertEqual(snap.effective_filters.location_ids, (self.loc_a.public_id, self.loc_org2.public_id))
        self.assertEqual({c.item_public_id for c in snap.candidates}, {item_a.public_id, item_org2.public_id})

        snap_b = select_candidates(self.user, CandidateFilter(location_ids=[self.loc_b.public_id]))
        self.assertEqual(snap_b.candidates, ())

    def test_invalid_nonexistent_inactive_and_restricted_locations_rejected_generically(self):
        for bad_locs in (
            None,
            [],
            ["not-a-uuid"],
            [uuid4()],
            [self.loc_inactive.public_id],
            [self.loc_private.public_id],
            [self.loc_a.public_id, self.loc_private.public_id],
        ):
            with self.assertRaises(InvalidCandidateScopeError):
                select_candidates(self.user, CandidateFilter(location_ids=bad_locs))

    def test_category_filter_and_inactive_category_rejected(self):
        item_bag = self._create_listed_item(custody_loc=self.loc_a, category=self.cat_bag, desc_en="Black bag")
        item_wal = self._create_listed_item(custody_loc=self.loc_a, category=self.cat_wallet, desc_en="Brown wallet")

        snap_all = select_candidates(self.user, CandidateFilter(location_ids=[self.loc_a.public_id]))
        self.assertEqual({c.item_public_id for c in snap_all.candidates}, {item_bag.public_id, item_wal.public_id})

        snap_wal = select_candidates(
            self.user, CandidateFilter(location_ids=[self.loc_a.public_id], category_id=self.cat_wallet.public_id)
        )
        self.assertEqual({c.item_public_id for c in snap_wal.candidates}, {item_wal.public_id})

        with self.assertRaises(InvalidCandidateScopeError):
            select_candidates(
                self.user, CandidateFilter(location_ids=[self.loc_a.public_id], category_id=self.cat_inactive.public_id)
            )

    def test_inclusive_dates_single_sided_reversed_future_and_unknown_dates(self):
        today = timezone.localdate()
        d1 = today - timedelta(days=10)
        d2 = today - timedelta(days=5)
        d3 = today - timedelta(days=1)

        item_d1 = self._create_listed_item(custody_loc=self.loc_a, found_on=d1, desc_en="Item one")
        item_d2 = self._create_listed_item(custody_loc=self.loc_a, found_on=d2, desc_en="Item two")
        item_d3 = self._create_listed_item(custody_loc=self.loc_a, found_on=d3, desc_en="Item three")
        item_unk = self._create_listed_item(custody_loc=self.loc_a, found_on=None, desc_en="Item Unknown")

        snap_default = select_candidates(self.user, CandidateFilter(location_ids=[self.loc_a.public_id]))
        self.assertTrue(snap_default.effective_filters.include_unknown_dates)
        self.assertEqual(
            {c.item_public_id for c in snap_default.candidates},
            {item_d1.public_id, item_d2.public_id, item_d3.public_id, item_unk.public_id},
        )

        snap_no_unk = select_candidates(
            self.user, CandidateFilter(location_ids=[self.loc_a.public_id], include_unknown_dates=False)
        )
        self.assertEqual(
            {c.item_public_id for c in snap_no_unk.candidates},
            {item_d1.public_id, item_d2.public_id, item_d3.public_id},
        )

        snap_range = select_candidates(
            self.user, CandidateFilter(location_ids=[self.loc_a.public_id], found_from=d1, found_until=d2)
        )
        self.assertFalse(snap_range.effective_filters.include_unknown_dates)
        self.assertEqual({c.item_public_id for c in snap_range.candidates}, {item_d1.public_id, item_d2.public_id})

        snap_range_unk = select_candidates(
            self.user,
            CandidateFilter(
                location_ids=[self.loc_a.public_id], found_from=d2, found_until=d2, include_unknown_dates=True
            ),
        )
        self.assertEqual({c.item_public_id for c in snap_range_unk.candidates}, {item_d2.public_id, item_unk.public_id})

        snap_from = select_candidates(self.user, CandidateFilter(location_ids=[self.loc_a.public_id], found_from=d2))
        self.assertEqual({c.item_public_id for c in snap_from.candidates}, {item_d2.public_id, item_d3.public_id})

        for bad_kwargs in (
            {"found_from": "2026-99-99"},
            {"found_from": today + timedelta(days=1)},
            {"found_until": today + timedelta(days=2)},
            {"found_from": d3, "found_until": d1},
        ):
            with self.assertRaises(InvalidCandidateScopeError):
                select_candidates(self.user, CandidateFilter(location_ids=[self.loc_a.public_id], **bad_kwargs))

    def test_reserved_photo_exception_and_revalidation_exclusions(self):
        today = timezone.localdate()
        item_ok = self._create_listed_item(custody_loc=self.loc_a, found_on=today, desc_en="OK Bag")
        item_exc = self._create_listed_item(
            custody_loc=self.loc_a, found_on=today, desc_en="Sensitive Wallet",
            category=self.cat_wallet, sensitive=True, with_photo=False, photo_exception=True,
        )
        item_res = self._create_listed_item(custody_loc=self.loc_a, found_on=today, desc_en="Reserved Bag")

        claim = claim_services.submit_claim(actor=self.other_user, found_item_id=item_res.pk)
        claim_services.add_claim_evidence(actor=self.other_user, claim_id=claim.pk, statement="Detailed proof")
        verification.start_claim_review(
            actor=self.staff, organization_id=self.org.pk, claim_id=claim.pk, risk_level=VerificationRisk.ORDINARY
        )
        verification.approve_claim(
            actor=self.staff, organization_id=self.org.pk, claim_id=claim.pk, notes="Verified"
        )

        snap = select_candidates(self.user, CandidateFilter(location_ids=[self.loc_a.public_id]))
        by_id = {c.item_public_id: c for c in snap.candidates}
        self.assertEqual(set(by_id), {item_ok.public_id, item_exc.public_id})
        self.assertTrue(by_id[item_exc.public_id].has_photo_exception)
        self.assertEqual(by_id[item_exc.public_id].previews, ())

        snap_repr = repr(snap)
        self.assertNotIn("SN-PRIVATE-999", snap_repr)
        self.assertNotIn("Secret shelf hint", snap_repr)
        self.assertNotIn("Private intake", snap_repr)
        self.assertNotIn(item_ok.images.first().public_derivative.name, snap_repr)

        img = item_ok.images.first()
        image_services.revoke_found_image(
            actor=self.staff, organization_id=self.org.pk, image_id=img.pk
        )
        reval = revalidate_candidates(self.user, snap)
        self.assertEqual({c.item_public_id for c in reval.candidates}, {item_exc.public_id})

        # Organization catalog opt-out during revalidation must exclude/reject cleanly
        self.org2.public_catalog_enabled = False
        self.org2.save(update_fields=["public_catalog_enabled"])
        with self.assertRaises(InvalidCandidateScopeError):
            select_candidates(self.user, CandidateFilter(location_ids=[self.loc_org2.public_id]))
        self.org2.public_catalog_enabled = True
        self.org2.save(update_fields=["public_catalog_enabled"])

        # Scoring-relevant category vocabulary or date mutation must exclude candidate on revalidation
        Category.objects.filter(pk=self.cat_wallet.pk).update(name_en="Modified Wallet")
        reval_mut = revalidate_candidates(self.user, reval)
        self.assertEqual(reval_mut.candidates, ())
        Category.objects.filter(pk=self.cat_wallet.pk).update(name_en="Wallet")

        # Discovery date change on listed item must also exclude candidate on revalidation
        FoundItem.objects.filter(pk=item_exc.pk).update(found_on=today - timedelta(days=1))
        reval_date_mut = revalidate_candidates(self.user, reval)
        self.assertEqual(reval_date_mut.candidates, ())
        FoundItem.objects.filter(pk=item_exc.pk).update(found_on=today)

        # Unpublish item_exc -> revalidate must exclude item_exc too
        rev_exc = item_exc.publication_review
        publication.unpublish(
            actor=self.unassigned_admin,
            organization_id=self.org.pk,
            item_id=item_exc.public_id,
            revision=rev_exc.revision,
            reason="privacy",
        )
        reval2 = revalidate_candidates(self.user, reval)
        self.assertEqual(reval2.candidates, ())

    def test_saved_report_scoping_partial_eligibility_and_explicit_expansion(self):
        today = timezone.localdate()
        item_a = self._create_listed_item(custody_loc=self.loc_a, found_on=today, desc_en="Bag at A")
        item_b = self._create_listed_item(custody_loc=self.loc_b, found_on=today, desc_en="Bag at B")
        item_o2 = self._create_listed_item(
            org=self.org2, custody_loc=self.loc_org2, staff=self.org2_staff, admin=self.org2_admin,
            found_on=today, desc_en="Bag at second org",
        )

        loc_temp = self.org.locations.create(code="temp_loc", name="Temp", public_label="Temp Label")
        report = lost_reports.create_lost_report(
            actor=self.user, category_id=self.cat_bag.pk, description_en="My lost black bag",
            lost_from=today - timedelta(days=2), lost_until=today,
        )
        lost_reports.select_lost_report_location(
            actor=self.user, report_id=report.pk, location_id=self.loc_a.pk, location_hint="Near gate"
        )
        lost_reports.select_lost_report_location(actor=self.user, report_id=report.pk, location_id=loc_temp.pk)
        lost_reports.open_lost_report(actor=self.user, report_id=report.pk)

        loc_temp.is_active = False
        loc_temp.save(update_fields=["is_active"])
        snap = select_candidates(self.user, CandidateFilter(), report_id=report.public_id)
        self.assertEqual([c.item_public_id for c in snap.candidates], [item_a.public_id])
        self.assertEqual(snap.effective_filters.location_ids, (self.loc_a.public_id,))
        self.assertTrue(snap.notices)
        self.assertEqual(report.location_links.count(), 2)

        with self.assertRaises(InvalidCandidateScopeError):
            select_candidates(self.other_user, CandidateFilter(), report_id=report.public_id)

        draft_report = lost_reports.create_lost_report(
            actor=self.user, category_id=self.cat_bag.pk, description_en="Draft report",
        )
        with self.assertRaises(InvalidCandidateScopeError):
            select_candidates(
                self.user, CandidateFilter(location_ids=[self.loc_a.public_id]), report_id=draft_report.public_id
            )

        # Empty/omitted dates on saved report preserve report bounds without accidental widening
        snap_empty_dates = select_candidates(
            self.user, CandidateFilter(found_from="", found_until=""), report_id=report.public_id
        )
        self.assertEqual(snap_empty_dates.effective_filters.found_from, today - timedelta(days=2))
        self.assertEqual(snap_empty_dates.effective_filters.found_until, today)

        # Widening saved-report dates without expanded=True must fail
        with self.assertRaises(InvalidCandidateScopeError):
            select_candidates(
                self.user,
                CandidateFilter(found_from=today - timedelta(days=10), expanded=False),
                report_id=report.public_id,
            )

        # Widening saved-report dates WITH expanded=True succeeds
        snap_wider_date = select_candidates(
            self.user,
            CandidateFilter(found_from=today - timedelta(days=10), expanded=True),
            report_id=report.public_id,
        )
        self.assertEqual(snap_wider_date.effective_filters.found_from, today - timedelta(days=10))

        with self.assertRaises(InvalidCandidateScopeError):
            select_candidates(
                self.user,
                CandidateFilter(location_ids=[self.loc_a.public_id, self.loc_org2.public_id], expanded=False),
                report_id=report.public_id,
            )
        snap_exp = select_candidates(
            self.user,
            CandidateFilter(
                location_ids=[self.loc_a.public_id, self.loc_b.public_id, self.loc_org2.public_id], expanded=True
            ),
            report_id=report.public_id,
        )
        self.assertEqual(
            {c.item_public_id for c in snap_exp.candidates},
            {item_a.public_id, item_b.public_id, item_o2.public_id},
        )

    def test_no_implicit_expansion_on_empty_and_constant_query_count_at_scale(self):
        today = timezone.localdate()
        # Create 300 items as HELD -> PUBLISHED review -> LISTED (satisfying DB trigger)
        created_items = []
        for count_target in (30, 100, 300):
            batch_size = count_target - len(created_items)
            batch_items = FoundItem.objects.bulk_create([
                FoundItem(
                    organization=self.org,
                    category=self.cat_bag,
                    found_location=self.loc_a,
                    custody_location=self.loc_a,
                    found_on=today - timedelta(days=i % 20),
                    received_by=self.staff,
                    received_at=timezone.now(),
                    description_en=f"Intake bag {len(created_items) + i}",
                    status=FoundItem.Status.HELD,
                )
                for i in range(batch_size)
            ])
            PublicationReview.objects.bulk_create([
                PublicationReview(
                    item=item,
                    state=PublicationReview.State.PUBLISHED,
                    sensitive=True,
                    category=self.cat_bag,
                    custody_location=self.loc_a,
                    location_label=self.loc_a.public_label,
                    description_en=f"Published bag {len(created_items) + idx}",
                    description_ml="കറുത്ത ബാഗ്",
                    preview_tokens=[],
                    requested_by=self.staff,
                    decided_by=self.unassigned_admin,
                    exception_by=self.unassigned_admin,
                    exception_reason="privacy",
                    ever_published=True,
                )
                for idx, item in enumerate(batch_items)
            ])
            FoundItem.objects.filter(pk__in=[it.pk for it in batch_items]).update(status=FoundItem.Status.LISTED)
            created_items.extend(batch_items)

            with CaptureQueriesContext(connection) as ctx:
                snap = select_candidates(self.user, CandidateFilter(location_ids=[self.loc_a.public_id]))
            self.assertEqual(len(snap.candidates), count_target)
            self.assertLessEqual(len(ctx), 6, f"Unexpected query count at {count_target}: {len(ctx)}")

        empty_snap = select_candidates(
            self.user,
            CandidateFilter(
                location_ids=[self.loc_a.public_id],
                found_from=date(2020, 1, 1),
                found_until=date(2020, 1, 5),
            ),
        )
        self.assertEqual(empty_snap.candidates, ())
