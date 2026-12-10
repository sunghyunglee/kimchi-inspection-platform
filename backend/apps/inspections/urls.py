from rest_framework.routers import SimpleRouter

from .views import InspectionViewSet, ReviewViewSet, SessionViewSet

router = SimpleRouter()
router.register("sessions", SessionViewSet, basename="session")
router.register("inspections", InspectionViewSet, basename="inspection")
router.register("reviews", ReviewViewSet, basename="review")

urlpatterns = router.urls
