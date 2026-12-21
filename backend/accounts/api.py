"""Versioned cookie-session authentication contract for the controlled local prototype."""
from functools import wraps
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.contrib.auth import login as django_login, logout as django_logout, update_session_auth_hash
from django.core.mail import send_mail
from django.middleware.csrf import get_token
from django.urls import path
from rest_framework import serializers as s
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response

from config.api import endpoint, payload
from . import rate_limits, services


def auth_endpoint(*methods, public=False):
    """Apply Django's CSRF check to anonymous unsafe requests as well as sessions."""
    def decorate(view):
        @wraps(view)
        def checked(request, *args, **kwargs):
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                # DRF SessionAuthentication alone skips this for guests.
                SessionAuthentication().enforce_csrf(request)
                length = request.META.get("CONTENT_LENGTH")
                if length and length.isdigit() and int(length) > 16384:
                    return Response({"code": "payload_too_large", "detail": "Account request is too large."}, status=413)
            return view(request, *args, **kwargs)

        return endpoint(*methods, public=public)(checked)
    return decorate


def text(max_length=150, *, required=True, allow_blank=False):
    return s.CharField(max_length=max_length, required=required, allow_blank=allow_blank)


def password():
    return s.CharField(max_length=1024, trim_whitespace=False, write_only=True)


def throttle(request, operation, identity=""):
    retry = rate_limits.consume(request, operation, identity)
    if retry:
        return Response(
            {"code": "rate_limited", "detail": "Too many attempts. Try again later."},
            status=429, headers={"Retry-After": str(retry)},
        )
    return None


@auth_endpoint("GET", public=True)
def csrf(request):
    return Response({"csrf_token": get_token(request._request)})


@auth_endpoint("POST", public=True)
def register(request):
    args = payload(
        request, username=text(), email=s.EmailField(max_length=254),
        first_name=text(150, allow_blank=True), last_name=text(150, allow_blank=True),
        password=password(), confirm_password=password(),
    )
    limited = throttle(request, "register", args["email"])
    if limited is not None:
        return limited
    services.register_owner(**args)
    return Response({"message": "Account created. Sign in to continue."}, status=201)


@auth_endpoint("POST", public=True)
def login(request):
    args = payload(request, identifier=text(254), password=password())
    user = services.resolve_identity(args["identifier"])
    # An account's username and email share the same attempt budget.
    identity_key = f"account:{user.pk}" if user else f"identifier:{args['identifier']}"
    limited = throttle(request, "login", identity_key)
    if limited is not None:
        return limited
    user = services.authenticate_identity(request._request, user, args["password"])
    if user is None:
        return Response({"code": "invalid_credentials", "detail": "Invalid username, email or password."}, status=400)
    django_login(request._request, user)
    # Rotate even for a repeated sign-in to the currently authenticated account.
    request.session.cycle_key()
    return Response(services.identity_data(user) | {"csrf_token": get_token(request._request)})


@auth_endpoint("POST")
def logout(request):
    payload(request)
    django_logout(request._request)
    return Response(status=204)


@auth_endpoint("GET")
def me(request):
    return Response(services.identity_data(request.user))


@auth_endpoint("PATCH")
def profile(request):
    args = payload(request, first_name=text(required=False, allow_blank=True),
                   last_name=text(required=False, allow_blank=True))
    if not args:
        raise s.ValidationError({"detail": "Provide a profile field to update."})
    for field, value in args.items():
        setattr(request.user, field, value)
    request.user.save(update_fields=list(args))
    return Response(services.identity_data(request.user))


@auth_endpoint("POST")
def password_change(request):
    args = payload(request, current_password=password(), password=password(), confirm_password=password())
    locked = services.change_password(request.user, **args)
    update_session_auth_hash(request._request, locked)
    return Response({"message": "Password changed.", "csrf_token": get_token(request._request)})


RESET_MESSAGE = "If an eligible account exists, recovery instructions will be sent."


def reset_link(uid, token):
    origin = settings.AUTH_RECOVERY_ORIGIN
    parsed = urlsplit(origin)
    # This application phase authorizes local recovery delivery only.
    if (parsed.scheme not in ("http", "https") or parsed.hostname not in ("127.0.0.1", "localhost")
            or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("Invalid local recovery origin.")
    return f"{origin.rstrip('/')}/password-reset#{urlencode({'uid': uid, 'token': token})}"


@auth_endpoint("POST", public=True)
def password_reset(request):
    args = payload(request, email=s.EmailField(max_length=254))
    limited = throttle(request, "reset", args["email"])
    if limited is not None:
        return limited
    user = services.reset_user(args["email"])
    if user:
        uid, token = services.recovery_credentials(user)
        link = reset_link(uid, token)
        # Only Django's configured local/testing mail backend is used.
        send_mail("matchmaker. password recovery",
                  f"Open this private recovery link within one hour:\n{link}\nIf you did not request recovery, ignore this message.",
                  settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=True)
    return Response({"message": RESET_MESSAGE})


@auth_endpoint("POST", public=True)
def password_reset_confirm(request):
    args = payload(request, uid=text(128), token=text(128), password=password(), confirm_password=password())
    limited = throttle(request, "confirm", args["uid"])
    if limited is not None:
        return limited
    services.confirm_reset(**args)
    # Any existing session for the account is invalidated by the new password
    # hash. Clear this browser session too; require fresh sign-in.
    django_logout(request._request)
    return Response({"message": "Password reset. Sign in with your new password."})


urlpatterns = [
    path("csrf/", csrf), path("register/", register), path("login/", login),
    path("logout/", logout), path("me/", me), path("profile/", profile),
    path("password/change/", password_change),
    path("password/reset/", password_reset),
    path("password/reset/confirm/", password_reset_confirm),
]
