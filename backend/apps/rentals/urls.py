from rest_framework.routers import SimpleRouter

from .views import UnitViewSet

router = SimpleRouter()
router.register("staff/units", UnitViewSet)

urlpatterns = router.urls
