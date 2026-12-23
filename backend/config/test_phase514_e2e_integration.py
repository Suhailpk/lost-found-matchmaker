"""Phase 5.14 backend end-to-end security, concurrency, and privacy regression tests.

Fills remaining multi-actor concurrency and cross-boundary integration scenarios
using real PostgreSQL row locks, transactions, and HTTP endpoints without weakening
existing protections or touching persistent development data.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from audit.events import Action
from audit.models import AuditLog
from claims.models import Claim, ClaimStatus, Handover, VerificationRisk
from claims.tests import ClaimFixtures
from inventory.models import FoundItem


class Phase514ConcurrencyAndSecurityTests(ClaimFixtures, TransactionTestCase):
    def _create_approved_claim(self):
        owner_client = Client()
        owner_client.force_login(self.owner)
        res = owner_client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({"found_item": str(self.item.public_id)}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 201)
        claim_id = res.json()["public_id"]

        ev = owner_client.post(
            f"/api/v1/owner/claims/{claim_id}/evidence/",
            data=json.dumps({"statement": "Distinguishing tag inside compartment"}),
            content_type="application/json",
        )
        self.assertEqual(ev.status_code, 201)

        staff_client = Client()
        staff_client.force_login(self.staff)
        self.assertEqual(
            staff_client.post(
                f"/api/v1/staff/{self.organization.public_id}/claims/{claim_id}/verification/start/",
                data=json.dumps({"risk_level": VerificationRisk.ORDINARY}),
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(
            staff_client.post(
                f"/api/v1/staff/{self.organization.public_id}/claims/{claim_id}/verification/approve/",
                data=json.dumps({"notes": "Verified tag"}),
                content_type="application/json",
            ).status_code,
            200,
        )
        return claim_id

    def test_concurrent_http_custody_transfers_preserve_consistent_location(self):
        self.create_fixtures()
        users = get_user_model().objects
        third_site = self.organization.locations.create(
            code="annex-c", name="Annex C", public_label="Annex C", is_active=True,
        )
        staff_a = users.create_user("tx_staff_a", "tx_staff_a@example.test")
        staff_b = users.create_user("tx_staff_b", "tx_staff_b@example.test")
        for su in (staff_a, staff_b):
            m = self.assign(su, self.custody).membership
            for loc in (self.destination, third_site):
                self.organization.staff_location_assignments.create(membership=m, location=loc)

        held = FoundItem.objects.create(
            organization=self.organization,
            custody_location=self.custody,
            found_location=self.custody,
            category=self.category,
            description_en="Held brass key",
            received_by=staff_a,
            received_at=timezone.now(),
        )

        barrier = Barrier(2)

        def run_transfer(args):
            actor, dest = args
            client = Client()
            client.force_login(actor)
            barrier.wait(timeout=5)
            try:
                res = client.post(
                    f"/api/v1/staff/{self.organization.public_id}/items/{held.public_id}/transfer/",
                    data=json.dumps({"destination": str(dest.public_id)}),
                    content_type="application/json",
                )
                return res.status_code, str(dest.public_id)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(run_transfer, [(staff_a, self.destination), (staff_b, third_site)]))

        # Row-level locking serializes concurrent transfers: first succeeds at custody,
        # second loses scope/source or sees updated site cleanly without partial state.
        statuses = sorted(code for code, _ in outcomes)
        self.assertIn(200, statuses)
        held.refresh_from_db()
        self.assertEqual(held.status, FoundItem.Status.HELD)
        self.assertIn(held.custody_location_id, [self.destination.pk, third_site.pk])
        self.assertEqual(AuditLog.objects.filter(action=Action.FOUND_ITEM_CUSTODY_TRANSFERRED).count(), 1)

    def test_concurrent_http_handover_scheduling_allows_single_active_pickup(self):
        self.create_fixtures()
        users = get_user_model().objects
        staff_b = users.create_user("sched_staff_b", "sched_staff_b@example.test")
        self.assign(staff_b, self.custody)

        claim_id = self._create_approved_claim()
        barrier = Barrier(2)

        def run_schedule(actor):
            client = Client()
            client.force_login(actor)
            barrier.wait(timeout=5)
            try:
                res = client.post(
                    f"/api/v1/staff/{self.organization.public_id}/claims/{claim_id}/schedule-pickup/",
                    data=json.dumps({"scheduled_for": (timezone.now() + timedelta(hours=2)).isoformat()}),
                    content_type="application/json",
                )
                return res.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(run_schedule, [self.staff, staff_b]))

        self.assertEqual(statuses, [201, 400])
        self.assertEqual(
            Handover.objects.filter(claim__public_id=claim_id, status=Handover.Status.SCHEDULED).count(),
            1,
        )

    def test_concurrent_http_handover_cancellation_is_consistent(self):
        self.create_fixtures()
        users = get_user_model().objects
        staff_b = users.create_user("cancel_staff_b", "cancel_staff_b@example.test")
        self.assign(staff_b, self.custody)

        claim_id = self._create_approved_claim()
        sc = Client()
        sc.force_login(self.staff)
        pickup_id = sc.post(
            f"/api/v1/staff/{self.organization.public_id}/claims/{claim_id}/schedule-pickup/",
            data=json.dumps({"scheduled_for": None}),
            content_type="application/json",
        ).json()["public_id"]

        barrier = Barrier(2)

        def run_cancel(actor):
            client = Client()
            client.force_login(actor)
            barrier.wait(timeout=5)
            try:
                res = client.post(
                    f"/api/v1/staff/{self.organization.public_id}/pickups/{pickup_id}/cancel/",
                    data=json.dumps({"clear_approval": False, "notes": "Concurrent cancel"}),
                    content_type="application/json",
                )
                return res.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(run_cancel, [self.staff, staff_b]))

        # Atomic transaction resolves strictly without 5xx: either both 200 idempotently or 200 + 400 conflict.
        self.assertTrue(all(s in (200, 400) for s in statuses))
        self.assertIn(200, statuses)
        pickup = Handover.objects.get(public_id=pickup_id)
        self.assertEqual(pickup.status, Handover.Status.CANCELLED)
        claim = Claim.objects.get(public_id=claim_id)
        self.assertEqual(claim.status, ClaimStatus.APPROVED)

    def test_concurrent_matching_requests_respect_admission_and_cleanup_temp_dirs(self):
        self.create_fixtures()
        self.use_storage()
        temp_root = self.root / "matching-tmp-514"
        temp_root.mkdir(parents=True, exist_ok=True)
        with override_settings(
            DEBUG=True,
            MATCHING_API_ENABLED=True,
            MATCHING_ALLOW_PROVISIONAL_POLICY=True,
            MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=True,
            MATCHING_QUERY_TEMP_ROOT=temp_root,
            MATCHING_RATE_LIMIT_PER_ACCOUNT=10,
            MATCHING_RATE_LIMIT_PER_IP=40,
        ):
            barrier = Barrier(2)

            def run_search(actor):
                client = Client()
                client.force_login(actor)
                barrier.wait(timeout=5)
                try:
                    res = client.post(
                        "/api/v1/matching/search/",
                        data=json.dumps({
                            "mode": "text",
                            "query_text": "leather bag",
                            "location_ids": [str(self.custody.public_id)],
                        }),
                        content_type="application/json",
                    )
                    return res.status_code
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=2) as pool:
                statuses = list(pool.map(run_search, [self.owner, self.competitor]))

            # All concurrent text searches complete deterministically or hit bounded 429/503 without 5xx
            for status in statuses:
                self.assertIn(status, (200, 429, 503))
            # Ephemeral matching spool stays clean
            self.assertEqual(list(temp_root.iterdir()), [])

    def test_csrf_rejection_and_malformed_evidence_leave_zero_residual_files(self):
        self.create_fixtures()
        self.use_storage()
        storage_root = self.root
        owner_client = Client(enforce_csrf_checks=True)
        owner_client.force_login(self.owner)

        # Missing CSRF rejected on protected claim creation
        no_csrf = owner_client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({"found_item": str(self.item.public_id)}),
            content_type="application/json",
        )
        self.assertEqual(no_csrf.status_code, 403)

        # Obtain valid CSRF and create claim
        csrf = owner_client.get("/api/v1/auth/csrf/").json()["csrf_token"]
        claim_res = owner_client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({"found_item": str(self.item.public_id)}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(claim_res.status_code, 201)
        claim_id = claim_res.json()["public_id"]

        # Malicious filename / fake JPEG signature must reject cleanly without leaking storage path or keeping files
        fake_img = SimpleUploadedFile("../../evil.jpg", b"\xff\xd8\xff\xe0INVALID_BODY", content_type="image/jpeg")
        bad_ev = owner_client.post(
            f"/api/v1/owner/claims/{claim_id}/evidence/",
            data={"statement": "", "source": fake_img},
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(bad_ev.status_code, 400)
        self.assertNotIn(str(storage_root), bad_ev.content.decode("utf-8", errors="ignore"))
        self.assertEqual([p for p in storage_root.rglob("*") if p.is_file()], [])
