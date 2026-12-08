from django.contrib import admin

from .models import Device


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = (
        "device_code",
        "device_name",
        "device_role",
        "device_type",
        "is_active",
        "last_seen_at",
    )
    list_filter = ("device_role", "is_active")
    readonly_fields = ("last_seen_at", "last_motion_at", "motion_started_at")

    def has_delete_permission(self, request, obj=None):
        return False
