from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import InspectionViewSet, LiveStateAPIView, ReviewViewSet, SessionViewSet

router = SimpleRouter()
router.register("sessions", SessionViewSet, basename="session")
router.register("inspections", InspectionViewSet, basename="inspection")
router.register("reviews", ReviewViewSet, basename="review")

urlpatterns = router.urls + [
    path("inspection/live/", LiveStateAPIView.as_view(), name="inspection-live"),
]
