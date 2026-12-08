from apps.common.admin import ReadOnlyModelAdmin
from django.contrib import admin

from .models import Alert


@admin.register(Alert)
class AlertAdmin(ReadOnlyModelAdmin):
    list_display = ("id", "alert_type", "device", "status", "created_at", "resolved_at")
    list_filter = ("alert_type", "status")
