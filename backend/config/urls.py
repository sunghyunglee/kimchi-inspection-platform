from apps.inspections.metrics import pipeline_metrics
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/accounts/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.devices.urls")),
    path("api/v1/", include("apps.inspections.urls")),
    path("api/v1/", include("apps.alerts.urls")),
    path("api/v1/", include("apps.analytics.urls")),
    # 화면
    path("accounts/", include("apps.accounts.page_urls")),
    path("", include("apps.inspections.page_urls")),
    path("", include("apps.devices.page_urls")),
    # Prometheus 수집용 (12번 모니터링): Redis 큐 길이. 화면 · API 아님
    path("pipeline-metrics", pipeline_metrics),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
