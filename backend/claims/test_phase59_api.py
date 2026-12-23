import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from inventory.models import FoundItem

from .models import Claim, ClaimStatus, VerificationDecision, VerificationRisk
from .tests import ClaimFixtures, synthetic_png


class Phase59ClaimApiTests(ClaimFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()
        users = get_user_model().objects
        cls.second_staff = users.create_user("second_staff", "second_staff@example.test")
        cls.assign(cls.second_staff, cls.custody)

    def setUp(self):
        self.use_storage()

    def _staff_url(self, suffix, org=None):
        org = org or self.organization
        return f"/api/v1/staff/{org.public_id}/{suffix}"

    def test_owner_claim_evidence_isolation_and_attachment_headers(self):
        self.client.force_login(self.owner)

        # Foreign lost report returns 404
        bad_report = self.client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({
                "found_item": str(self.item.public_id),
                "lost_report": str(self.other_report.public_id),
            }),
            content_type="application/json",
        )
        self.assertEqual(bad_report.status_code, 404)

        # Valid claim with own report
        created = self.client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({
                "found_item": str(self.item.public_id),
                "lost_report": str(self.own_report.public_id),
            }),
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201)
        claim_data = created.json()
        claim_id = claim_data["public_id"]
        self.assertEqual(claim_data["status"], ClaimStatus.SUBMITTED)
        self.assertEqual(claim_data["lost_report"], str(self.own_report.public_id))

        # Duplicate active claim on same item is rejected
        dup = self.client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({"found_item": str(self.item.public_id)}),
            content_type="application/json",
        )
        self.assertEqual(dup.status_code, 400)

        # Competing claimant can still create an independent claim for same item
        competitor_client = Client()
        competitor_client.force_login(self.competitor)
        competing = competitor_client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({"found_item": str(self.item.public_id)}),
            content_type="application/json",
        )
        self.assertEqual(competing.status_code, 201)

        # Invalid attachment format rejected
        bad_file = SimpleUploadedFile("note.txt", b"not an image", content_type="text/plain")
        bad_ev = self.client.post(
            f"/api/v1/owner/claims/{claim_id}/evidence/",
            data={"statement": "Invalid attachment", "source": bad_file},
        )
        self.assertEqual(bad_ev.status_code, 400)

        # Valid text + PNG attachment evidence
        png_bytes = synthetic_png()
        good_file = SimpleUploadedFile("receipt.png", png_bytes, content_type="image/png")
        ev_res = self.client.post(
            f"/api/v1/owner/claims/{claim_id}/evidence/",
            data={"statement": "Engraved inside: ABC-99", "source": good_file},
        )
        self.assertEqual(ev_res.status_code, 201)
        ev_id = ev_res.json()["public_id"]
        self.assertTrue(ev_res.json()["has_attachment"])

        # Owner can download private attachment with octet-stream + nosniff
        att_res = self.client.get(f"/api/v1/owner/claims/{claim_id}/evidence/{ev_id}/attachment/")
        self.assertEqual(att_res.status_code, 200)
        self.assertEqual(att_res["Content-Type"], "application/octet-stream")
        self.assertEqual(att_res["X-Content-Type-Options"], "nosniff")
        self.assertEqual(b"".join(att_res.streaming_content), png_bytes)

        # Competing owner cannot view owner's claim, evidence, or attachment
        self.assertEqual(competitor_client.get(f"/api/v1/owner/claims/{claim_id}/").status_code, 404)
        self.assertEqual(
            competitor_client.get(f"/api/v1/owner/claims/{claim_id}/evidence/{ev_id}/attachment/").status_code,
            404,
        )

        # Unassigned admin & foreign org staff cannot view staff claim or attachment
        for blocked_user in (self.unassigned, self.other_staff, self.destination_staff):
            with self.subTest(user=blocked_user.username):
                blocked_client = Client()
                blocked_client.force_login(blocked_user)
                self.assertEqual(
                    blocked_client.get(self._staff_url(f"claims/{claim_id}/")).status_code,
                    404,
                )
                self.assertEqual(
                    blocked_client.get(self._staff_url(f"claims/{claim_id}/evidence/{ev_id}/attachment/")).status_code,
                    404,
                )

    def test_staff_verification_lifecycle_independent_review_and_revoke(self):
        # Owner submits claim + initial evidence
        self.client.force_login(self.owner)
        claim_id = self.client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({"found_item": str(self.item.public_id)}),
            content_type="application/json",
        ).json()["public_id"]
        ev_res = self.client.post(
            f"/api/v1/owner/claims/{claim_id}/evidence/",
            data=json.dumps({"statement": "Initial clue"}),
            content_type="application/json",
        )
        self.assertEqual(ev_res.status_code, 201)
        ev_id = ev_res.json()["public_id"]

        # Staff queue projection omits claimant and lost_report
        staff1 = Client()
        staff1.force_login(self.staff)
        queue_res = staff1.get(self._staff_url("claims/"))
        self.assertEqual(queue_res.status_code, 200)
        row = queue_res.json()["results"][0]
        self.assertEqual(set(row.keys()), {"public_id", "found_item", "status", "created_at", "updated_at"})

        # Primary reviewer starts elevated verification review
        start_res = staff1.post(
            self._staff_url(f"claims/{claim_id}/verification/start/"),
            data=json.dumps({"risk_level": VerificationRisk.ELEVATED}),
            content_type="application/json",
        )
        self.assertEqual(start_res.status_code, 200)
        self.assertEqual(start_res.json()["status"], ClaimStatus.UNDER_REVIEW)

        # Primary reviewer requests extra evidence; owner sees timestamp only, never staff notes
        req_res = staff1.post(
            self._staff_url(f"claims/{claim_id}/verification/request-evidence/"),
            data=json.dumps({"notes": "Staff internal note: ask for receipt"}),
            content_type="application/json",
        )
        self.assertEqual(req_res.status_code, 200)
        self.assertEqual(req_res.json()["decision"], VerificationDecision.EVIDENCE_REQUESTED)

        owner_reqs = self.client.get(f"/api/v1/owner/claims/{claim_id}/requests/")
        self.assertEqual(owner_reqs.status_code, 200)
        req_rows = owner_reqs.json()["results"]
        self.assertEqual(len(req_rows), 1)
        self.assertEqual(set(req_rows[0].keys()), {"created_at"})

        # Primary reviewer cannot independently verify own primary review (403)
        same_verify = staff1.post(
            self._staff_url(f"claims/{claim_id}/verification/verify-independently/"),
            data=json.dumps({"notes": "Self verify attempt"}),
            content_type="application/json",
        )
        self.assertEqual(same_verify.status_code, 403)

        # Distinct assigned staff records independent verification
        staff2 = Client()
        staff2.force_login(self.second_staff)
        ind_res = staff2.post(
            self._staff_url(f"claims/{claim_id}/verification/verify-independently/"),
            data=json.dumps({"notes": "Second reviewer verified receipt match"}),
            content_type="application/json",
        )
        self.assertEqual(ind_res.status_code, 200)
        self.assertEqual(ind_res.json()["decision"], VerificationDecision.INDEPENDENT_VERIFIED)

        # Owner adds new evidence AFTER independent verification -> stale proof blocks approval
        self.client.post(
            f"/api/v1/owner/claims/{claim_id}/evidence/",
            data=json.dumps({"statement": "Extra photo note added after proof"}),
            content_type="application/json",
        )
        stale_approve = staff1.post(
            self._staff_url(f"claims/{claim_id}/verification/approve/"),
            data=json.dumps({"notes": "Trying with stale proof"}),
            content_type="application/json",
        )
        self.assertEqual(stale_approve.status_code, 400)

        # Fresh independent verification by second reviewer allows approval and atomic reservation
        reverify = staff2.post(
            self._staff_url(f"claims/{claim_id}/verification/verify-independently/"),
            data=json.dumps({"notes": "Verified updated evidence"}),
            content_type="application/json",
        )
        self.assertEqual(reverify.status_code, 200)

        approve_res = staff1.post(
            self._staff_url(f"claims/{claim_id}/verification/approve/"),
            data=json.dumps({"notes": "Approved after second review"}),
            content_type="application/json",
        )
        self.assertEqual(approve_res.status_code, 200)
        self.assertEqual(approve_res.json()["status"], ClaimStatus.APPROVED)

        self.item.refresh_from_db()
        self.assertEqual(self.item.status, FoundItem.Status.RESERVED)
        # Reserved item is immediately excluded from public catalog detail
        self.assertEqual(self.client.get(f"/api/v1/catalog/{self.item.public_id}/").status_code, 404)

        # Revoking approval cancels claim and returns item to HELD custody
        revoke_res = staff1.post(
            self._staff_url(f"claims/{claim_id}/verification/revoke/"),
            data=json.dumps({"notes": "Revoked due to late discrepancy"}),
            content_type="application/json",
        )
        self.assertEqual(revoke_res.status_code, 200)
        self.assertEqual(revoke_res.json()["status"], ClaimStatus.CANCELLED)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, FoundItem.Status.HELD)

        # Logs remain visible to assigned staff with notes + decisions
        logs_res = staff1.get(self._staff_url(f"claims/{claim_id}/verification/"))
        self.assertEqual(logs_res.status_code, 200)
        decisions = [r["decision"] for r in logs_res.json()["results"]]
        self.assertIn(VerificationDecision.REVOKED, decisions)
        self.assertTrue(staff1.get(self._staff_url(f"claims/{claim_id}/evidence/")).status_code == 200)
        self.assertEqual(
            staff1.get(self._staff_url(f"claims/{claim_id}/evidence/{ev_id}/attachment/")).status_code,
            404,
        )


