from django.db import migrations
from django.utils.dateparse import parse_datetime


def fill_job_frame_fields(apps, schema_editor):
    """
    이미 있는 요청 행 채우기
    frame_ref·captured_at: 결과 → 첫 원천의 요청 본문 → (둘 다 없으면) 빈 경로·회차시각
    started_at: PENDING은 NULL, 원천이 있으면 첫 시도 시각, 원천 없는 RUNNING·SUCCESS는 생성일시
    """
    InspectionJob = apps.get_model("inspections", "InspectionJob")
    InferenceEvent = apps.get_model("inspections", "InferenceEvent")
    RawInferenceLog = apps.get_model("ai_gateway", "RawInferenceLog")
    for job in InspectionJob.objects.all():
        event = InferenceEvent.objects.filter(job=job).first()
        first_log = (
            RawInferenceLog.objects.filter(job=job).order_by("attempt_no").first()
        )
        payload = first_log.request_payload if first_log else {}
        if event:
            frame_ref, captured_at = event.frame_ref, event.captured_at
        else:
            frame_ref = payload.get("frame_ref", "")
            captured_at = parse_datetime(payload.get("captured_at", ""))
        started_at = None
        if job.status != "PENDING":
            if first_log:
                started_at = first_log.requested_at
            elif job.status in ("RUNNING", "SUCCESS"):
                started_at = job.created_at
        # update()로 바꿔 수정일시(auto_now)는 그대로 둠
        InspectionJob.objects.filter(pk=job.pk).update(
            frame_ref=frame_ref,
            captured_at=captured_at or job.scheduled_at,
            started_at=started_at,
        )


class Migration(migrations.Migration):
    """
    A-3 2/3: 이미 있는 요청 행 채우기 (데이터만, 스키마 변경과 나눔)
    되돌릴 때는 0004 되돌리기에서 칸이 지워지므로 할 일 없음
    """

    dependencies = [
        ("ai_gateway", "0003_verbose_names"),
        ("inspections", "0004_job_frame_fields"),
    ]

    operations = [
        migrations.RunPython(fill_job_frame_fields, migrations.RunPython.noop),
    ]
