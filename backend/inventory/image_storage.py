from os.path import abspath

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.db.models.fields.files import FieldFile


class PrivateImageStorage(FileSystemStorage):
    @property
    def base_location(self):
        return settings.PRIVATE_ITEM_IMAGE_ROOT

    @property
    def location(self):
        return abspath(self.base_location)

    def url(self, name):
        raise NotImplementedError("Item image storage has no direct URL.")


def private_image_storage():
    return PrivateImageStorage(file_permissions_mode=0o600, directory_permissions_mode=0o700)


class StoredImageFile(FieldFile):
    def save(self, name, content, save=True):
        raise ValidationError("Use the validated item image commands to store files.")

    def delete(self, save=True):
        raise ValidationError("Use the item image deletion request and purge commands.")


class StoredImageField(models.FileField):
    attr_class = StoredImageFile