class Phase59ClaimConcurrencyApiTests(ClaimFixtures, TransactionTestCase):
    def test_concurrent_http_approvals_reserve_strictly_once(self):
        self.create_fixtures()
        owner_client = Client()
        owner_client.force_login(self.owner)
        comp_client = Client()
        comp_client.force_login(self.competitor)

        claim_a = owner_client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({"found_item": str(self.item.public_id)}),
            content_type="application/json",
        ).json()["public_id"]
        claim_b = comp_client.post(
            "/api/v1/owner/claims/",
            data=json.dumps({"found_item": str(self.item.public_id)}),
            content_type="application/json",
        ).json()["public_id"]

        owner_client.post(
            f"/api/v1/owner/claims/{claim_a}/evidence/",
            data=json.dumps({"statement": "Owner proof"}),
            content_type="application/json",
        )
        comp_client.post(
            f"/api/v1/owner/claims/{claim_b}/evidence/",
            data=json.dumps({"statement": "Competitor proof"}),
            content_type="application/json",
        )

        staff_client = Client()
        staff_client.force_login(self.staff)
        for cid in (claim_a, claim_b):
            res = staff_client.post(
                f"/api/v1/staff/{self.organization.public_id}/claims/{cid}/verification/start/",
                data=json.dumps({"risk_level": VerificationRisk.ORDINARY}),
                content_type="application/json",
            )
            self.assertEqual(res.status_code, 200)

        barrier = Barrier(2)

        def approve(cid):
            c = Client()
            c.force_login(self.staff)
            barrier.wait(timeout=5)
            try:
                res = c.post(
                    f"/api/v1/staff/{self.organization.public_id}/claims/{cid}/verification/approve/",
                    data=json.dumps({"notes": f"Concurrent approve {cid}"}),
                    content_type="application/json",
                )
                return res.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(approve, [claim_a, claim_b]))

        self.assertEqual(sorted(statuses), [200, 400])
        self.assertEqual(Claim.objects.filter(found_item=self.item, status=ClaimStatus.APPROVED).count(), 1)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, FoundItem.Status.RESERVED)
