import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from audit.events import Action
from audit.models import AuditLog
from inventory.authorization import public_found_items
from inventory.lost_reports import open_lost_report, select_lost_report_location
from inventory.models import FoundItem, LostReport
from matching.candidates import CandidateFilter, select_candidates

from .models import ClaimStatus, Handover, VerificationRisk
from .tests import ClaimFixtures


class Phase510CustodyAndHandoverApiTests(ClaimFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()
        users = get_user_model().objects
        cls.both_sites_staff = users.create_user("both_sites", "both_sites@example.test")
        both_assignment = cls.assign(cls.both_sites_staff, cls.custody)
        cls.organization.staff_location_assignments.create(
            membership=both_assignment.membership,
            location=cls.destination,
        )
        cls.second_custody_staff = users.create_user("second_custody", "second_custody@example.test")
        cls.assign(cls.second_custody_staff, cls.custody)

    def _staff_url(self, suffix, org=None):
        org = org or self.organization
        return f"/api/v1/staff/{org.public_id}/{suffix}"

    def _create_approved_claim_with_report(self):
        select_lost_report_location(
            actor=self.owner, report_id=self.own_report.pk, location_id=self.custody.pk,
        )
        open_lost_report(actor=self.owner, report_id=self.own_report.pk)
        owner_client = Client()
        owner_client.force_login(self.owner)
        claim_id = owner_client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({
                "found_item": str(self.item.public_id),
                "lost_report": str(self.own_report.public_id),
            }),
            content_type="application/json",
        ).json()["public_id"]
        owner_client.post(
            f"/api/v1/owner/claims/{claim_id}/evidence/",
            data=json.dumps({"statement": "Owner secret engraving"}),
            content_type="application/json",
        )

        # Competing claimant submits live claim
        comp_client = Client()
        comp_client.force_login(self.competitor)
        comp_claim_id = comp_client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({"found_item": str(self.item.public_id)}),
            content_type="application/json",
        ).json()["public_id"]

        staff_client = Client()
        staff_client.force_login(self.staff)
        staff_client.post(
            self._staff_url(f"claims/{claim_id}/verification/start/"),
            data=json.dumps({"risk_level": VerificationRisk.ORDINARY}),
            content_type="application/json",
        )
        staff_client.post(
            self._staff_url(f"claims/{claim_id}/verification/approve/"),
            data=json.dumps({"notes": "Verified markings"}),
            content_type="application/json",
        )
        return claim_id, comp_claim_id, owner_client, comp_client, staff_client

    def test_custody_transfer_authorization_and_status_guards(self):
        # Create a held item at self.custody
        held_item = FoundItem.objects.create(
            organization=self.organization,
            custody_location=self.custody,
            category=self.category,
            description_en="Held keychain",
            found_location_hint="Lobby desk",
            received_by=self.staff,
            received_at=timezone.now(),
        )

        # Unassigned at destination cannot transfer (404 from site lookup)
        staff_only_custody = Client()
        staff_only_custody.force_login(self.staff)
        unassigned_res = staff_only_custody.post(
            self._staff_url(f"items/{held_item.public_id}/transfer/"),
            data=json.dumps({"destination": str(self.destination.public_id)}),
            content_type="application/json",
        )
        self.assertEqual(unassigned_res.status_code, 404)

        # Foreign organization destination or inactive destination denied (404)
        both_client = Client()
        both_client.force_login(self.both_sites_staff)
        foreign_res = both_client.post(
            self._staff_url(f"items/{held_item.public_id}/transfer/"),
            data=json.dumps({"destination": str(self.other_location.public_id)}),
            content_type="application/json",
        )
        self.assertEqual(foreign_res.status_code, 404)

        self.destination.is_active = False
        self.destination.save(update_fields=["is_active"])
        inactive_res = both_client.post(
            self._staff_url(f"items/{held_item.public_id}/transfer/"),
            data=json.dumps({"destination": str(self.destination.public_id)}),
            content_type="application/json",
        )
        self.assertEqual(inactive_res.status_code, 404)
        self.destination.is_active = True
        self.destination.save(update_fields=["is_active"])

        # Listed item cannot be transferred (400)
        listed_res = both_client.post(
            self._staff_url(f"items/{self.item.public_id}/transfer/"),
            data=json.dumps({"destination": str(self.destination.public_id)}),
            content_type="application/json",
        )
        self.assertEqual(listed_res.status_code, 400)

        # Authorized held transfer succeeds and records audit
        ok_res = both_client.post(
            self._staff_url(f"items/{held_item.public_id}/transfer/"),
            data=json.dumps({"destination": str(self.destination.public_id)}),
            content_type="application/json",
        )
        self.assertEqual(ok_res.status_code, 200)
        self.assertEqual(ok_res.json()["custody_location"], str(self.destination.public_id))
        self.assertTrue(
            AuditLog.objects.filter(
                action=Action.FOUND_ITEM_CUSTODY_TRANSFERRED,
                subject_id=held_item.pk,
            ).exists()
        )

    def test_scheduling_cancellation_rescheduling_completion_and_isolation(self):
        claim_id, comp_claim_id, owner_client, comp_client, staff_client = (
            self._create_approved_claim_with_report()
        )

        # Schedule with timezone-aware future timestamp
        future_iso = (timezone.now() + timedelta(hours=3)).isoformat()
        sched_res = staff_client.post(
            self._staff_url(f"claims/{claim_id}/schedule-pickup/"),
            data=json.dumps({"scheduled_for": future_iso}),
            content_type="application/json",
        )
        self.assertEqual(sched_res.status_code, 201)
        pickup_1 = sched_res.json()
        self.assertEqual(pickup_1["status"], Handover.Status.SCHEDULED)
        self.assertNotIn("confirmation_reference", pickup_1)

        # Duplicate scheduling on same item fails (400)
        dup_sched = staff_client.post(
            self._staff_url(f"claims/{claim_id}/schedule-pickup/"),
            data=json.dumps({"scheduled_for": None}),
            content_type="application/json",
        )
        self.assertEqual(dup_sched.status_code, 400)

        # Owner sees their pickup; competitor & foreign staff do not
        owner_pickups = owner_client.get("/api/v1/owner/pickups/")
        self.assertEqual(owner_pickups.status_code, 200)
        self.assertEqual(owner_pickups.json()["count"], 1)
        self.assertEqual(owner_pickups.json()["results"][0]["public_id"], pickup_1["public_id"])
        self.assertEqual(comp_client.get("/api/v1/owner/pickups/").json()["count"], 0)

        other_c = Client()
        other_c.force_login(self.other_staff)
        self.assertIn(other_c.get(self._staff_url("pickups/")).status_code, (403, 404))
        self.assertIn(
            other_c.post(
                self._staff_url(f"pickups/{pickup_1['public_id']}/complete/"),
                data=json.dumps({
                    "recipient_confirmed": True,
                    "acknowledged": True,
                    "observed_risk": VerificationRisk.ORDINARY,
                }),
                content_type="application/json",
            ).status_code,
            (403, 404),
        )

        for blocked in (self.unassigned, self.destination_staff):
            bc = Client()
            bc.force_login(blocked)
            list_res = bc.get(self._staff_url("pickups/"))
            self.assertEqual(list_res.status_code, 200)
            self.assertEqual(list_res.json()["count"], 0)
            self.assertEqual(
                bc.post(
                    self._staff_url(f"pickups/{pickup_1['public_id']}/complete/"),
                    data=json.dumps({
                        "recipient_confirmed": True,
                        "acknowledged": True,
                        "observed_risk": VerificationRisk.ORDINARY,
                    }),
                    content_type="application/json",
                ).status_code,
                404,
            )

        # Cancel WITHOUT clearing approval -> allows rescheduling
        cancel_res = staff_client.post(
            self._staff_url(f"pickups/{pickup_1['public_id']}/cancel/"),
            data=json.dumps({"clear_approval": False, "notes": "Reschedule request"}),
            content_type="application/json",
        )
        self.assertEqual(cancel_res.status_code, 200)
        self.assertEqual(cancel_res.json()["status"], Handover.Status.CANCELLED)

        # Reschedule with scheduled_for=None (immediate)
        resched = staff_client.post(
            self._staff_url(f"claims/{claim_id}/schedule-pickup/"),
            data=json.dumps({"scheduled_for": None}),
            content_type="application/json",
        )
        self.assertEqual(resched.status_code, 201)
        pickup_2_id = resched.json()["public_id"]

        # Release guardrails: missing confirmation, non-bool, elevated observed risk
        for bad_payload in (
            {"recipient_confirmed": False, "acknowledged": True, "observed_risk": VerificationRisk.ORDINARY},
            {"recipient_confirmed": True, "acknowledged": False, "observed_risk": VerificationRisk.ORDINARY},
            {"recipient_confirmed": True, "acknowledged": True, "observed_risk": VerificationRisk.ELEVATED},
        ):
            bad_complete = staff_client.post(
                self._staff_url(f"pickups/{pickup_2_id}/complete/"),
                data=json.dumps(bad_payload),
                content_type="application/json",
            )
            self.assertEqual(bad_complete.status_code, 400)

        # Revoked assignment denied during completion (404)
        self.assignment.is_active = False
        self.assignment.save(update_fields=["is_active"])
        revoked_complete = staff_client.post(
            self._staff_url(f"pickups/{pickup_2_id}/complete/"),
            data=json.dumps({
                "recipient_confirmed": True,
                "acknowledged": True,
                "observed_risk": VerificationRisk.ORDINARY,
            }),
            content_type="application/json",
        )
        self.assertEqual(revoked_complete.status_code, 404)
        self.assignment.is_active = True
        self.assignment.save(update_fields=["is_active"])

        # Complete handover atomically with resolve_linked_report=True
        done_res = staff_client.post(
            self._staff_url(f"pickups/{pickup_2_id}/complete/"),
            data=json.dumps({
                "recipient_confirmed": True,
                "acknowledged": True,
                "observed_risk": VerificationRisk.ORDINARY,
                "resolve_linked_report": True,
            }),
            content_type="application/json",
        )
        self.assertEqual(done_res.status_code, 200)
        self.assertEqual(done_res.json()["status"], Handover.Status.COMPLETED)
        self.assertIsNotNone(done_res.json()["completed_at"])

        # Repeat completion is idempotent (same timestamp, one audit event)
        repeat_res = staff_client.post(
            self._staff_url(f"pickups/{pickup_2_id}/complete/"),
            data=json.dumps({
                "recipient_confirmed": True,
                "acknowledged": True,
                "observed_risk": VerificationRisk.ORDINARY,
                "resolve_linked_report": True,
            }),
            content_type="application/json",
        )
        self.assertEqual(repeat_res.status_code, 200)
        self.assertEqual(repeat_res.json()["completed_at"], done_res.json()["completed_at"])
        self.assertEqual(AuditLog.objects.filter(action=Action.HANDOVER_COMPLETED).count(), 1)

        # Verify item RETURNED, claim FULFILLED, competitor EXPIRED, linked report RESOLVED
        self.item.refresh_from_db()
        self.own_report.refresh_from_db()
        self.assertEqual(self.item.status, FoundItem.Status.RETURNED)
        self.assertEqual(self.own_report.status, LostReport.Status.RESOLVED)
        self.assertEqual(
            owner_client.get(f"/api/v1/owner/claims/{claim_id}/").json()["status"],
            ClaimStatus.FULFILLED,
        )
        self.assertEqual(
            comp_client.get(f"/api/v1/owner/claims/{comp_claim_id}/").json()["status"],
            ClaimStatus.EXPIRED,
        )
        # Returned item is excluded from public catalog and AI matching eligibility
        self.assertFalse(public_found_items().filter(pk=self.item.pk).exists())
        self.assertEqual(owner_client.get(f"/api/v1/catalog/{self.item.public_id}/").status_code, 404)
        snapshot = select_candidates(
            self.owner,
            CandidateFilter(location_ids=[str(self.custody.public_id)]),
        )
        self.assertFalse(
            any(c.item_public_id == self.item.public_id for c in snapshot.candidates)
        )

    def test_cancel_with_clear_approval_returns_item_to_held(self):
        claim_id, _, _, _, staff_client = self._create_approved_claim_with_report()
        pickup_id = staff_client.post(
            self._staff_url(f"claims/{claim_id}/schedule-pickup/"),
            data=json.dumps({"scheduled_for": None}),
            content_type="application/json",
        ).json()["public_id"]

        res = staff_client.post(
            self._staff_url(f"pickups/{pickup_id}/cancel/"),
            data=json.dumps({"clear_approval": True, "notes": "Approval withdrawn"}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], Handover.Status.CANCELLED)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, FoundItem.Status.HELD)
        self.assertEqual(
            staff_client.get(self._staff_url(f"claims/{claim_id}/")).json()["status"],
            ClaimStatus.CANCELLED,
        )


