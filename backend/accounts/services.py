"""Account-specific identity and credential services."""
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.contrib.auth.validators import UnicodeUsernameValidator

from organizations.authorization import authorized_locations, member_organizations
from organizations.models import OrganizationMembership

from .models import User


def identity_candidates(value):
    return User.objects.filter(Q(username__iexact=value) | Q(email__iexact=value))


def resolve_identity(value):
    # Both identifiers are case-insensitive. An ambiguous legacy/cross-column
    # match fails closed even if one of its passwords would match.
    users = list(identity_candidates(value)[:2])
    return users[0] if len(users) == 1 else None


def authenticate_identity(request, user, password):
    if user is None:
        # Django's password hasher provides a comparable amount of work.
        User().set_password(password)
        return None
    return authenticate(request, username=user.username, password=password)


def check_new_password(password, confirmation, user):
    if password != confirmation:
        raise ValidationError({"confirm_password": "Passwords do not match."})
    try:
        validate_password(password, user)
    except ValidationError as exc:
        raise ValidationError({"password": exc.messages}) from exc


def register_owner(*, username, email, first_name, last_name, password, confirm_password):
    username = User.normalize_username(username)
    if len(username) > 150:
        raise ValidationError({"username": "Username must have at most 150 characters."})
    try:
        UnicodeUsernameValidator()(username)
    except ValidationError as exc:
        raise ValidationError({"username": exc.messages}) from exc
    email = User.objects.normalize_email(email).lower()
    user = User(username=username, email=email, first_name=first_name, last_name=last_name)
    check_new_password(password, confirm_password, user)
    user.set_password(password)
    try:
        with transaction.atomic():
            # Existing exact unique DB keys are retained. Serialize the short
            # check+insert across concurrent PostgreSQL account writes so no
            # public registration creates case-insensitive or cross-field ambiguity.
            # Hashing/validation happens outside the table lock.
            table = connection.ops.quote_name(User._meta.db_table)
            with connection.cursor() as cursor:
                cursor.execute(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE")
            if identity_candidates(username).exists() or identity_candidates(email).exists():
                raise ValidationError("This username or email is unavailable.")
            user.save(force_insert=True)
    except IntegrityError as exc:
        raise ValidationError("This username or email is unavailable.") from exc
    return user


def identity_data(user):
    memberships = OrganizationMembership.objects.filter(
        user=user, is_active=True, organization__in=member_organizations(user),
    ).select_related("organization").order_by("organization__name", "organization_id")
    return {
        "user": {
            "username": user.get_username(),
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "display_name": user.get_full_name() or user.get_username(),
        },
        "capabilities": {
            "can_use_owner_workspace": bool(user.is_active),
            "organizations": [
                {
                    "public_id": str(membership.organization.public_id),
                    "name": membership.organization.name,
                    "role": membership.role,
                    "can_use_staff_workspace": authorized_locations(user, membership.organization_id).exists(),
                    "can_manage_organization": membership.role == OrganizationMembership.Role.ADMIN,
                }
                for membership in memberships
            ],
        },
    }


def reset_user(email):
    user = resolve_identity(email)
    if (
        user is not None and user.is_active and user.has_usable_password()
        and user.email and User.objects.filter(pk=user.pk, email__iexact=email).exists()
    ):
        return user
    return None


def recovery_credentials(user):
    return urlsafe_base64_encode(force_bytes(user.pk)), default_token_generator.make_token(user)


@transaction.atomic
def change_password(user, current_password, password, confirm_password):
    locked = User.objects.select_for_update().get(pk=user.pk, is_active=True)
    if not locked.check_password(current_password):
        raise ValidationError({"current_password": "Current password is incorrect."})
    check_new_password(password, confirm_password, locked)
    locked.set_password(password)
    locked.save(update_fields=["password"])
    return locked


@transaction.atomic
def confirm_reset(uid, token, password, confirm_password):
    try:
        pk = int(urlsafe_base64_decode(uid).decode("ascii"))
        if pk <= 0 or pk > 9223372036854775807:
            raise ValueError()
        user = User.objects.select_for_update().get(pk=pk, is_active=True)
    except (ValueError, UnicodeError, OverflowError, User.DoesNotExist):
        raise ValidationError("This recovery link is invalid or expired.")
    if not user.has_usable_password() or not default_token_generator.check_token(user, token):
        raise ValidationError("This recovery link is invalid or expired.")
    check_new_password(password, confirm_password, user)
    user.set_password(password)
    user.save(update_fields=["password"])
    return user
