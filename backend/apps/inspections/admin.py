from apps.common.admin import ReadOnlyModelAdmin
from django.contrib import admin

from .models import (
    DecisionCorrection,
    DetectionResult,
    InferenceEvent,
    InspectionJob,
    InspectionSession,
    ManualReview,
)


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


@admin.register(InferenceEvent)
class InferenceEventAdmin(ReadOnlyModelAdmin):
    list_display = (
        "id",
        "job",
        "decision",
        "max_confidence",
        "detect_count",
        "captured_at",
    )
    list_filter = ("decision",)


@admin.register(DetectionResult)
class DetectionResultAdmin(ReadOnlyModelAdmin):
    list_display = ("inference_event", "class_id", "class_name", "box_confidence")
    list_filter = ("class_name",)


@admin.register(ManualReview)
class ManualReviewAdmin(ReadOnlyModelAdmin):
    list_display = ("inference_event", "review_decision", "reviewer", "reviewed_at")
    list_filter = ("review_decision",)


@admin.register(DecisionCorrection)
class DecisionCorrectionAdmin(ReadOnlyModelAdmin):
    list_display = (
        "inference_event",
        "before_decision",
        "after_decision",
        "corrected_by",
        "corrected_at",
    )
