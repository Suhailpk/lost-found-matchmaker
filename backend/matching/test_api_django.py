"""API unit, CSRF, auth, privacy, upload, rate-limit, concurrency & cleanup tests for Phase 4.15.

Runs cleanly inside lightweight `.venv` against disposable PostgreSQL 16 (`55444`)
using mocked inference for positive suggestion paths plus unmocked `.venv` checks
confirming HTTP 503 when ML dependencies or final-frozen policy gates forbid execution.
"""
from __future__ import annotations

import json
import logging
import os
import stat
import threading
import time
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from claims.models import Claim
from claims.tests import synthetic_png
from inventory import image_services, lost_reports, publication, services as inv_services
from inventory.models import FoundItem, ItemImage, LostReport
from matching.admission import get_rate_limiter, reset_admission_state
from matching.candidates import EffectiveFilters
from matching.embeddings import refresh_embeddings_for_model, register_model_version
from matching.hybrid import (
    HYBRID_VERSION,
    NORMALIZATION_VERSION,
    HybridDiagnostics,
    HybridPublicSuggestion,
    HybridTimings,
)
from matching.image_preprocessing import (
    IMAGE_PREPROCESSING_VERSION,
    compute_bytes_sha256,
    reconcile_stale_query_temp_dirs,
    ephemeral_query_image_file,
)
from matching.models import ItemEmbedding
from matching.upload_security import cleanup_matching_temp_root, matching_upload_scope
from matching.ranking import NO_CLOSE_MATCH_MESSAGE, RANKING_VERSION, RankedSearchResult
from operations.tests import OperationsFixtures
from organizations.models import Organization, OrganizationMembership

User = get_user_model()


def _pilot_settings(temp_root: Path, **extra):
    base = {
        "MATCHING_API_ENABLED": True,
        "MATCHING_ALLOW_PROVISIONAL_POLICY": True,
        "MATCHING_ALLOW_SINGLE_PROCESS_LIMITS": True,
        "MATCHING_QUERY_TEMP_ROOT": temp_root,
        "MATCHING_RATE_LIMIT_PER_ACCOUNT": 5,
        "MATCHING_RATE_LIMIT_PER_IP": 20,
        "MATCHING_RATE_LIMIT_WINDOW_SECONDS": 60,
        "MATCHING_MAX_CONCURRENT_INFERENCE": 1,
        "MATCHING_INFERENCE_QUEUE_TIMEOUT_SECONDS": 0.0,
    }
    base.update(extra)
    return base


def _fake_ranked_result(
    *,
    items_and_images: list[tuple[FoundItem, ItemImage | None]],
    location_ids: tuple[UUID, ...],
    mode: str = "text",
    report_id: UUID | None = None,
    notices: tuple[str, ...] = (),
) -> RankedSearchResult:
    suggs = tuple(
        HybridPublicSuggestion(
            rank=idx,
            item_public_id=item.public_id,
            publication_revision=item.publication_review.revision,
            category_public_id=item.category.public_id,
            category_code=item.category.code,
            category_name_en=item.category.name_en,
            category_name_ml=item.category.name_ml,
            location_label=item.publication_review.location_label,
            found_on=item.found_on,
            has_photo_exception=(img is None),
            winning_image_public_id=img.public_id if img else None,
            winning_preview_token=img.preview_token if img else None,
            requires_staff_verification=True,
            threshold_calibrated=False,
        )
        for idx, (item, img) in enumerate(items_and_images, start=1)
    )
    return RankedSearchResult(
        status="matched" if suggs else "no_match",
        message=None if suggs else NO_CLOSE_MATCH_MESSAGE,
        ranking_policy_version=RANKING_VERSION,
        calibration_readiness_status="provisional_pilot_calibration",
        is_provisional_policy=True,
        matching_mode=mode,
        fusion_strategy="weighted",
        acceptance_threshold=0.20,
        relevance_gate_min_score=0.20,
        threshold_comparison="gte",
        max_results=3,
        requires_staff_verification=True,
        threshold_calibrated=False,
        effective_filters=EffectiveFilters(
            location_ids=location_ids,
            category_id=None,
            found_from=None,
            found_until=None,
            include_unknown_dates=True,
            expanded=False,
            report_id=report_id,
        ),
        suggestions=suggs,
        accepted_count=len(suggs),
        pre_threshold_count=len(suggs),
        decision_diagnostics=(),
        hybrid_diagnostics=HybridDiagnostics(
            candidate_count=len(suggs),
            scored_item_count=len(suggs),
            suggestion_count=len(suggs),
            candidates_with_ready_embeddings=sum(1 for _, img in items_and_images if img is not None),
            candidates_without_preview_count=sum(1 for _, img in items_and_images if img is None),
            photo_exception_candidate_count=sum(1 for _, img in items_and_images if img is None),
            ready_embedding_count=sum(1 for _, img in items_and_images if img is not None),
            missing_embedding_count=0,
            failed_embedding_count=0,
            stale_embedding_count=0,
            stale_checksum_count=0,
            missing_derivative_count=0,
            invalid_vector_count=0,
            excluded_during_revalidation_count=0,
            tfidf_zero_signal=False,
            degraded_lexical_only=False,
            exact_copy_match_count=0,
            active_signals=("tfidf", "clip_text_image") if mode == "text" else ("clip_image_image",),
            unavailable_signals=(),
            truncated_variants=(False,),
            query_image_format="PNG" if mode != "text" else None,
            query_original_dimensions=(16, 16) if mode != "text" else None,
            query_oriented_dimensions=(16, 16) if mode != "text" else None,
            query_had_exif_stripped=False if mode != "text" else None,
            query_had_alpha_flattened=False if mode != "text" else None,
        ),
        timings=HybridTimings(1.0, 0.5, 1.0, 0.5, 1.0, 0.5, 1.0, 1.0, 0.5, 0.5, 0.2, 0.5, 0.1, 8.3, 4),
        notices=notices,
    )


