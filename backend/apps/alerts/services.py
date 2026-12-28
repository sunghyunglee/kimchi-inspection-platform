"""
경보 업무 로직: 경보 점검 · 멈춘 요청 정리(PL-05), 감시 카메라 끊김 · 자동 해소(PL-08), 경보 수동 해소(U-04)
판정불가 경보 생성 · 자동 해소와 검사 공백 자동 해소는 inspections/services.py에 있음
(결과 · 재검수 · 요청 저장과 한 트랜잭션이라서)
"""

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from apps.common.logs import log_event
from apps.devices.models import Device, DeviceRole
from apps.inspections.models import InspectionJob, JobStatus
from apps.inspections.services import (
    broadcast_alert_opened,
    broadcast_alert_resolved,
    fail_job,
    get_running_session,
    next_round_start,
)
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from .models import Alert, AlertStatus, AlertType

logger = logging.getLogger(__name__)


class AlertResolveRejected(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "해소할 수 없는 경보입니다."
    default_code = "alert_resolve_rejected"


# ---------- 경보 점검 · 멈춘 요청 정리 (PL-05) ----------


@dataclass
class AlertCheckResult:
    """
    PL-05 1회 결과: 새로 연 경보(opened), FAILED로 닫은 멈춘 요청(stale_jobs),
    경보 판단을 건너뛰었으면 그 이유(skip_reason)
    """

    opened: list = field(default_factory=list)
    stale_jobs: list = field(default_factory=list)
    skip_reason: str = ""


def check_alerts(now=None):
    """
    PL-05 경보 점검 · 멈춘 요청 정리 (Beat가 ALERT_CHECK_SEC마다, 손으로는 check_alerts_once)
    경보 판단은 가동 중 세션이 있을 때만 하고, 멈춘 요청 정리는 항상 함
    """
    now = now or timezone.now()
    result = AlertCheckResult()
    session = get_running_session()
    inspection = active_camera(DeviceRole.INSPECTION)
    monitor = active_camera(DeviceRole.MONITOR)
    if session is None:
        # BR-18: 가동 전·마감 후 세척에는 경보 없음
        result.skip_reason = "가동 중인 검사가 없습니다."
    elif inspection is None or monitor is None:
        result.skip_reason = "사용 중인 검사 카메라 또는 감시 카메라가 없습니다."
        # 가동 중인데 카메라 지정이 빠짐: 검사 접수도 건너뛰므로 여기서 1분에 1번 알림
        log_event(
            logger,
            "alert_check.skipped",
            logging.WARNING,
            error="사용 중인 검사 카메라 또는 감시 카메라가 없습니다 (FR-03 설정 누락)",
        )
    else:
        for alert in (
            check_inspection_gap(session, inspection, monitor, now),
            check_monitor_camera(session, inspection, monitor, now),
        ):
            if alert:
                result.opened.append(alert)
    result.stale_jobs = fail_stale_jobs(now)
    return result


def active_camera(role):
    """그 역할의 사용 중 카메라 (없으면 None)"""
    return Device.objects.filter(device_role=role, is_active=True).first()


def check_inspection_gap(session, inspection, monitor, now):
    """
    검사 공백 (BR-06): 배추가 흐르는데 공백 기준 시각부터 5분 이상 검사 카메라 사진이 없음
    공백 기준 시각 = max(흐름 시작, 그 세션 마지막 요청 회차 + 검사 주기, 세션 시작,
    그 카메라의 마지막으로 해소된 검사 공백의 끝)
    카메라 수신 시각(last_seen_at)은 쓰지 않음: 사진 고르는 기준(next_round_start)과 같게
    수동 해소 뒤에도 사진이 없으면 앞 공백 끝부터 5분 뒤 다시 경보 (같은 공백 시작으로 겹쳐 열리지 않음)
    """
    window = timedelta(seconds=settings.FLOW_WINDOW_SEC)
    if monitor.last_motion_at is None or monitor.last_motion_at < now - window:
        # 흐르는 중이 아니면 라인 정지 (점심)
        return None
    candidates = [session.started_at, next_round_start(session)]
    if monitor.motion_started_at:
        candidates.append(monitor.motion_started_at)
    last_gap_ended_at = Alert.objects.filter(
        device=inspection,
        alert_type=AlertType.INSPECTION_GAP,
        status=AlertStatus.RESOLVED,
    ).aggregate(last=Max("gap_ended_at"))["last"]
    if last_gap_ended_at:
        candidates.append(last_gap_ended_at)
    gap_started_at = max(candidates)
    if now - gap_started_at < timedelta(minutes=settings.GAP_THRESHOLD_MIN):
        return None
    return open_alert(
        inspection,
        AlertType.INSPECTION_GAP,
        "검사 공백: 검사 카메라를 확인하세요",
        gap_started_at=gap_started_at,
    )


def check_monitor_camera(session, inspection, monitor, now):
    """
    감시 카메라 점검 (BR-19): 검사 사진은 들어오는데 감시 카메라 움직임이 5분 이상 없음
    "검사 사진이 들어오는 중" = 마지막 수신이 60초(FLOW_WINDOW_SEC)와 (검사 간격 + 접수 주기) 중 긴 것 안
    → 검사 간격이 60초보다 길어도 사진과 사진 사이에 판단을 건너뛰지 않음
    기준 시각 = max(마지막 움직임, 마지막 끊김 경보 해소). 둘 다 없으면(기록 없음) 판단하지 않음
    """
    window = timedelta(
        seconds=max(
            settings.FLOW_WINDOW_SEC,
            session.interval_sec + settings.INSPECTION_CHECK_SEC,
        )
    )
    if inspection.last_seen_at is None or inspection.last_seen_at < now - window:
        return None
    if Alert.objects.filter(
        device=monitor,
        alert_type=AlertType.MONITOR_OFFLINE,
        status=AlertStatus.OPEN,
    ).exists():
        # 끊김 경보가 열려 있으면 점검 경보는 만들지 않음
        return None
    candidates = [
        t for t in (monitor.last_motion_at, last_offline_resolved_at(monitor)) if t
    ]
    if not candidates:
        return None
    if now - max(candidates) < timedelta(minutes=settings.MONITOR_NO_MOTION_MIN):
        return None
    return open_alert(
        monitor, AlertType.MONITOR_CHECK, "감시 카메라 점검: 움직임 5분 없음"
    )


def open_alert(device, alert_type, message, gap_started_at=None):
    """
    경보 1건 열기 (검사 공백 · 감시 카메라 점검 · 감시 카메라 끊김)
    같은 장치·종류의 OPEN 경보가 이미 있으면 CK-20에 걸려 만들지 않음
    """
    try:
        with transaction.atomic():
            alert = Alert.objects.create(
                device=device,
                alert_type=alert_type,
                message=message,
                gap_started_at=gap_started_at,
            )
            transaction.on_commit(lambda: broadcast_alert_opened(alert))
    except IntegrityError:
        return None
    log_event(
        logger,
        "alert.opened",
        logging.WARNING,
        alert_id=alert.id,
        alert_type=alert_type,
        device_code=device.device_code,
        gap_started_at=gap_started_at,
    )
    return alert


def fail_stale_jobs(now):
    """
    멈춘 요청 정리: 2분(STALE_JOB_MIN) 넘게 멈춘 요청 → FAILED (워커가 죽은 경우)
    RUNNING은 실행 시작(started_at)부터 셈: 검사 1건 제한 시간(45초)이 한참 지나도 안 끝났으면 Worker가 죽은 것
    PENDING은 접수(created_at)부터 셈: 큐에 넣은 작업이 사라진 경우 (Redis가 다시 켜짐 등)
    큐에서 2분 넘게 기다리다 막 시작한 요청은 RUNNING이라 시작부터 세므로 닫지 않음
    """
    limit = now - timedelta(minutes=settings.STALE_JOB_MIN)
    job_ids = InspectionJob.objects.filter(stale_condition(limit)).values_list(
        "id", flat=True
    )
    failed = []
    for job_id in list(job_ids):
        with transaction.atomic():
            # 그 사이 시작했거나 끝난 요청은 건드리지 않게 잠그고 같은 조건으로 다시 봄
            job = (
                InspectionJob.objects.select_for_update()
                .filter(stale_condition(limit), id=job_id)
                .first()
            )
            if job:
                fail_job(job, "stale job (worker lost)")
                failed.append(job)
    return failed


def stale_condition(limit):
    """멈춘 요청 조건: 접수 뒤 시작 안 한 PENDING, 시작 뒤 안 끝난 RUNNING이 limit보다 오래됨"""
    return Q(status=JobStatus.PENDING, created_at__lt=limit) | Q(
        status=JobStatus.RUNNING, started_at__lt=limit
    )


# ---------- 감시 카메라 끊김 · 자동 해소 (PL-08 4~7단계) ----------

# 자동 해소 사유: 해소자는 비워 두고 사유만 남김 (사람이 닫은 것과 구분)
NOTE_TO_OFFLINE = "끊김 경보로 전환"
NOTE_SEEN_AGAIN = "영상 다시 수신"
NOTE_MOVING_AGAIN = "움직임 다시 감지"


@dataclass
class MonitorWatchResult:
    """
    PL-08 1회 결과: 새로 연 끊김 경보(opened), 자동으로 닫은 경보(resolved)
    """

    opened: list = field(default_factory=list)
    resolved: list = field(default_factory=list)


def watch_monitor_camera(now=None):
    """
    PL-08 감시 카메라 판단 4~7단계 (Beat가 MONITOR_CHECK_SEC마다, 12 문서 5.8)
    감시 카메라 값(last_seen_at · last_motion_at)은 카메라 쪽이 씀 (2·3단계, 지금은 라인 시뮬레이터)
    끊김 경보는 가동 중일 때만 열고(BR-18), 자동 해소는 세션과 상관없이 함
    """
    now = now or timezone.now()
    result = MonitorWatchResult()
    monitor = active_camera(DeviceRole.MONITOR)
    if monitor is None:
        # 카메라 지정 누락 경고는 경보 점검이 1분에 1번 (10초마다 같은 경고를 남기지 않음)
        return result
    with transaction.atomic():
        # 수동 해소(U-04)와 동시에 와도 한쪽만 해소하게 경보 행을 잠금
        open_alerts = {
            alert.alert_type: alert
            for alert in Alert.objects.select_for_update().filter(
                device=monitor,
                alert_type__in=[AlertType.MONITOR_OFFLINE, AlertType.MONITOR_CHECK],
                status=AlertStatus.OPEN,
            )
        }
        offline = open_alerts.get(AlertType.MONITOR_OFFLINE)
        check = open_alerts.get(AlertType.MONITOR_CHECK)
        if offline and seen_recently(monitor, now):
            # 5단계: 영상이 다시 들어오면 끊김 경보 해소
            result.resolved.append(auto_resolve(offline, NOTE_SEEN_AGAIN, now))
        elif offline is None and is_offline(monitor, now) and get_running_session():
            # 4단계: 가동 중에 영상이 끊기면 끊김 경보
            offline = open_alert(
                monitor,
                AlertType.MONITOR_OFFLINE,
                f"감시 카메라 끊김: 영상 {settings.MONITOR_OFFLINE_SEC}초 넘게 없음",
            )
            if offline:
                result.opened.append(offline)
                if check:
                    # 같은 트랜잭션에서 점검 경보를 닫음 (BR-20)
                    result.resolved.append(auto_resolve(check, NOTE_TO_OFFLINE, now))
                    check = None
        if check and moving_recently(monitor, now):
            # 6단계: 움직임이 다시 잡히면 점검 경보 해소 (BR-19)
            result.resolved.append(auto_resolve(check, NOTE_MOVING_AGAIN, now))
    for alert in result.resolved:
        log_event(
            logger,
            "alert.resolved",
            alert_id=alert.id,
            alert_type=alert.alert_type,
            device_code=monitor.device_code,
            resolve_note=alert.resolve_note,
        )
    return result


def seen_recently(monitor, now):
    """영상을 끊김 기준(MONITOR_OFFLINE_SEC) 안에 받았음"""
    limit = now - timedelta(seconds=settings.MONITOR_OFFLINE_SEC)
    return monitor.last_seen_at is not None and monitor.last_seen_at >= limit


def is_offline(monitor, now):
    """
    끊김 = 기준 시각부터 MONITOR_OFFLINE_SEC 넘게 영상 없음
    기준 시각 = max(마지막 영상 수신, 마지막 끊김 경보 해소)
    → 수동 해소 뒤에도 영상이 없으면 해소 시각부터 다시 셈 (감시 카메라 점검과 같은 규칙)
    둘 다 없으면(영상을 받은 적 없음) 판단하지 않음
    """
    candidates = [
        t for t in (monitor.last_seen_at, last_offline_resolved_at(monitor)) if t
    ]
    if not candidates:
        return False
    return now - max(candidates) > timedelta(seconds=settings.MONITOR_OFFLINE_SEC)


def last_offline_resolved_at(monitor):
    """
    그 감시 카메라의 마지막으로 해소된 끊김 경보의 해소 시각 (없으면 None)
    점검 경보(check_monitor_camera)와 끊김 경보(is_offline)가 같은 기준으로 다시 셈
    """
    return Alert.objects.filter(
        device=monitor,
        alert_type=AlertType.MONITOR_OFFLINE,
        status=AlertStatus.RESOLVED,
    ).aggregate(last=Max("resolved_at"))["last"]


def moving_recently(monitor, now):
    """
    움직임을 흐름 판단 창(FLOW_WINDOW_SEC) 안에 받았음
    점검 경보는 움직임이 5분 없을 때 열리므로, 열린 뒤 이 값이 참이면 새 움직임
    """
    limit = now - timedelta(seconds=settings.FLOW_WINDOW_SEC)
    return monitor.last_motion_at is not None and monitor.last_motion_at >= limit


def auto_resolve(alert, resolve_note, now):
    """
    자동 해소 1건 (해소자 없음, 사유만), 커밋 뒤 화면에 알림
    """
    alert.status = AlertStatus.RESOLVED
    alert.resolve_note = resolve_note
    alert.resolved_at = now
    alert.save(update_fields=["status", "resolve_note", "resolved_at", "updated_at"])
    transaction.on_commit(lambda: broadcast_alert_resolved(alert))
    return alert


# ---------- 경보 수동 해소 (U-04) ----------


def resolve_alert(user, alert, resolve_note, now=None):
    """
    U-04 경보 수동 해소 (관리자, 사유 필수)
    UNKNOWN 경보는 재검수로만 해소 (BR-21). 이미 해소된 경보는 그대로 돌려줌 (멱등)
    """
    now = now or timezone.now()
    with transaction.atomic():
        # 자동 해소(사진 재수신)와 동시에 와도 한쪽만 해소하게 경보 행을 잠금
        alert = Alert.objects.select_for_update().get(pk=alert.pk)
        if alert.alert_type == AlertType.UNKNOWN:
            raise AlertResolveRejected("판정불가 경보는 재검수로만 해소할 수 있습니다.")
        if alert.status == AlertStatus.RESOLVED:
            return alert
        if alert.alert_type == AlertType.INSPECTION_GAP:
            alert.gap_ended_at = manual_gap_ended_at(alert, now)
        alert.status = AlertStatus.RESOLVED
        alert.resolved_by = user
        alert.resolve_note = resolve_note
        alert.resolved_at = now
        alert.save(
            update_fields=[
                "status",
                "resolved_by",
                "resolve_note",
                "resolved_at",
                "gap_ended_at",
                "updated_at",
            ]
        )
        transaction.on_commit(lambda: broadcast_alert_resolved(alert))
    # 수동 해소 1건 = 1줄: 누가 닫았는지는 번호만 (사유 글은 DB에만)
    log_event(
        logger,
        "alert.resolved",
        alert_id=alert.id,
        alert_type=alert.alert_type,
        device_code=alert.device.device_code,
        resolved_by_id=user.id,
        gap_ended_at=alert.gap_ended_at,
    )
    return alert


def manual_gap_ended_at(alert, now):
    """
    수동 해소한 검사 공백의 끝 = min(감시 카메라 마지막 움직임, 해소 시각)
    공백 시작보다 이르면 공백 시작. 움직임 기록이 없으면 해소 시각
    """
    monitor = active_camera(DeviceRole.MONITOR)
    ended_at = now
    if monitor and monitor.last_motion_at:
        ended_at = min(monitor.last_motion_at, now)
    return max(ended_at, alert.gap_started_at)
