from rest_framework.routers import SimpleRouter

from .views import InspectionViewSet, SessionViewSet

router = SimpleRouter()
router.register("sessions", SessionViewSet, basename="session")
router.register("inspections", InspectionViewSet, basename="inspection")

urlpatterns = router.urls