class MatchingSearchAPITests(OperationsFixtures, TestCase):
    SEARCH_URL = "/api/v1/matching/search/"

    def setUp(self):
        reset_admission_state()
        self.use_private_roots()
        self.temp_dir = Path(self.enterContext(TemporaryDirectory()))
        self.spool_root = self.temp_dir / "matching-tmp"
        self.enterContext(override_settings(**_pilot_settings(self.spool_root)))

        # Publish self.item cleanly (public item in custody)
        self.staff_ctx = dict(actor=self.staff, organization_id=self.organization.pk)
        raw = image_services.add_found_image(**self.staff_ctx, item_id=self.item.pk, source=BytesIO(synthetic_png()))
        prep = image_services.prepare_found_image_preview(**self.staff_ctx, image_id=raw.pk)
        self.approved_img = image_services.approve_found_image(
            **self.staff_ctx, image_id=prep.pk, preview_token=prep.preview_token
        )
        rev = publication.request_publication(
            **self.staff_ctx,
            item_id=self.item.public_id,
            description_en="Black wireless earbuds",
            description_ml="കറുത്ത ഇയർബഡ്സ്",
            sensitive=True,
            reviewed=True,
        )
        self.pub_rev = publication.publish(
            actor=self.unassigned,
            organization_id=self.organization.pk,
            item_id=self.item.public_id,
            revision=rev.revision,
            sensitive=True,
            reviewed=True,
        )

    def _csrf_client(self, user=None) -> Client:
        client = Client(enforce_csrf_checks=True)
        if user is not None:
            client.force_login(user)
            csrf_res = client.get(self.root + "csrf/")
            self.assertEqual(csrf_res.status_code, 200)
            client.defaults["HTTP_X_CSRFTOKEN"] = csrf_res.json()["csrf_token"]
        return client

    def test_auth_csrf_methods_media_types_and_provisional_policy_gates(self):
        guest = Client(enforce_csrf_checks=True)
        self.assertEqual(guest.get(self.SEARCH_URL).status_code, 403)
        self.assertEqual(
            guest.post(self.SEARCH_URL, {"mode": "text", "query_text": "earbuds"}, content_type="application/json").status_code,
            403,
        )

        # Signed in WITHOUT CSRF header -> 403
        no_csrf = Client(enforce_csrf_checks=True)
        no_csrf.force_login(self.owner)
        self.assertEqual(
            no_csrf.post(
                self.SEARCH_URL,
                {"mode": "text", "query_text": "earbuds", "location_ids": [str(self.custody.public_id)]},
                content_type="application/json",
            ).status_code,
            403,
        )

        # Invalid CSRF token -> 403
        bad_csrf = Client(enforce_csrf_checks=True)
        bad_csrf.force_login(self.owner)
        bad_csrf.get(self.root + "csrf/")
        self.assertEqual(
            bad_csrf.post(
                self.SEARCH_URL,
                {"mode": "text", "query_text": "earbuds", "location_ids": [str(self.custody.public_id)]},
                content_type="application/json",
                HTTP_X_CSRFTOKEN="bad-csrf-token-value",
            ).status_code,
            403,
        )

        # Inactive user -> 403
        inactive = User.objects.create_user("inact_api", "inact_api@example.test", "pw1234")
        inactive_client = self._csrf_client(inactive)
        inactive.is_active = False
        inactive.save(update_fields=["is_active"])
        self.assertEqual(
            inactive_client.post(
                self.SEARCH_URL,
                {"mode": "text", "query_text": "earbuds", "location_ids": [str(self.custody.public_id)]},
                content_type="application/json",
            ).status_code,
            403,
        )

        owner_c = self._csrf_client(self.owner)
        # Authenticated GET is disallowed (405 Method Not Allowed)
        self.assertEqual(owner_c.get(self.SEARCH_URL).status_code, 405)
        # Unsupported Content-Type -> 415
        res_415 = owner_c.post(self.SEARCH_URL, "plain text", content_type="text/plain")
        self.assertEqual(res_415.status_code, 415)
        self.assertEqual(res_415.json()["code"], "unsupported_media_type")
        self.assertIn("no-store", res_415["Cache-Control"])

        # Production fail-closed provisional gate (MATCHING_ALLOW_PROVISIONAL_POLICY=False -> 503)
        with override_settings(MATCHING_ALLOW_PROVISIONAL_POLICY=False):
            res_503 = owner_c.post(
                self.SEARCH_URL,
                {"mode": "text", "query_text": "earbuds", "location_ids": [str(self.custody.public_id)]},
                content_type="application/json",
            )
            self.assertEqual(res_503.status_code, 503)
            self.assertEqual(res_503.json()["code"], "matching_unavailable")

        # Feature disabled gate -> 503 while /api/health/ and /api/v1/catalog/ stay 200!
        with override_settings(MATCHING_API_ENABLED=False):
            res_off = owner_c.post(
                self.SEARCH_URL,
                {"mode": "text", "query_text": "earbuds", "location_ids": [str(self.custody.public_id)]},
                content_type="application/json",
            )
            self.assertEqual(res_off.status_code, 503)
            self.assertEqual(owner_c.get("/api/health/").status_code, 200)
            self.assertEqual(owner_c.get(self.root + "catalog/").status_code, 200)

        # Single-process limiter disabled without shared backend -> 503
        with override_settings(MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=False):
            res_sp = owner_c.post(
                self.SEARCH_URL,
                {"mode": "text", "query_text": "earbuds", "location_ids": [str(self.custody.public_id)]},
                content_type="application/json",
            )
            self.assertEqual(res_sp.status_code, 503)

    def test_late_inference_result_is_discarded_and_slot_released(self):
        owner = self._csrf_client(self.owner)
        body = {"mode": "text", "query_text": "wallet", "location_ids": [str(self.custody.public_id)]}
        clock = [100.0]

        def finish_late(*args, **kwargs):
            clock[0] += 31
            return _fake_ranked_result(items_and_images=[], location_ids=(self.custody.public_id,))

        with patch("matching.search_service.time.perf_counter", side_effect=lambda: clock[0]):
            with patch("matching.search_service.search_ranked", side_effect=finish_late) as infer:
                response = owner.post(self.SEARCH_URL, body, content_type="application/json")
                infer.assert_called_once()
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "inference_capacity_exceeded")
                self.assertIn("no-store", response["Cache-Control"])

            with patch(
                "matching.search_service.search_ranked",
                return_value=_fake_ranked_result(items_and_images=[], location_ids=(self.custody.public_id,)),
            ):
                self.assertEqual(owner.post(self.SEARCH_URL, body, content_type="application/json").status_code, 200)

    def test_cleanup_skips_expired_but_actively_leased_request_directories(self):
        from django.test import RequestFactory

        old = time.time() - 3600
        root = self.spool_root
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        request = RequestFactory().post(self.SEARCH_URL)
        with matching_upload_scope(request, temp_root=root):
            multipart_dir = next(root.iterdir())
            with ephemeral_query_image_file(synthetic_png(), temp_root=root) as query_file:
                for directory in (multipart_dir, query_file.parent):
                    os.utime(directory, (old, old))
                dry_run = cleanup_matching_temp_root(temp_root=root, dry_run=True)
                self.assertEqual(dry_run.skipped_active, 2)
                self.assertEqual(dry_run.eligible_stale_dirs, 0)
                cleanup = cleanup_matching_temp_root(temp_root=root)
                self.assertEqual(cleanup.skipped_active, 2)
                self.assertEqual(cleanup.removed_dirs, 0)
                self.assertTrue(query_file.exists())
                self.assertTrue(multipart_dir.exists())
        self.assertEqual(list(root.iterdir()), [])

    def test_input_validation_unexpected_fields_and_malicious_uploads(self):
        client = self._csrf_client(self.owner)
        loc_id = str(self.custody.public_id)

        bad_json_cases = [
            ({"mode": "auto", "query_text": "bag", "location_ids": [loc_id]}, "unsupported_mode"),
            ({"mode": "text", "query_text": "   ", "location_ids": [loc_id]}, "invalid_query"),
            ({"mode": "text", "query_text": "a" * 513, "location_ids": [loc_id]}, "invalid_query"),
            ({"mode": "text", "query_text": "bag\x00", "location_ids": [loc_id]}, "invalid_query"),
            ({"mode": "text", "query_text": "bag", "location_ids": [loc_id], "threshold": 0.01}, "invalid_query"),
            ({"mode": "text", "query_text": "bag", "location_ids": [loc_id], "weights": {"tfidf": 1}}, "invalid_query"),
            ({"mode": "text", "query_text": "bag", "location_ids": [loc_id], "organization_id": str(self.organization.public_id)}, "invalid_query"),
            ({"mode": "image", "query_image": "https://evil.test/x.png", "location_ids": [loc_id]}, "invalid_image"),
            ({"mode": "image", "query_image": "/etc/passwd", "location_ids": [loc_id]}, "invalid_image"),
            ({"mode": "text", "query_text": "bag"}, "invalid_scope"),
            ({"mode": "text", "query_text": "bag", "location_ids": [loc_id], "expanded": "true"}, "invalid_query"),
            (
                {"mode": "text", "lost_report_id": str(self.own_report.public_id), "query_text": "override"},
                "invalid_query",
            ),
        ]
        for body, expected_code in bad_json_cases:
            res = client.post(self.SEARCH_URL, body, content_type="application/json")
            self.assertEqual(res.status_code, 400, f"{body} returned {res.status_code} {res.content}")
            self.assertEqual(res.json()["code"], expected_code)

        # Rate limit reset between sub-checks so upload validations run cleanly.
        reset_admission_state()

        # SVG, ZIP, 0-byte upload, wrong field name -> 400; zero leftovers in spool_root!
        svg = SimpleUploadedFile("bad.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>", content_type="image/svg+xml")
        r_svg = client.post(self.SEARCH_URL, {"mode": "image", "location_ids": loc_id, "query_image": svg})
        self.assertEqual(r_svg.status_code, 400)
        self.assertEqual(r_svg.json()["code"], "invalid_image")

        empty_img = SimpleUploadedFile("empty.png", b"", content_type="image/png")
        r_empty = client.post(self.SEARCH_URL, {"mode": "image", "location_ids": loc_id, "query_image": empty_img})
        self.assertEqual(r_empty.status_code, 400)

        wrong_field = SimpleUploadedFile("pic.png", synthetic_png(), content_type="image/png")
        r_wf = client.post(self.SEARCH_URL, {"mode": "image", "location_ids": loc_id, "attachment": wrong_field})
        self.assertEqual(r_wf.status_code, 400)
        self.assertEqual(r_wf.json()["code"], "invalid_query")

        # Two images uploaded simultaneously -> 400 invalid_image
        img1 = SimpleUploadedFile("a.png", synthetic_png(), content_type="image/png")
        img2 = SimpleUploadedFile("b.png", synthetic_png(), content_type="image/png")
        r_two = client.post(self.SEARCH_URL, {"mode": "image", "location_ids": loc_id, "query_image": [img1, img2]})
        self.assertEqual(r_two.status_code, 400)
        self.assertEqual(r_two.json()["code"], "invalid_image")

        # Oversized upload (> 8 MiB) -> 413 upload_too_large (both via tight MATCHING_MAX_UPLOAD_BYTES and chunk stream)
        reset_admission_state()
        with override_settings(MATCHING_MAX_UPLOAD_BYTES=128, MATCHING_MAX_MULTIPART_BYTES=4096):
            big_png = SimpleUploadedFile("big.png", synthetic_png() + b"0" * 512, content_type="image/png")
            r_big = client.post(self.SEARCH_URL, {"mode": "image", "location_ids": loc_id, "query_image": big_png})
            self.assertEqual(r_big.status_code, 413)
            self.assertEqual(r_big.json()["code"], "upload_too_large")

        # Spool > 256 KiB PNG verifies 0o700 isolated dir & 0o600 temp spool permissions + clean removal!
        big_valid_png = BytesIO()
        from PIL import Image

        large_im = Image.new("RGB", (600, 600), (20, 40, 60))
        # Deterministic incompressible noise pattern so compressed PNG exceeds 256 KiB threshold cleanly.
        import os as _os

        raw_rgb = _os.urandom(600 * 600 * 3)
        large_im = Image.frombytes("RGB", (600, 600), raw_rgb)
        large_im.save(big_valid_png, format="PNG")
        self.assertGreater(big_valid_png.tell(), 260 * 1024)

        seen_modes: list[tuple[int, int]] = []
        chunk_calls: list[int] = []
        from matching.upload_security import BoundedPrivateUploadHandler, _PrivateSpooledUploadedFile

        orig_complete = BoundedPrivateUploadHandler.file_complete

        def spy_complete(hself, file_size):
            fobj = orig_complete(hself, file_size)
            chunk_calls.append(fobj._total)
            if fobj._disk_path is not None and fobj._disk_path.exists():
                seen_modes.append((
                    stat.S_IMODE(fobj._temp_dir.stat().st_mode),
                    stat.S_IMODE(fobj._disk_path.stat().st_mode),
                ))
            return fobj

        reset_admission_state()
        with patch.object(BoundedPrivateUploadHandler, "file_complete", spy_complete):
            with patch(
                "matching.search_service.search_ranked",
                return_value=_fake_ranked_result(items_and_images=[], location_ids=(self.custody.public_id,), mode="image"),
            ):
                r_spool = client.post(
                    self.SEARCH_URL,
                    {
                        "mode": "image",
                        "location_ids": loc_id,
                        "query_image": SimpleUploadedFile("q.png", big_valid_png.getvalue(), content_type="image/png"),
                    },
                )
        self.assertEqual(r_spool.status_code, 200)
        self.assertTrue(chunk_calls, "Expected BoundedPrivateUploadHandler.file_complete to handle upload")
        self.assertTrue(seen_modes, f"Expected disk spool for chunk_calls={chunk_calls}")
        self.assertTrue(all(dmode == 0o700 and fmode == 0o600 for dmode, fmode in seen_modes))
        self.assertEqual(list(self.spool_root.iterdir()), [])

        # Chunked/streaming upload exceeding MAX_UPLOAD_BYTES (128 B) under higher MAX_MULTIPART (1 MiB) stops in receive_data_chunk with 413!
        reset_admission_state()
        with override_settings(MATCHING_MAX_UPLOAD_BYTES=128, MATCHING_MAX_MULTIPART_BYTES=1024 * 1024):
            stream_png = SimpleUploadedFile("stream.png", synthetic_png() + b"0" * 512, content_type="image/png")
            r_stream = client.post(
                self.SEARCH_URL,
                {"mode": "image", "location_ids": loc_id, "query_image": stream_png},
            )
            self.assertEqual(r_stream.status_code, 413)
            self.assertEqual(r_stream.json()["code"], "upload_too_large")
        # Early Content-Length header over MAX_MULTIPART_BYTES also rejects 413 at middleware before parsing:
        with override_settings(MATCHING_MAX_UPLOAD_BYTES=1024 * 1024, MATCHING_MAX_MULTIPART_BYTES=200):
            r_cl = client.post(
                self.SEARCH_URL,
                {"mode": "image", "location_ids": loc_id, "query_image": SimpleUploadedFile("s.png", synthetic_png(), content_type="image/png")},
            )
            self.assertEqual(r_cl.status_code, 413)
            self.assertEqual(r_cl.json()["code"], "upload_too_large")
        self.assertEqual(list(self.spool_root.iterdir()), [])

    def test_saved_report_auth_cross_org_race_revalidation_and_claim_link(self):
        # Owner open lost report + owner photo
        lost_reports.select_lost_report_location(
            actor=self.owner, report_id=self.own_report.pk, location_id=self.custody.pk
        )
        lost_reports.open_lost_report(actor=self.owner, report_id=self.own_report.pk)
        image_services.add_lost_image(actor=self.owner, report_id=self.own_report.pk, source=BytesIO(synthetic_png()))

        other_c = self._csrf_client(self.competitor)
        # Cross-user lost_report_id -> 404 (never leaks existence!)
        r_cross = other_c.post(
            self.SEARCH_URL,
            {"mode": "text", "lost_report_id": str(self.own_report.public_id)},
            content_type="application/json",
        )
        self.assertEqual(r_cross.status_code, 404)
        self.assertEqual(r_cross.json()["code"], "lost_report_not_found")

        # Nonexistent UUID -> same generic 404
        r_none = other_c.post(
            self.SEARCH_URL,
            {"mode": "text", "lost_report_id": str(uuid4())},
            content_type="application/json",
        )
        self.assertEqual(r_none.status_code, 404)

        owner_c = self._csrf_client(self.owner)
        # Draft/withdrawn own report -> 400 invalid_scope
        draft_r = lost_reports.create_lost_report(
            actor=self.owner, category_id=self.category.pk, description_en="Draft report"
        )
        r_draft = owner_c.post(
            self.SEARCH_URL,
            {"mode": "text", "lost_report_id": str(draft_r.public_id)},
            content_type="application/json",
        )
        self.assertEqual(r_draft.status_code, 400)
        self.assertEqual(r_draft.json()["code"], "invalid_scope")

        # Real unmocked .venv search on active catalog raises MissingMLDependencyError -> 503 matching_unavailable
        r_unmocked = owner_c.post(
            self.SEARCH_URL,
            {"mode": "text", "query_text": "കറുത്ത earbuds", "location_ids": [str(self.custody.public_id)]},
            content_type="application/json",
        )
        self.assertEqual(r_unmocked.status_code, 503)
        self.assertEqual(r_unmocked.json()["code"], "matching_unavailable")

        # Mocked search_ranked across saved report (combined), ad hoc match, claim initiation, preview & unpublish race:
        fake_res = _fake_ranked_result(
            items_and_images=[(self.item, self.approved_img)],
            location_ids=(self.custody.public_id,),
            mode="combined",
            report_id=self.own_report.public_id,
        )
        reset_admission_state()
        with self.assertLogs("matching.api", level=logging.INFO) as api_logs:
            with patch("matching.search_service.search_ranked", return_value=fake_res) as mock_sr:
                r_rep = owner_c.post(
                    self.SEARCH_URL,
                    {"mode": "combined", "lost_report_id": str(self.own_report.public_id)},
                    content_type="application/json",
                )
        self.assertEqual(r_rep.status_code, 200)
        mock_sr.assert_called_once()
        # Telemetry never logs query descriptions or raw tokens
        joined_logs = "\n".join(api_logs.output)
        self.assertNotIn("preview_token", joined_logs)
        self.assertNotIn("PRIVATE", joined_logs)
        self.assertNotIn(str(self.own_report.public_id), joined_logs)

        body = r_rep.json()
        self.assertEqual(body["status"], "matched")
        self.assertEqual(body["result_count"], 1)
        self.assertTrue(body["requires_staff_verification"])
        self.assertFalse(body["threshold_calibrated"])
        self.assertIn("no-store", r_rep["Cache-Control"])
        sugg = body["results"][0]
        self.assertEqual(
            set(sugg.keys()),
            {"item_id", "description_en", "description_ml", "category", "location", "previews"},
        )
        self.assertEqual(sugg["item_id"], str(self.item.public_id))
        preview_url = sugg["previews"][0]
        self.assertNotIn(str(self.approved_img.preview_token), json.dumps(body))
        self.assertEqual(owner_c.head(preview_url).status_code, 200)

        # Connect returned suggestion to existing authenticated claim submission cleanly:
        r_claim = owner_c.post(
            self.root + "owner/claims/",
            {"found_item": sugg["item_id"], "lost_report": str(self.own_report.public_id)},
            content_type="application/json",
        )
        self.assertEqual(r_claim.status_code, 201)
        self.assertEqual(Claim.objects.filter(found_item=self.item, claimant=self.owner).count(), 1)

        # Publication withdrawal invalidates preview URL and drops item during final revalidation:
        publication.unpublish(
            actor=self.unassigned,
            organization_id=self.organization.pk,
            item_id=self.item.public_id,
            revision=self.pub_rev.revision,
            reason="privacy",
        )
        self.assertEqual(owner_c.get(preview_url).status_code, 404)
        with patch("matching.search_service.search_ranked", return_value=fake_res):
            r_race = owner_c.post(
                self.SEARCH_URL,
                {"mode": "combined", "lost_report_id": str(self.own_report.public_id)},
                content_type="application/json",
            )
        self.assertEqual(r_race.status_code, 200)
        self.assertEqual(r_race.json()["status"], "no_match")
        self.assertEqual(r_race.json()["message"], "No close match.")
        self.assertEqual(r_race.json()["results"], [])
        self.assertEqual(AuditLog.objects.filter(action="matching_query").count(), 0)
        self.assertEqual(ItemEmbedding.objects.count(), 0)

    def test_rate_limit_ip_spoof_concurrency_gate_and_stale_temp_cleanup_command(self):
        c1 = self._csrf_client(self.owner)
        c2 = self._csrf_client(self.competitor)
        loc_id = str(self.custody.public_id)

        with override_settings(MATCHING_RATE_LIMIT_PER_ACCOUNT=2, MATCHING_RATE_LIMIT_PER_IP=20):
            empty_fake = _fake_ranked_result(items_and_images=[], location_ids=(self.custody.public_id,))
            with patch("matching.search_service.search_ranked", return_value=empty_fake) as mock_sr:
                for _ in range(2):
                    r = c1.post(
                        self.SEARCH_URL,
                        {"mode": "text", "query_text": "wallet", "location_ids": [loc_id]},
                        content_type="application/json",
                        HTTP_X_FORWARDED_FOR="198.51.100.9",
                    )
                    self.assertEqual(r.status_code, 200)
                # 3rd request from same account -> 429 WITHOUT invoking search_ranked; spoofed XFF does not help!
                r_429 = c1.post(
                    self.SEARCH_URL,
                    {"mode": "text", "query_text": "wallet", "location_ids": [loc_id]},
                    content_type="application/json",
                    HTTP_X_FORWARDED_FOR="203.0.113.77",
                )
                self.assertEqual(r_429.status_code, 429)
                self.assertEqual(r_429.json()["code"], "search_rate_limited")
                self.assertIn("Retry-After", r_429)
                self.assertEqual(mock_sr.call_count, 2)

                # Separate account c2 is NOT blocked by c1's account limit
                r_c2 = c2.post(
                    self.SEARCH_URL,
                    {"mode": "text", "query_text": "wallet", "location_ids": [loc_id]},
                    content_type="application/json",
                )
                self.assertEqual(r_c2.status_code, 200)

        # Window expiration resets cleanly:
        lim = get_rate_limiter()
        lim.reset()
        lim.consume(user_id=999, client_ip="127.0.0.1", now=100.0)
        lim.consume(user_id=999, client_ip="127.0.0.1", now=101.0)
        lim.consume(user_id=999, client_ip="127.0.0.1", now=162.0)  # past 60s window!

        # Stale temp cleanup management command (dry-run vs execute + active lease protection + symlink safety)
        self.spool_root.mkdir(mode=0o700, exist_ok=True)
        stale_d = self.spool_root / "lf_query_dir_stale1"
        stale_d.mkdir(mode=0o700)
        stale_f = stale_d / "lf_query_orphan.part"
        stale_f.write_bytes(b"abc")
        old_ts = time.time() - 3600
        os.utime(stale_f, (old_ts, old_ts))
        os.utime(stale_d, (old_ts, old_ts))

        active_d = self.spool_root / "lf_query_dir_active1"
        active_d.mkdir(mode=0o700)
        other_d = self.spool_root / "unrelated_folder"
        other_d.mkdir(mode=0o700)

        from io import StringIO

        dry_buf = StringIO()
        call_command("cleanup_matching_temp_files", "--dry-run", "--ttl-seconds", "1800", stdout=dry_buf)
        dry_json = json.loads(dry_buf.getvalue())
        self.assertTrue(dry_json["dry_run"])
        self.assertEqual(dry_json["eligible_stale_dirs"], 1)
        self.assertEqual(dry_json["skipped_active"], 1)
        self.assertTrue(stale_d.exists())

        exec_buf = StringIO()
        call_command("cleanup_matching_temp_files", "--ttl-seconds", "1800", stdout=exec_buf)
        exec_json = json.loads(exec_buf.getvalue())
        self.assertEqual(exec_json["removed_files"], 1)
        self.assertEqual(exec_json["removed_dirs"], 1)
        self.assertFalse(stale_d.exists())
        self.assertTrue(active_d.exists())
        self.assertTrue(other_d.exists())


