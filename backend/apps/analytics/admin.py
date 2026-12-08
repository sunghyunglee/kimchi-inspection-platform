from apps.common.admin import ReadOnlyModelAdmin
from django.contrib import admin

from .models import MartDaily, MartDefectDaily, MartSnapshot


@admin.register(MartSnapshot)
class MartSnapshotAdmin(ReadOnlyModelAdmin):
    list_display = ("id", "target_date", "source_count", "executed_by", "generated_at")


@admin.register(MartDaily)
class MartDailyAdmin(ReadOnlyModelAdmin):
    list_display = (
        "stat_date",
        "total_count",
        "ok_count",
        "ng_count",
        "unknown_count",
        "final_ok_count",
        "final_ng_count",
        "gap_minutes",
    )


@admin.register(MartDefectDaily)
class MartDefectDailyAdmin(ReadOnlyModelAdmin):
    list_display = (
        "stat_date",
        "class_id",
        "class_name",
        "detect_count",
        "event_count",
    )
