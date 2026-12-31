from django.urls import include, path
from rest_framework.routers import SimpleRouter

from apps.files.models import PhotoRendition

from .content_views import (
    HeadquartersView,
    PublicCatalogSnapshotView,
    PublicGuideView,
    PublicPageDetailView,
    PublicPageListView,
)
from .photo_views import PhotoCutoutView, PhotoPreviewView, PhotoView
from .staff_views import (
    BrandViewSet,
    CategoryViewSet,
    ModelViewSet,
    PackageViewSet,
    SearchMissViewSet,
    SectorViewSet,
    SpecificationViewSet,
    TagViewSet,
)
from .views import (
    CatalogAvailabilityView,
    CatalogBrandView,
    CatalogCategoryView,
    CatalogDetailView,
    CatalogImageView,
    CatalogListView,
    CatalogPackageDetailView,
    CatalogPackageListView,
    CatalogRentedWithView,
    CatalogSectorView,
    CatalogSpecificationView,
    CatalogTagView,
    ComparisonView,
    CurrentPolicyView,
)

staff = SimpleRouter()
staff.register("staff/catalog/sectors", SectorViewSet)
staff.register("staff/catalog/categories", CategoryViewSet)
staff.register("staff/catalog/brands", BrandViewSet)
staff.register("staff/catalog/tags", TagViewSet)
staff.register("staff/catalog/specifications", SpecificationViewSet)
staff.register("staff/catalog/packages", PackageViewSet)
staff.register("staff/search-misses", SearchMissViewSet)
staff.register("staff/catalog", ModelViewSet, basename="staff-model")

urlpatterns = [
    path("headquarters/", HeadquartersView.as_view(), name="headquarters"),
    path("content/", PublicPageListView.as_view(), name="public-content"),
    path("content/<slug:slug>/", PublicPageDetailView.as_view(), name="public-page"),
    path("guides/<slug:slug>/", PublicGuideView.as_view(), name="public-guide"),
    path("catalog/snapshot/", PublicCatalogSnapshotView.as_view(), name="public-catalog-snapshot"),
    path("catalog/", CatalogListView.as_view(), name="catalog-list"),
    path("catalog/compare/", ComparisonView.as_view(), name="catalog-compare"),
    path("catalog/sectors/", CatalogSectorView.as_view(), name="catalog-sectors"),
    path("catalog/categories/", CatalogCategoryView.as_view(), name="catalog-categories"),
    path("catalog/brands/", CatalogBrandView.as_view(), name="catalog-brands"),
    path("catalog/tags/", CatalogTagView.as_view(), name="catalog-tags"),
    path(
        "catalog/specifications/", CatalogSpecificationView.as_view(), name="catalog-specifications"
    ),
    path("catalog/packages/", CatalogPackageListView.as_view(), name="catalog-packages"),
    path(
        "catalog/packages/<slug:slug>/", CatalogPackageDetailView.as_view(), name="catalog-package"
    ),
    path("catalog/images/<uuid:file_id>/", CatalogImageView.as_view(), name="catalog-image"),
    path(
        "catalog/images/<uuid:file_id>/large/",
        CatalogImageView.as_view(size=PhotoRendition.Size.LARGE),
        name="catalog-image-large",
    ),
    path(
        "staff/catalog/photos/<uuid:file_id>/", PhotoView.as_view(), name="staff-photo",
    ),
    path(
        "staff/catalog/photos/<uuid:file_id>/cutout/",
        PhotoCutoutView.as_view(),
        name="staff-photo-cutout",
    ),
    path(
        "staff/catalog/photos/<uuid:file_id>/<str:photo_version>/preview/",
        PhotoPreviewView.as_view(),
        name="staff-photo-preview",
    ),
    path("catalog/<slug:slug>/", CatalogDetailView.as_view(), name="catalog-detail"),
    path(
        "catalog/<slug:slug>/availability/",
        CatalogAvailabilityView.as_view(),
        name="catalog-availability",
    ),
    path(
        "catalog/<slug:slug>/rented-with/",
        CatalogRentedWithView.as_view(),
        name="catalog-rented-with",
    ),
    path("policies/current/", CurrentPolicyView.as_view(), name="current-policy"),
    path("", include(staff.urls)),
]
