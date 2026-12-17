from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError


MAX_DESCRIPTION_LENGTH = 4000


def require_active_account(user):
    if not user.is_authenticated or not get_user_model().objects.filter(pk=user.pk, is_active=True).exists():
        raise PermissionDenied("An active account is required.")


def validated_description(description_en, description_ml):
    english = description_en.strip()
    malayalam = description_ml.strip()
    if not (english or malayalam):
        raise ValidationError("Provide a description in English or Malayalam.")
    if max(len(english), len(malayalam)) > MAX_DESCRIPTION_LENGTH:
        raise ValidationError("A description is too long.")
    return {"description_en": english, "description_ml": malayalam}
