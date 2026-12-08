from apps.common.admin import ReadOnlyModelAdmin
from django.contrib import admin

from .models import InspectionJob, InspectionSession


@admin.register(InspectionSession)
class InspectionSessionAdmin(ReadOnlyModelAdmin):
    list_display = ("id", "status", "started_by", "started_at", "ended_at")
    list_filter = ("status",)


@admin.register(InspectionJob)
class InspectionJobAdmin(ReadOnlyModelAdmin):
    list_display = (
        "request_key",
        "session",
        "device",
        "scheduled_at",
        "status",
        "retry_count",
    )
    list_filter = ("status",)
