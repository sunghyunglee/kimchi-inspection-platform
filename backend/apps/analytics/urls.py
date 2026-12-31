from rest_framework.routers import SimpleRouter

from .views import SignalViewSet, StatisticsViewSet

router = SimpleRouter()
router.register("statistics", StatisticsViewSet, basename="statistics")
router.register("signal", SignalViewSet, basename="signal")

urlpatterns = router.urls
