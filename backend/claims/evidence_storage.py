from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.fields.files import FieldFile

from inventory.image_storage import PrivateImageStorage


class PrivateEvidenceStorage(PrivateImageStorage):
    @property
    def base_location(self):
        return settings.PRIVATE_CLAIM_EVIDENCE_ROOT


def private_evidence_storage():
    return PrivateEvidenceStorage(file_permissions_mode=0o600, directory_permissions_mode=0o700)


class StoredEvidenceFile(FieldFile):
    def save(self, name, content, save=True):
        raise ValidationError("Use the claim evidence command to store validated files.")

    def delete(self, save=True):
        raise ValidationError("Evidence file removal requires the authorized retention process.")


class StoredEvidenceField(models.FileField):
    attr_class = StoredEvidenceFile
