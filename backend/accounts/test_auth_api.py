from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from organizations.models import Location, Organization, OrganizationMembership, StaffLocationAssignment

from .models import User
from .rate_limits import reset_limits, LIMITS

AUTH = "/api/v1/auth/"
PASSWORD = "Local-fixture-strong-Pass-42"
NEW_PASSWORD = "Different-fixture-secret-85"


def csrf(client):
    return client.get(AUTH + "csrf/").json()["csrf_token"]


def post(client, route, body, token=None, **extra):
    return client.post(
        AUTH + route, body, content_type="application/json",
        **({"HTTP_X_CSRFTOKEN": token} if token else {}), **extra,
    )


def registration(username="prototype_owner", email="prototype@example.test", **extra):
    return {
        "username": username, "email": email, "first_name": "Test", "last_name": "Owner",
        "password": PASSWORD, "confirm_password": PASSWORD, **extra,
    }


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AuthenticationAPITests(TestCase):
    def setUp(self):
        reset_limits()
        self.client = Client(enforce_csrf_checks=True)
        self.initial = csrf(self.client)

    def login(self, identifier="owner"):
        return post(self.client, "login/", {"identifier": identifier, "password": PASSWORD}, self.initial)

    def create_user(self, username="owner", email="owner@example.test"):
        return User.objects.create_user(username, email, PASSWORD)

    def test_guest_csrf_and_required_unsafe_csrf(self):
        self.assertIn("csrftoken", self.client.cookies)
        self.assertEqual(self.client.get(AUTH + "me/").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/csrf/").status_code, 403)
        for route, data in [
            ("register/", registration()), ("login/", {"identifier": "demo", "password": PASSWORD}),
            ("password/reset/", {"email": "owner@example.test"}),
            ("password/reset/confirm/", {"uid": "a", "token": "a", "password": PASSWORD, "confirm_password": PASSWORD}),
        ]:
            self.assertEqual(post(self.client, route, data).status_code, 403)
            self.assertEqual(post(self.client, route, data, "a" * 64).status_code, 403)
            self.assertEqual(post(self.client, route, data, self.initial, HTTP_ORIGIN="https://foreign.example.test").status_code, 403)
        self.assertEqual(User.objects.count(), 0)

    def test_registration_creates_owner_only_and_returns_to_sign_in(self):
        response = post(self.client, "register/", registration(email="PROTOTYPE@EXAMPLE.TEST"), self.initial)
        self.assertEqual(response.status_code, 201, response.content)
        user = User.objects.get(username="prototype_owner")
        self.assertEqual(user.email, "prototype@example.test")
        self.assertTrue(user.check_password(PASSWORD))
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertEqual(user.groups.count(), 0)
        self.assertEqual(user.user_permissions.count(), 0)
        self.assertEqual(OrganizationMembership.objects.filter(user=user).count(), 0)
        self.assertEqual(self.client.get(AUTH + "me/").status_code, 403)

    def test_registration_duplicate_case_insensitive_and_cross_field(self):
        self.create_user("Owner", "Original@example.test")
        for username, email in [
            ("owner", "other@example.test"), ("different", "original@EXAMPLE.test"),
            ("Original@example.test", "yet@example.test"),
        ]:
            with self.subTest(username=username):
                response = post(self.client, "register/", registration(username, email), self.initial)
                self.assertEqual(response.status_code, 400)
        self.assertEqual(User.objects.count(), 1)

    def test_registration_password_validation_confirmation_invalid_fields_and_role_escalation(self):
        cases = [
            {"username": "invalid user"}, {"email": "invalid"}, {"password": "123", "confirm_password": "123"},
            {"confirm_password": "mismatch"}, {"is_staff": True}, {"is_superuser": True},
            {"role": "org_admin"}, {"groups": []}, {"organization": "bogus"}, {"user_permissions": []},
        ]
        for extra in cases:
            reset_limits()
            with self.subTest(extra=extra):
                response = post(self.client, "register/", registration(**extra), self.initial)
                self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.exists())

    def test_login_username_email_csrf_rotation_and_old_session_invalidated(self):
        user = self.create_user("Owner", "Owner@example.test")
        # Create a pre-authenticated anonymous session to exercise rotation.
        session = self.client.session
        session["test_marker"] = True
        session.save()
        old_key = session.session_key
        old_secret = self.client.cookies["csrftoken"].value
        response = self.login("OWNER")
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(self.client.session.session_key, old_key)
        self.assertNotEqual(self.client.cookies["csrftoken"].value, old_secret)
        self.assertEqual(response.json()["user"]["username"], user.username)
        self.assertNotIn("password", response.json()["user"])
        new_token = response.json()["csrf_token"]
        self.assertEqual(post(self.client, "logout/", {}, self.initial).status_code, 403)
        self.assertEqual(post(self.client, "logout/", {}, new_token).status_code, 204)
        self.initial = csrf(self.client)
        self.assertEqual(self.login("owner@EXAMPLE.test").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/csrf/").status_code, 200)

    def test_login_generic_invalid_inactive_and_ambiguous(self):
        self.create_user()
        inactive = self.create_user("inactive", "inactive@example.test")
        inactive.is_active = False
        inactive.save(update_fields=["is_active"])
        self.create_user("Owner@EXAMPLE.test", "different@example.test")
        expected = {"code": "invalid_credentials", "detail": "Invalid username, email or password."}
        for identity, password in [
            ("owner", "incorrect"), ("unknown", PASSWORD), ("inactive", PASSWORD),
            ("owner@example.test", PASSWORD),
        ]:
            response = post(self.client, "login/", {"identifier": identity, "password": password}, self.initial)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json(), expected)
            self.assertEqual(self.client.get(AUTH + "me/").status_code, 403)

    def test_current_identity_capabilities_revocation_and_cross_org_access(self):
        user = self.create_user()
        assigned = Organization.objects.create(name="Desk A", slug="desk-a", status="active")
        admin_only = Organization.objects.create(name="Desk B", slug="desk-b", status="active")
        suspended = Organization.objects.create(name="Desk C", slug="desk-c", status="suspended")
        other = Organization.objects.create(name="Desk D", slug="desk-d", status="active")
        staff = OrganizationMembership.objects.create(organization=assigned, user=user, role="staff")
        OrganizationMembership.objects.create(organization=admin_only, user=user, role="org_admin")
        OrganizationMembership.objects.create(organization=suspended, user=user, role="staff")
        site = Location.objects.create(organization=assigned, name="Desk", code="desk")
        assignment = StaffLocationAssignment.objects.create(organization=assigned, membership=staff, location=site)
        response = self.login()
        self.assertEqual(response.status_code, 200)
        me = self.client.get(AUTH + "me/")
        self.assertIn("no-store", me.headers["Cache-Control"])
        orgs = {row["public_id"]: row for row in me.json()["capabilities"]["organizations"]}
        self.assertEqual(set(orgs), {str(assigned.public_id), str(admin_only.public_id)})
        self.assertTrue(orgs[str(assigned.public_id)]["can_use_staff_workspace"])
        self.assertFalse(orgs[str(admin_only.public_id)]["can_use_staff_workspace"])
        self.assertTrue(orgs[str(admin_only.public_id)]["can_manage_organization"])
        self.assertEqual(self.client.get(f"/api/v1/staff/{other.public_id}/assigned-locations/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/staff/{assigned.public_id}/assigned-locations/").json()["count"], 1)
        assignment.is_active = False
        assignment.save(update_fields=["is_active"])
        orgs = self.client.get(AUTH + "me/").json()["capabilities"]["organizations"]
        self.assertFalse(next(o for o in orgs if o["public_id"] == str(assigned.public_id))["can_use_staff_workspace"])
        staff.is_active = False
        staff.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(f"/api/v1/staff/{assigned.public_id}/assigned-locations/").status_code, 404)
        self.assertEqual(len(self.client.get(AUTH + "me/").json()["capabilities"]["organizations"]), 1)
        user.is_active = False
        user.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(AUTH + "me/").status_code, 403)

    def test_global_django_staff_flag_grants_no_membership(self):
        user = self.create_user()
        user.is_staff = True
        user.is_superuser = True
        user.save(update_fields=["is_staff", "is_superuser"])
        response = self.login()
        self.assertEqual(response.json()["capabilities"]["organizations"], [])

    def test_profile_and_forbidden_profile_changes(self):
        user = self.create_user()
        token = self.login().json()["csrf_token"]
        def profile(data, current_token=token):
            return self.client.patch(AUTH + "profile/", data, content_type="application/json",
                                     HTTP_X_CSRFTOKEN=current_token)
        self.assertEqual(profile({"first_name": "പേര്"}, self.initial).status_code, 403)
        response = profile({"first_name": "പേര്", "last_name": "Example"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["user"]["display_name"], "പേര് Example")
        for data in [{"email": "changed@example.test"}, {"username": "other"}, {"is_staff": True}, {}]:
            self.assertEqual(profile(data).status_code, 400)
        user.refresh_from_db()
        self.assertEqual(user.email, "owner@example.test")

    def test_password_change_preserves_current_and_invalidates_other_sessions(self):
        user = self.create_user()
        other = Client(enforce_csrf_checks=True)
        self.assertEqual(post(other, "login/", {"identifier": "owner", "password": PASSWORD}, csrf(other)).status_code, 200)
        token = self.login().json()["csrf_token"]
        body = {"current_password": "wrong", "password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD}
        self.assertEqual(post(self.client, "password/change/", body, token).status_code, 400)
        body["current_password"] = PASSWORD
        self.assertEqual(post(self.client, "password/change/", body, self.initial).status_code, 403)
        self.assertEqual(post(self.client, "password/change/", body, token).status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password(NEW_PASSWORD))
        self.assertEqual(self.client.get(AUTH + "me/").status_code, 200)
        self.assertEqual(other.get(AUTH + "me/").status_code, 403)

    def test_recovery_generic_message_single_use_and_invalidates_sessions(self):
        user = self.create_user()
        other = Client(enforce_csrf_checks=True)
        self.assertEqual(post(other, "login/", {"identifier": "owner", "password": PASSWORD}, csrf(other)).status_code, 200)
        known = post(self.client, "password/reset/", {"email": user.email}, self.initial,
                     HTTP_HOST="localhost")
        unknown = post(self.client, "password/reset/", {"email": "unknown@example.test"}, self.initial)
        self.assertEqual(known.json(), unknown.json())
        self.assertEqual(len(mail.outbox), 1)
        link = next(line for line in mail.outbox[0].body.splitlines() if line.startswith("http"))
        self.assertTrue(link.startswith("http://127.0.0.1:5174/password-reset#"))
        query = parse_qs(urlsplit(link).fragment)
        body = {"uid": query["uid"][0], "token": query["token"][0], "password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD}
        self.assertEqual(post(self.client, "password/reset/confirm/", body, self.initial).status_code, 200)
        self.assertEqual(other.get(AUTH + "me/").status_code, 403)
        self.assertEqual(post(self.client, "password/reset/confirm/", body, csrf(self.client)).status_code, 400)
        user.refresh_from_db()
        self.assertTrue(user.check_password(NEW_PASSWORD))

    def test_expired_and_malformed_recovery(self):
        user = self.create_user()
        with patch.object(default_token_generator, "_now", return_value=datetime.now() - timedelta(hours=2)):
            token = default_token_generator.make_token(user)
        body = {"uid": urlsafe_base64_encode(force_bytes(user.pk)), "token": token,
                "password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD}
        self.assertEqual(post(self.client, "password/reset/confirm/", body, self.initial).status_code, 400)
        body["uid"] = "invalid"
        self.assertEqual(post(self.client, "password/reset/confirm/", body, self.initial).status_code, 400)

    def test_logout_session_invalidation_and_csrf(self):
        self.create_user()
        token = self.login().json()["csrf_token"]
        old = self.client.cookies["sessionid"].value
        self.assertEqual(post(self.client, "logout/", {}, self.initial).status_code, 403)
        self.assertEqual(post(self.client, "logout/", {}, token).status_code, 204)
        replay = Client(enforce_csrf_checks=True)
        replay.cookies["sessionid"] = old
        self.assertEqual(replay.get(AUTH + "me/").status_code, 403)

    def test_rate_limit_and_retry_after_for_all_public_attempts(self):
        for operation, route, data in [
            ("login", "login/", {"identifier": "nouser", "password": PASSWORD}),
            ("register", "register/", registration(password="short", confirm_password="short")),
            ("reset", "password/reset/", {"email": "unknown@example.test"}),
            ("confirm", "password/reset/confirm/", {"uid":"bad", "token": "bad", "password": PASSWORD, "confirm_password": PASSWORD}),
        ]:
            reset_limits()
            with self.subTest(operation=operation), patch.dict(LIMITS, {operation: (3, 1, 60)}):
                post(self.client, route, data, self.initial, HTTP_X_FORWARDED_FOR="1.1.1.1")
                r = post(self.client, route, data, self.initial, HTTP_X_FORWARDED_FOR="2.2.2.2")
                self.assertEqual(r.status_code, 429)
                self.assertEqual(r.json()["code"], "rate_limited")
                self.assertGreater(int(r.headers["Retry-After"]), 0)

    def test_login_aliases_share_attempt_budget_and_network_ignores_forwarded_header(self):
        self.create_user()
        with patch.dict(LIMITS, {"login": (20, 1, 60)}):
            self.assertEqual(post(self.client, "login/", {"identifier": "owner", "password": "invalid"}, self.initial).status_code, 400)
            self.assertEqual(post(self.client, "login/", {"identifier": "owner@example.test", "password": "invalid"}, self.initial).status_code, 429)
        reset_limits()
        with patch.dict(LIMITS, {"login": (1, 10, 60)}):
            self.assertEqual(post(self.client, "login/", {"identifier": "unknown-a", "password": "invalid"}, self.initial, HTTP_X_FORWARDED_FOR="1.2.3.4").status_code, 400)
            self.assertEqual(post(self.client, "login/", {"identifier": "unknown-b", "password": "invalid"}, self.initial, HTTP_X_FORWARDED_FOR="4.3.2.1").status_code, 429)

    def test_bounded_auth_request(self):
        response = post(self.client, "login/", {"identifier": "owner", "password": "x" * 17000}, self.initial)
        self.assertEqual(response.status_code, 413)

    def test_method_and_content_type_boundaries(self):
        self.assertEqual(self.client.get(AUTH + "login/").status_code, 405)
        self.assertEqual(self.client.post(AUTH + "login/", "bad", content_type="text/plain",
                                          HTTP_X_CSRFTOKEN=self.initial).status_code, 415)


class RegistrationConcurrencyTests(TransactionTestCase):
    def test_concurrent_case_variant_registration_only_one_account(self):
        reset_limits()
        barrier = Barrier(2)

        def create(username, email):
            try:
                client = Client(enforce_csrf_checks=True)
                token = csrf(client)
                barrier.wait(timeout=5)
                return post(client, "register/", registration(username, email), token).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(create, "Race", "Race@example.test")
            b = pool.submit(create, "race", "race@EXAMPLE.test")
            self.assertEqual(sorted([a.result(timeout=15), b.result(timeout=15)]), [201, 400])
        self.assertEqual(User.objects.filter(username__iexact="race").count(), 1)


    def test_concurrent_recovery_has_one_winner(self):
        reset_limits()
        user = User.objects.create_user("reset-race", "reset-race@example.test", PASSWORD)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        barrier = Barrier(2)

        def confirm(new_password):
            try:
                client = Client(enforce_csrf_checks=True)
                csrf_token = csrf(client)
                barrier.wait(timeout=5)
                return post(client, "password/reset/confirm/", {
                    "uid": uid, "token": token, "password": new_password,
                    "confirm_password": new_password,
                }, csrf_token).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(confirm, NEW_PASSWORD)
            b = pool.submit(confirm, "Other-new-fixture-password-77")
            self.assertEqual(sorted([a.result(timeout=15), b.result(timeout=15)]), [200, 400])
