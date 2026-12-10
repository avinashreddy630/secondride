"""Private storage backend for sensitive seller documents (RC & insurance copies)."""

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateDocumentStorage(FileSystemStorage):
    """Stores files outside MEDIA_ROOT with no public URL."""

    def __init__(self, location=None, base_url=None):
        resolved_location = location or getattr(
            settings,
            "PRIVATE_MEDIA_ROOT",
            settings.BASE_DIR / "private_media",
        )
        super().__init__(location=resolved_location, base_url=None)

    @property
    def base_location(self):
        return str(
            getattr(
                settings,
                "PRIVATE_MEDIA_ROOT",
                settings.BASE_DIR / "private_media",
            )
        )

    @property
    def location(self):
        return self.base_location

    def url(self, name):
        raise ValueError("Private documents do not have public URLs.")


private_document_storage = PrivateDocumentStorage()
