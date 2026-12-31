"""
마감 집계 (PL-06)와 일별 통계: 마감 조건 확인 · 일일 마감 · 일별 통계 조회,
라즈베리파이 신호등이 읽는 확인 값 (켜짐 · 꺼짐 확인, 읽기만)
집계는 오늘 KPI와 같은 계산(final_decision_fields · gap_minutes)을 대상 날짜로 불러
대시보드 숫자와 마감 숫자가 같게 맞춤. 날짜는 모두 한국시간 (BR-13)
"""

from apps.alerts.models import Alert, AlertStatus
from apps.alerts.services import active_camera
from apps.devices.models import DeviceRole
from apps.inspections.models import (
    Decision,
    DetectionResult,
    InferenceEvent,
    InspectionJob,
    InspectionSession,
    JobStatus,
    SessionStatus,
)
from apps.inspections.services import (
    final_decision_fields,
    find_latest_frame,
    gap_minutes,
)
from django.conf import settings
from django.db import OperationalError, connection, transaction
from django.db.models import Avg, Count, FloatField, Q, Sum
from django.db.models.fields.json import KT
from django.db.models.functions import Cast
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from .models import MartDaily, MartDefectDaily, MartSnapshot

# 같은 날짜 마감을 한 번에 하나만: PostgreSQL advisory lock 키 (이 숫자, 날짜 서수)
CLOSE_LOCK_KEY = 7001
# 잠금 대기 시간 초과 (PostgreSQL 오류 코드 lock_not_available)
LOCK_NOT_AVAILABLE = "55P03"
# 일별 통계 기간: 기본 오늘까지 7일, 최대 31일 (SCR-05-E08)
DAILY_DEFAULT_DAYS = 7
DAILY_MAX_DAYS = 31


class CloseRejected(Exception):
    """
    마감 조건(BR-25)이 하나라도 어긋남: 409와 조건 목록, 아무것도 만들지 않음 (TC-10)
    """

    def __init__(self, checks):
        super().__init__("마감 조건이 맞지 않습니다.")
        self.checks = checks