class Phase510ConcurrentHandoverApiTests(ClaimFixtures, TransactionTestCase):
    def test_concurrent_http_pickup_completion_creates_single_recovery(self):
        self.create_fixtures()
        users = get_user_model().objects
        second_staff = users.create_user("second_custody", "second_custody@example.test")
        self.assign(second_staff, self.custody)

        owner_c = Client()
        owner_c.force_login(self.owner)
        claim_id = owner_c.post(
            "/api/v1/owner/claims/",
            data=json.dumps({"found_item": str(self.item.public_id)}),
            content_type="application/json",
        ).json()["public_id"]
        owner_c.post(
            f"/api/v1/owner/claims/{claim_id}/evidence/",
            data=json.dumps({"statement": "Owner identifier"}),
            content_type="application/json",
        )

        staff_c = Client()
        staff_c.force_login(self.staff)
        staff_c.post(
            f"/api/v1/staff/{self.organization.public_id}/claims/{claim_id}/verification/start/",
            data=json.dumps({"risk_level": VerificationRisk.ORDINARY}),
            content_type="application/json",
        )
        staff_c.post(
            f"/api/v1/staff/{self.organization.public_id}/claims/{claim_id}/verification/approve/",
            data=json.dumps({"notes": "Verified"}),
            content_type="application/json",
        )
        pickup_id = staff_c.post(
            f"/api/v1/staff/{self.organization.public_id}/claims/{claim_id}/schedule-pickup/",
            data=json.dumps({"scheduled_for": None}),
            content_type="application/json",
        ).json()["public_id"]

        barrier = Barrier(2)

        def finish_pickup(user):
            c = Client()
            c.force_login(user)
            barrier.wait(timeout=5)
            try:
                res = c.post(
                    f"/api/v1/staff/{self.organization.public_id}/pickups/{pickup_id}/complete/",
                    data=json.dumps({
                        "recipient_confirmed": True,
                        "acknowledged": True,
                        "observed_risk": VerificationRisk.ORDINARY,
                    }),
                    content_type="application/json",
                )
                return res.status_code, res.json()["completed_at"]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(finish_pickup, [self.staff, second_staff]))

        self.assertEqual([r[0] for r in results], [200, 200])
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(Handover.objects.filter(status=Handover.Status.COMPLETED).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action=Action.HANDOVER_COMPLETED).count(), 1)
