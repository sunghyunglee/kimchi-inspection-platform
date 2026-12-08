from apps.common.admin import ReadOnlyModelAdmin
from django.contrib import admin

from .models import AIModel, RawInferenceLog


@admin.register(AIModel)
class AIModelAdmin(ReadOnlyModelAdmin):
    list_display = ("model_key", "model_name", "model_version", "is_active")


@admin.register(RawInferenceLog)
class RawInferenceLogAdmin(ReadOnlyModelAdmin):
    list_display = ("job", "attempt_no", "http_status", "requested_at", "received_at")