class CloseLocked(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "같은 날짜 마감이 진행 중입니다. 잠시 뒤 다시 하세요."
    default_code = "close_locked"


class CloseMismatch(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "집계 합계가 맞지 않아 마감하지 않았습니다. 다시 마감하세요."
    default_code = "close_mismatch"


# ---------- API-10 마감 조건 확인 ----------


def close_checks(day):
    """
    BR-25 마감 조건 3개 (SCR-05-E09): ① 가동 세션 0 ② 열린 경보 0 (둘 다 날짜와 상관없이 전체)
    ③ 재검수 대기 0 (대상 날짜 결과 중 AI 판정 UNKNOWN인데 재검수 없음)
    """
    counts = {
        "session": InspectionSession.objects.filter(
            status=SessionStatus.RUNNING
        ).count(),
        "alerts": Alert.objects.filter(status=AlertStatus.OPEN).count(),
        "reviews": InferenceEvent.objects.filter(
            captured_at__date=day, decision=Decision.UNKNOWN, review__isnull=True
        ).count(),
    }
    return [
        {"key": key, "ok": count == 0, "count": count} for key, count in counts.items()
    ]


def close_check(day=None):
    """
    API-10: 마감 조건, 그날 끝난 세션의 종료 보고(SCR-05-E10 · G12), 그날 마지막 마감
    day가 없으면 오늘
    """
    day = day or timezone.localdate()
    checks = close_checks(day)
    return {
        "date": day,
        "can_close": all(check["ok"] for check in checks),
        "checks": checks,
        "end_reports": InspectionSession.objects.filter(
            status=SessionStatus.STOPPED, ended_at__date=day
        )
        .select_related("ended_by")
        .order_by("ended_at", "id"),
        "last_close": MartSnapshot.objects.filter(target_date=day)
        .select_related("executed_by")
        .order_by("-generated_at", "-id")
        .first(),
    }


# ---------- API-11 일일 마감 (PL-06) ----------


def close_day(user, day):
    """
    PL-06 일일 마감 (12 문서 5.6): 한 트랜잭션에서 날짜 잠금 → 조건 3개 → 집계 → 검증
    → 스냅샷 INSERT · mart_daily 갱신 · mart_defect_daily 갱신과 빠진 종류 삭제
    같은 날짜를 다시 마감하면 새 스냅샷이 남고 Mart 줄은 새 값으로 바뀜 (BR-09, TC-11)
    """
    with transaction.atomic():
        lock_day(day)
        checks = close_checks(day)
        if not all(check["ok"] for check in checks):
            raise CloseRejected(checks)
        stats = day_stats(day)
        defects = list(defect_stats(day))
        verify_stats(day, stats, defects)
        snapshot = MartSnapshot.objects.create(
            executed_by=user, target_date=day, source_count=stats["total_count"]
        )
        daily, _ = MartDaily.objects.update_or_create(
            stat_date=day, defaults={"snapshot": snapshot, **stats}
        )
        for row in defects:
            MartDefectDaily.objects.update_or_create(
                stat_date=day,
                class_id=row["class_id"],
                defaults={"snapshot": snapshot, **row},
            )
        MartDefectDaily.objects.filter(stat_date=day).exclude(
            class_id__in=[row["class_id"] for row in defects]
        ).delete()
    return {
        "snapshot": snapshot,
        "daily": daily,
        "defects": MartDefectDaily.objects.filter(stat_date=day).order_by("class_id"),
    }


def lock_day(day):
    """
    같은 날짜 마감이 겹치지 않게 PostgreSQL advisory lock (트랜잭션이 끝나면 풀림, 12 문서 8.2)
    MART_LOCK_TIMEOUT_SEC 넘게 기다리면 409. SQLite는 쓰기가 한 번에 하나라 건너뜀
    """
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config('lock_timeout', %s, true)",
            [f"{settings.MART_LOCK_TIMEOUT_SEC}s"],
        )
        try:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(%s, %s)",
                [CLOSE_LOCK_KEY, day.toordinal()],
            )
        except OperationalError as error:
            if getattr(error.__cause__, "pgcode", None) == LOCK_NOT_AVAILABLE:
                raise CloseLocked() from error
            raise


def day_stats(day):
    """
    12 문서 5.6의 5~8: 결과는 촬영 시각, 요청은 회차시각, 검사 공백은 공백 시작 기준 (BR-13)
    최종 판정은 검사 이력 · 오늘 KPI와 같은 계산 (BR-23)
    """
    events = InferenceEvent.objects.filter(captured_at__date=day).aggregate(
        total_count=Count("id"),
        ok_count=Count("id", filter=Q(decision=Decision.OK)),
        ng_count=Count("id", filter=Q(decision=Decision.NG)),
        unknown_count=Count("id", filter=Q(decision=Decision.UNKNOWN)),
    )
    finals = (
        InspectionJob.objects.filter(event__captured_at__date=day)
        .annotate(**final_decision_fields("event"))
        .aggregate(
            final_ok_count=Count("id", filter=Q(final_decision=Decision.OK)),
            final_ng_count=Count("id", filter=Q(final_decision=Decision.NG)),
        )
    )
    jobs = InspectionJob.objects.filter(scheduled_at__date=day).aggregate(
        failed_job_count=Count("id", filter=Q(status=JobStatus.FAILED)),
        avg_ai_ms=Avg(
            Cast(KT("durations_ms__ai_http"), FloatField()),
            filter=Q(status=JobStatus.SUCCESS),
        ),
    )
    if jobs["avg_ai_ms"] is not None:
        jobs["avg_ai_ms"] = round(jobs["avg_ai_ms"], 1)
    return {
        **events,
        **finals,
        **jobs,
        "gap_minutes": gap_minutes(day, timezone.now()),
    }


