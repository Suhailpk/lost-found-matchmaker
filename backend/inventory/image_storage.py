import logging
from contextlib import contextmanager
from os.path import abspath
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.db import models, transaction
from django.db.models.fields.files import FieldFile


class PrivateImageStorage(FileSystemStorage):
    @property
    def base_location(self):
        return settings.PRIVATE_ITEM_IMAGE_ROOT

    @property
    def location(self):
        return abspath(self.base_location)

    def url(self, name):
        raise NotImplementedError("Private storage has no direct URL.")


def private_image_storage():
    return PrivateImageStorage(file_permissions_mode=0o600, directory_permissions_mode=0o700)


class StoredImageFile(FieldFile):
    def save(self, name, content, save=True):
        raise ValidationError("Use the validated item image commands to store files.")

    def delete(self, save=True):
        raise ValidationError("Use the item image deletion request and purge commands.")


class StoredImageField(models.FileField):
    attr_class = StoredImageFile


logger = logging.getLogger(__name__)


@contextmanager
def private_file_transaction(model):
    """Commit an upload at the command boundary and compensate ordinary DB failures."""
    written = []

    def save_file(field_name, directory, extension, data):
        storage = model._meta.get_field(field_name).storage
        name = f"{directory}/{uuid4().hex}.{extension}"
        # Keep the expected name for partial writes and the actual name for successful writes.
        if storage.exists(name):
            raise FileExistsError("Generated image storage key already exists.")
        written.append((storage, name))
        actual_name = storage.save(name, ContentFile(data), max_length=255)
        written[-1] = (storage, actual_name)
        return actual_name

    try:
        # An outer transaction could otherwise roll back after this helper returned.
        with transaction.atomic(durable=True):
            yield save_file
    except Exception:
        for storage, name in written:
            try:
                storage.delete(name)
            except OSError:
                logger.error("Could not clean up an uncommitted private file.")
        raise