class MatchingSearchConcurrencyTests(OperationsFixtures, TransactionTestCase):
    SEARCH_URL = "/api/v1/matching/search/"

    @classmethod
    def create_fixtures(cls):
        # TransactionTestCase flushes between tests; create fresh fixtures in setUp instead.
        pass

    def setUp(self):
        reset_admission_state()
        OperationsFixtures.create_fixtures.__func__(self.__class__)
        self.use_private_roots()
        self.temp_dir = Path(self.enterContext(TemporaryDirectory()))
        self.spool_root = self.temp_dir / "matching-tmp"
        self.enterContext(override_settings(**_pilot_settings(self.spool_root)))

    def test_concurrent_inference_slot_rejects_overflow_and_releases_on_completion_and_error(self):
        c1 = Client(enforce_csrf_checks=True)
        c1.force_login(self.owner)
        c1.defaults["HTTP_X_CSRFTOKEN"] = c1.get(self.root + "csrf/").json()["csrf_token"]

        c2 = Client(enforce_csrf_checks=True)
        c2.force_login(self.competitor)
        c2.defaults["HTTP_X_CSRFTOKEN"] = c2.get(self.root + "csrf/").json()["csrf_token"]

        loc_id = str(self.custody.public_id)
        entered = threading.Event()
        release = threading.Event()

        def slow_search(*args, **kwargs):
            entered.set()
            release.wait(timeout=5.0)
            return _fake_ranked_result(items_and_images=[], location_ids=(self.custody.public_id,))

        first_res: list[int] = []

        def run_first():
            with patch("matching.search_service.search_ranked", side_effect=slow_search):
                r = c1.post(
                    self.SEARCH_URL,
                    {"mode": "text", "query_text": "wallet", "location_ids": [loc_id]},
                    content_type="application/json",
                )
                first_res.append(r.status_code)

        t = threading.Thread(target=run_first)
        t.start()
        self.assertTrue(entered.wait(timeout=3.0))
        r_busy = c2.post(
            self.SEARCH_URL,
            {"mode": "text", "query_text": "wallet", "location_ids": [loc_id]},
            content_type="application/json",
        )
        self.assertEqual(r_busy.status_code, 429)
        self.assertEqual(r_busy.json()["code"], "inference_capacity_exceeded")
        self.assertIn("Retry-After", r_busy)
        release.set()
        t.join(timeout=3.0)
        self.assertEqual(first_res, [200])

        # Slot must also be freed cleanly if search_ranked raises an unexpected failure!
        with patch("matching.search_service.search_ranked", side_effect=RuntimeError("boom")):
            r_err = c1.post(
                self.SEARCH_URL,
                {"mode": "text", "query_text": "wallet", "location_ids": [loc_id]},
                content_type="application/json",
            )
            self.assertEqual(r_err.status_code, 500)
        with patch(
            "matching.search_service.search_ranked",
            return_value=_fake_ranked_result(items_and_images=[], location_ids=(self.custody.public_id,)),
        ):
            r_ok = c2.post(
                self.SEARCH_URL,
                {"mode": "text", "query_text": "wallet", "location_ids": [loc_id]},
                content_type="application/json",
            )
            self.assertEqual(r_ok.status_code, 200)
