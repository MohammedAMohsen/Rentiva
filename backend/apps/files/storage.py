from django.conf import settings
from django.core.files.storage import FileSystemStorage


def private_storage():
    return FileSystemStorage(
        location=settings.PRIVATE_MEDIA_ROOT,
        file_permissions_mode=settings.PRIVATE_FILE_UPLOAD_PERMISSIONS,
        directory_permissions_mode=settings.PRIVATE_MEDIA_DIR_PERMISSIONS,
        allow_overwrite=True,
    )