def defect_stats(day):
    """
    12 문서 5.6의 9-1: 대상 날짜 결과의 검출을 종류별로 셈
    detect_count = 박스 수, event_count = 서로 다른 결과 수
    """
    return (
        DetectionResult.objects.filter(inference_event__captured_at__date=day)
        .values("class_id", "class_name")
        .annotate(
            detect_count=Count("id"),
            event_count=Count("inference_event", distinct=True),
        )
        .order_by("class_id")
    )


def verify_stats(day, stats, defects):
    """
    12 문서 5.6의 11: 전체 = AI OK + NG + UNKNOWN = 최종 OK + NG (CK-16),
    종류별 검출 합계 = 그 날짜 검출 건수. 다르면 아무것도 저장하지 않고 409
    """
    total = stats["total_count"]
    ai_sum = stats["ok_count"] + stats["ng_count"] + stats["unknown_count"]
    final_sum = stats["final_ok_count"] + stats["final_ng_count"]
    detect_sum = sum(row["detect_count"] for row in defects)
    detect_total = DetectionResult.objects.filter(
        inference_event__captured_at__date=day
    ).count()
    if not (total == ai_sum == final_sum and detect_sum == detect_total):
        raise CloseMismatch()


# ---------- API-12 일별 통계 ----------


def daily_stats(date_from, date_to):
    """
    API-12 (SCR-05-E08): 기간의 mart_daily 줄(날짜 순)과 기간 합계 이물 종류별 검출
    마감하지 않은 날은 줄이 없음. 기본 기간 · 최대 기간은 serializers.DailyQuerySerializer
    """
    return {
        "from": date_from,
        "to": date_to,
        "days": MartDaily.objects.filter(
            stat_date__range=(date_from, date_to)
        ).order_by("stat_date"),
        "defects": MartDefectDaily.objects.filter(stat_date__range=(date_from, date_to))
        .values("class_id", "class_name")
        .annotate(detect_count=Sum("detect_count"), event_count=Sum("event_count"))
        .order_by("class_id"),
    }


# ---------- 신호등 확인 값 (라즈베리파이, 읽기만) ----------


def signal_status(now=None, job_id=None):
    """
    라즈베리파이 신호등이 1초마다 읽는 값 (GET /api/v1/signal/status/). 아무것도 바꾸지 않음
    켜짐 · 꺼짐 판단은 Pi(edge/raspberry/check_rules.py)가 함: Pi는 [확인]을 누른 뒤의 서버 시각(now)을 기준으로
    그 뒤에 새로 생긴 값만 인정하므로, 여기서는 지금 있는 값을 그대로 모아 줌
    - monitor: 사용 중 감시 카메라의 최종 수신 시각 (지금은 라인 시뮬레이터가 넣음)
    - session: 가장 최근 세션 (가동 중이면 그 세션, 아니면 마지막으로 끝난 세션)
    - frame_at: 오늘 사진 폴더의 가장 최근 사진 촬영 시각 (검사 접수가 고르는 것과 같은 find_latest_frame)
    - job: 가장 최근 검사 요청, job_id를 주면 그 요청 (상태 · 시각만, 오류 문구 · 사진 경로는 주지 않음)
      Pi는 켜짐 5번에서 기준 뒤 첫 요청의 번호를 붙잡아 6 · 7번(시작 · 완료)을 그 한 건으로 확인
    - open_alerts · pending_reviews: 마감 조건(close_checks)의 열린 경보 · 오늘 재검수 대기 수
    """
    now = now or timezone.now()
    monitor = active_camera(DeviceRole.MONITOR)
    session = InspectionSession.objects.order_by("-started_at", "-id").first()
    start_of_day = timezone.localtime(now).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    frame = find_latest_frame(since=start_of_day, now=now)
    jobs = InspectionJob.objects.order_by("-created_at", "-id")
    job = (jobs.filter(id=job_id) if job_id else jobs).first()
    counts = {
        check["key"]: check["count"] for check in close_checks(timezone.localdate(now))
    }
    return {
        "now": now,
        "monitor": monitor,
        "session": session,
        "frame_at": frame[1] if frame else None,
        "job": job,
        "open_alerts": counts["alerts"],
        "pending_reviews": counts["reviews"],
    }
