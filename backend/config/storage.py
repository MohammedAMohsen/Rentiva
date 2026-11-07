"""Validate the filesystem boundary before an upload application is enabled."""

from pathlib import Path

from django.core.exceptions import ImproperlyConfigured


def validate_media_roots(public, private, project, *, production=False):
    public, private, project = (Path(p).resolve() for p in (public, private, project))
    if public == private or public in private.parents or private in public.parents:
        raise ImproperlyConfigured("Public and private media roots must be separate trees.")
    if production and (private == project or project in private.parents):
        raise ImproperlyConfigured("PRIVATE_MEDIA_ROOT must be outside the project in production.")
    return private
