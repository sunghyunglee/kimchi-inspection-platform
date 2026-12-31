import shutil
import tempfile
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock, skipUnless

from apps.accounts.models import User, UserRole
from apps.ai_gateway.models import AIModel
from apps.alerts.models import Alert, AlertStatus, AlertType
from apps.devices.models import Device, DeviceRole, DeviceType
from apps.inspections.models import (
    Decision,
    DecisionCorrection,
    DetectionResult,
    InferenceEvent,
    InspectionJob,
    InspectionSession,
    JobStatus,
    ManualReview,
    ReviewDecision,
    SessionStatus,
)
from apps.inspections.services import today_kpi
from django.db import IntegrityError, connection, connections, transaction
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from . import services
from .models import MartDaily, MartDefectDaily, MartSnapshot


class MartConstraintTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        admin = User.objects.create_user(
            "admin1",
            password="pass1234!",
            full_name="관리자",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.stat_date = date(2026, 12, 6)
        cls.snapshot = MartSnapshot.objects.create(
            executed_by=admin, target_date=cls.stat_date, source_count=482
        )
        cls.daily = MartDaily.objects.create(
            snapshot=cls.snapshot,
            stat_date=cls.stat_date,
            total_count=482,
            ok_count=467,
            ng_count=9,
            unknown_count=6,
            final_ok_count=471,
            final_ng_count=11,
            failed_job_count=3,
            gap_minutes=15,
        )
        cls.defect = MartDefectDaily.objects.create(
            snapshot=cls.snapshot,
            stat_date=cls.stat_date,
            class_id=1,
            class_name="plastic_stone_metal",
            detect_count=6,
            event_count=5,
        )

    def test_negative_source_count_rejected(self):
        # CK-15
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartSnapshot.objects.filter(pk=self.snapshot.pk).update(source_count=-1)

    def test_ai_total_mismatch_rejected(self):
        # CK-16
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDaily.objects.filter(pk=self.daily.pk).update(ok_count=466)

    def test_final_total_mismatch_rejected(self):
        # CK-16 (재검수 대기가 남은 채 마감)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDaily.objects.filter(pk=self.daily.pk).update(final_ok_count=465)

    def test_negative_gap_minutes_rejected(self):
        # CK-16
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDaily.objects.filter(pk=self.daily.pk).update(gap_minutes=-1)

    def test_same_stat_date_rejected(self):
        # UK (stat_date)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDaily.objects.create(
                snapshot=self.snapshot,
                stat_date=self.stat_date,
                total_count=0,
                ok_count=0,
                ng_count=0,
                unknown_count=0,
                final_ok_count=0,
                final_ng_count=0,
                failed_job_count=0,
                gap_minutes=0,
            )

    def test_same_date_class_rejected(self):
        # CK-22 UNIQUE
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDefectDaily.objects.create(
                snapshot=self.snapshot,
                stat_date=self.stat_date,
                class_id=1,
                class_name="plastic_stone_metal",
                detect_count=1,
                event_count=1,
            )

    def test_class_id_over_six_rejected(self):
        # CK-22
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDefectDaily.objects.filter(pk=self.defect.pk).update(class_id=7)

    def test_event_count_over_detect_count_rejected(self):
        # CK-22
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDefectDaily.objects.filter(pk=self.defect.pk).update(event_count=7)

    def test_snapshot_with_stats_protected(self):
        # PROTECT
        with self.assertRaises(ProtectedError):
            self.snapshot.delete()


class StatisticsTestData(APITestCase):
    """
    12-10 하루 (한국시간): 세션 08:00~17:30 종료, 결과 5건 (AI OK 2 · NG 2 · UNKNOWN 1),
    최종 OK 1 · NG 4 (재검수 NG 1, 정정 OK → NG 1), 검사 실패 1, 검사 공백 14분 30초 → 15분,
    AI 응답 100 · 200 · 300 · 400 · 500ms → 평균 300.0, 검출 플라스틱 3박스(결과 2) · 벌레 1박스
    """

    close_check_url = reverse("statistics-close-check")
    close_url = reverse("statistics-close")
    daily_url = reverse("statistics-daily")

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="박관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.model = AIModel.objects.create(
            model_key="yolo-kimchi-v1.0",
            model_name="YOLO 이물 검출",
            model_version="v1.0",
            weight_path="weights/best.pt",
            is_active=True,
        )
        cls.day = date(2026, 12, 10)
        cls.session = InspectionSession.objects.create(
            started_by=cls.worker,
            started_at=cls.at(8, 0),
            status=SessionStatus.STOPPED,
            ended_by=cls.worker,
            ended_at=cls.at(17, 30),
            end_note="14시 검사 공백 15분, 그동안 배추는 육안으로 확인",
        )
        cls.ok_event = cls.make_event(10, 0, Decision.OK, 100)
        cls.make_event(
            10, 1, Decision.NG, 200, detections=[(1, 0.9), (1, 0.8), (3, 0.6)]
        )
        unknown = cls.make_event(10, 2, Decision.UNKNOWN, 300)
        ManualReview.objects.create(
            inference_event=unknown,
            reviewer=cls.worker,
            review_decision=ReviewDecision.NG,
        )
        corrected = cls.make_event(10, 3, Decision.OK, 400)
        DecisionCorrection.objects.create(
            inference_event=corrected,
            corrected_by=cls.admin,
            before_decision=ReviewDecision.OK,
            after_decision=ReviewDecision.NG,
            correction_reason="사진 재확인",
        )
        cls.make_event(10, 4, Decision.NG, 500, detections=[(1, 0.7)])
        cls.make_job(10, 5, status=JobStatus.FAILED)
        Alert.objects.create(
            device=cls.camera,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            gap_started_at=cls.at(14, 0),
            gap_ended_at=cls.at(14, 14, 30),
            status=AlertStatus.RESOLVED,
            resolved_at=cls.at(14, 14, 30),
            resolve_note="사진 수신 재개",
        )
        # 앞뒤 날짜 결과는 12-10 집계에 안 들어감
        cls.make_event(23, 59, Decision.NG, 900, day=9, detections=[(6, 0.9)])
        cls.make_event(0, 0, Decision.NG, 900, day=11, detections=[(6, 0.9)])

    @staticmethod
    def at(hour, minute, second=0, day=10):
        return timezone.make_aware(datetime(2026, 12, day, hour, minute, second))

    @classmethod
    def make_job(cls, hour, minute, status=JobStatus.SUCCESS, ai_http=None, day=10):
        scheduled_at = cls.at(hour, minute, day=day)
        durations = {"total": 7000}
        if ai_http:
            durations = {"ai_http": ai_http, "total": ai_http + 50}
        return InspectionJob.objects.create(
            session=cls.session,
            device=cls.camera,
            request_key=uuid.uuid4(),
            scheduled_at=scheduled_at,
            frame_ref=f"frames/2026/12/{day:02d}/{hour:02d}{minute:02d}00.jpg",
            captured_at=scheduled_at,
            status=status,
            started_at=scheduled_at,
            durations_ms=durations,
        )

    @classmethod
    def make_event(cls, hour, minute, decision, ai_http, day=10, detections=()):
        job = cls.make_job(hour, minute, ai_http=ai_http, day=day)
        event = InferenceEvent.objects.create(
            job=job,
            ai_model=cls.model,
            frame_ref=job.frame_ref,
            predicted_label="foreign_object" if detections else "clean",
            decision=decision,
            rule_version="R1.0",
            detect_count=len(detections),
            captured_at=job.captured_at,
        )
        names = {1: "plastic_stone_metal", 3: "insect", 6: "green_onion_pepper"}
        DetectionResult.objects.bulk_create(
            DetectionResult(
                inference_event=event,
                class_id=class_id,
                class_name=names[class_id],
                box_confidence=confidence,
                bbox=[10, 10, 50, 50],
            )
            for class_id, confidence in detections
        )
        return event

    def close(self, day="2026-12-10", user=None):
        self.client.force_authenticate(user or self.admin)
        return self.client.post(self.close_url, {"date": day}, format="json")


class CloseCheckAPITest(StatisticsTestData):
    """
    API-10 마감 조건 확인 (SCR-05-E09 · E10, G12)
    """

    def test_ready_with_end_report(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get(self.close_check_url, {"date": "2026-12-10"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["date"], "2026-12-10")
        self.assertTrue(response.data["can_close"])
        self.assertEqual(
            [dict(check) for check in response.data["checks"]],
            [
                {"key": "session", "ok": True, "count": 0},
                {"key": "alerts", "ok": True, "count": 0},
                {"key": "reviews", "ok": True, "count": 0},
            ],
        )
        report = response.data["end_reports"][0]
        self.assertEqual(report["session_id"], self.session.id)
        self.assertEqual(report["ended_by_name"], "김작업")
        self.assertEqual(report["end_note"], self.session.end_note)
        self.assertIsNone(response.data["last_close"])

        self.close()
        self.client.force_authenticate(self.admin)
        response = self.client.get(self.close_check_url, {"date": "2026-12-10"})
        last_close = response.data["last_close"]
        self.assertEqual(last_close["snapshot_id"], MartSnapshot.objects.get().id)
        self.assertEqual(last_close["executed_by_name"], "박관리")

    def test_not_ready(self):
        # ① · ②는 날짜와 상관없이 전체, ③은 대상 날짜 결과만 (어제 재검수 대기는 안 셈)
        InspectionSession.objects.create(started_by=self.worker)
        Alert.objects.create(
            device=self.camera,
            alert_type=AlertType.MONITOR_CHECK,
            message="감시 카메라 점검",
        )
        self.make_event(11, 0, Decision.UNKNOWN, 100)
        self.make_event(11, 0, Decision.UNKNOWN, 100, day=9)
        self.client.force_authenticate(self.admin)
        response = self.client.get(self.close_check_url, {"date": "2026-12-10"})
        self.assertFalse(response.data["can_close"])
        self.assertEqual(
            [
                (check["key"], check["ok"], check["count"])
                for check in response.data["checks"]
            ],
            [("session", False, 1), ("alerts", False, 1), ("reviews", False, 1)],
        )

    def test_date_default_today_and_future_rejected(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get(self.close_check_url)
        self.assertEqual(response.data["date"], str(timezone.localdate()))
        tomorrow = timezone.localdate() + timedelta(days=1)
        response = self.client.get(self.close_check_url, {"date": str(tomorrow)})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class CloseAPITest(StatisticsTestData):
    """
    API-11 일일 마감 (PL-06, 12 문서 5.6)
    """

    def test_close(self):
        response = self.close()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        daily = response.data["daily"]
        self.assertEqual(
            (
                daily["total_count"],
                daily["ok_count"],
                daily["ng_count"],
                daily["unknown_count"],
                daily["final_ok_count"],
                daily["final_ng_count"],
                daily["failed_job_count"],
                daily["gap_minutes"],
                daily["avg_ai_ms"],
            ),
            (5, 2, 2, 1, 1, 4, 1, 15, 300.0),
        )
        self.assertEqual(
            (daily["defect_rate"], daily["final_defect_rate"]), (50.0, 80.0)
        )
        self.assertEqual(
            [
                (
                    row["class_id"],
                    row["class_name"],
                    row["detect_count"],
                    row["event_count"],
                )
                for row in response.data["defects"]
            ],
            [(1, "plastic_stone_metal", 3, 2), (3, "insect", 1, 1)],
        )
        snapshot = response.data["snapshot"]
        self.assertEqual(
            (
                snapshot["target_date"],
                snapshot["source_count"],
                snapshot["executed_by_name"],
            ),
            ("2026-12-10", 5, "박관리"),
        )
        self.assertEqual(MartSnapshot.objects.count(), 1)
        self.assertEqual(response.data["daily"]["snapshot_id"], snapshot["id"])
        self.assertEqual(MartDaily.objects.get().snapshot_id, snapshot["id"])
        self.assertEqual(MartDefectDaily.objects.count(), 2)

    def test_same_numbers_as_today_kpi(self):
        # 대시보드 오늘 KPI와 같은 계산 (그날 밤에 본 KPI = 마감 숫자)
        kpi = today_kpi(self.at(23, 59))
        daily = self.close().data["daily"]
        self.assertEqual(
            (
                daily["total_count"],
                daily["ok_count"],
                daily["ng_count"],
                daily["unknown_count"],
                daily["final_ok_count"],
                daily["final_ng_count"],
                daily["gap_minutes"],
                round(daily["avg_ai_ms"]),
                daily["defect_rate"],
                daily["final_defect_rate"],
            ),
            (
                kpi["total"],
                kpi["ok"],
                kpi["ng"],
                kpi["unknown"],
                kpi["final_ok"],
                kpi["final_ng"],
                kpi["gap_minutes"],
                kpi["avg_ai_ms"],
                kpi["defect_rate"],
                kpi["final_defect_rate"],
            ),
        )

    def test_rejected_when_not_ready(self):
        # TC-10: 가동 중이면 409와 남은 항목, 아무것도 만들지 않음
        InspectionSession.objects.create(started_by=self.worker)
        response = self.close()
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["detail"], "마감 조건이 맞지 않습니다.")
        self.assertEqual(
            [(check["key"], check["ok"]) for check in response.data["checks"]],
            [("session", False), ("alerts", True), ("reviews", True)],
        )
        self.assertEqual(MartSnapshot.objects.count(), 0)
        self.assertEqual(MartDaily.objects.count(), 0)

    def test_close_again(self):
        # TC-11: 다시 마감하면 스냅샷이 늘고 mart_daily는 1줄 그대로 새 값,
        # 이번 집계에 없는 종류 줄은 지움
        first = self.close().data["snapshot"]["id"]
        MartDefectDaily.objects.create(
            snapshot_id=first,
            stat_date=self.day,
            class_id=6,
            class_name="green_onion_pepper",
            detect_count=1,
            event_count=1,
        )
        DecisionCorrection.objects.create(
            inference_event=self.ok_event,
            corrected_by=self.admin,
            before_decision=ReviewDecision.OK,
            after_decision=ReviewDecision.NG,
            correction_reason="마감 뒤 정정",
        )
        response = self.close()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        second = response.data["snapshot"]["id"]
        self.assertEqual(MartSnapshot.objects.count(), 2)
        daily = MartDaily.objects.get()
        self.assertEqual(daily.snapshot_id, second)
        self.assertEqual((daily.final_ok_count, daily.final_ng_count), (0, 5))
        self.assertEqual(
            list(MartDefectDaily.objects.values_list("class_id", "snapshot_id")),
            [(1, second), (3, second)],
        )

    def test_past_date_only(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        response = self.close(str(tomorrow))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["date"], ["미래 날짜는 마감할 수 없습니다."])
        response = self.close("2026-12-09")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["daily"]["total_count"], 1)

    def test_mismatch_rolled_back(self):
        # 12 문서 5.6의 11: 합계가 다르면 아무것도 저장하지 않음
        day_stats = services.day_stats

        def broken(day):
            return {**day_stats(day), "final_ok_count": 0}

        with mock.patch.object(services, "day_stats", side_effect=broken):
            response = self.close()
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(
            response.data["detail"],
            "집계 합계가 맞지 않아 마감하지 않았습니다. 다시 마감하세요.",
        )
        self.assertEqual(MartSnapshot.objects.count(), 0)

    @skipUnless(connection.vendor == "postgresql", "advisory lock은 PostgreSQL만")
    @override_settings(MART_LOCK_TIMEOUT_SEC=1)
    def test_same_date_lock(self):
        # 다른 연결이 날짜 잠금을 쥐고 있으면 그 날짜만 기다리다 409, 다른 날짜는 마감됨
        other = connections.create_connection("default")
        try:
            with other.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_lock(%s, %s)",
                    [services.CLOSE_LOCK_KEY, self.day.toordinal()],
                )
            self.assertEqual(self.close("2026-12-09").status_code, 201)
            started = time.monotonic()
            response = self.close()
            waited = time.monotonic() - started
        finally:
            other.close()
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(
            response.data["detail"],
            "같은 날짜 마감이 진행 중입니다. 잠시 뒤 다시 하세요.",
        )
        self.assertGreaterEqual(waited, 0.9)
        self.assertEqual(MartSnapshot.objects.filter(target_date=self.day).count(), 0)


class DailyStatsAPITest(StatisticsTestData):
    """
    API-12 일별 통계 (SCR-05-E08): 기본 오늘까지 7일, 최대 31일, 마감한 날만
    """

    def make_daily(self, days_ago, ng_count, defects=()):
        stat_date = timezone.localdate() - timedelta(days=days_ago)
        snapshot = MartSnapshot.objects.create(
            executed_by=self.admin, target_date=stat_date, source_count=10
        )
        MartDaily.objects.create(
            snapshot=snapshot,
            stat_date=stat_date,
            total_count=10,
            ok_count=10 - ng_count,
            ng_count=ng_count,
            unknown_count=0,
            final_ok_count=10 - ng_count,
            final_ng_count=ng_count,
            failed_job_count=0,
            gap_minutes=0,
        )
        for class_id, count in defects:
            MartDefectDaily.objects.create(
                snapshot=snapshot,
                stat_date=stat_date,
                class_id=class_id,
                class_name="plastic_stone_metal" if class_id == 1 else "insect",
                detect_count=count,
                event_count=1,
            )
        return stat_date

    def test_default_seven_days(self):
        today = self.make_daily(0, 1, [(1, 2)])
        oldest = self.make_daily(6, 2, [(1, 1), (3, 1)])
        self.make_daily(7, 5, [(3, 4)])
        self.client.force_authenticate(self.admin)
        response = self.client.get(self.daily_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            (response.data["from"], response.data["to"]), (str(oldest), str(today))
        )
        self.assertEqual(
            [(day["stat_date"], day["defect_rate"]) for day in response.data["days"]],
            [(str(oldest), 20.0), (str(today), 10.0)],
        )
        self.assertEqual(
            [
                (row["class_id"], row["detect_count"], row["event_count"])
                for row in response.data["defects"]
            ],
            [(1, 3, 2), (3, 1, 1)],
        )

    def test_range_checked(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get(
            self.daily_url, {"from": "2026-12-10", "to": "2026-12-09"}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self.client.get(
            self.daily_url, {"from": "2026-11-09", "to": "2026-12-10"}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["non_field_errors"], ["기간은 31일까지 볼 수 있습니다."]
        )
        response = self.client.get(
            self.daily_url, {"from": "2026-11-10", "to": "2026-12-10"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)


class StatisticsPermissionTest(StatisticsTestData):
    """
    세 API 모두 관리자만 (BR-03, TC-14): 작업자 403, 토큰 없으면 401, 마감은 아무것도 만들지 않음
    """

    def test_admin_only(self):
        self.client.force_authenticate(self.worker)
        for response in (
            self.client.get(self.close_check_url),
            self.client.post(self.close_url, {"date": "2026-12-10"}, format="json"),
            self.client.get(self.daily_url),
        ):
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(None)
        self.assertEqual(
            self.client.get(self.close_check_url).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(MartSnapshot.objects.count(), 0)


@override_settings(SIGNAL_KEY="test-signal-key", CAMERA_KEY="test-camera-key")
class SignalStatusAPITest(APITestCase):
    """
    신호등 확인 값 (라즈베리파이): 신호등 키 · 읽기만 · 지금 값 모으기
    시각은 timezone.now를 고정 (2026-12-10 10:16:05)
    """

    url = "/api/v1/signal/status/"

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="관리자",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.monitor = Device.objects.create(
            device_code="MON-01",
            device_name="감시 카메라",
            device_role=DeviceRole.MONITOR,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.model = AIModel.objects.create(
            model_key="yolo-kimchi-v1.0",
            model_name="YOLO 이물 검출",
            model_version="v1.0",
            weight_path="weights/best.pt",
            is_active=True,
        )

    def setUp(self):
        self.media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.media)
        override = override_settings(
            MEDIA_ROOT=self.media, FRAME_DIR=self.media / "frames"
        )
        override.enable()
        self.addCleanup(override.disable)
        self.now = self.at(10, 16, 5)
        self.client.credentials(HTTP_X_SIGNAL_KEY="test-signal-key")

    @staticmethod
    def at(hour, minute, second=0, day=10):
        return timezone.make_aware(datetime(2026, 12, day, hour, minute, second))

    def call(self, method="get"):
        with mock.patch("django.utils.timezone.now", return_value=self.now):
            return getattr(self.client, method)(self.url)

    def photo(self, hour, minute, second=0, day=10):
        folder = self.media / "frames" / "2026" / "12" / f"{day:02d}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{hour:02d}{minute:02d}{second:02d}.jpg").write_bytes(b"jpg")

    def make_job(self, session, minute, status, hour=10, day=10):
        scheduled_at = self.at(hour, minute, day=day)
        job = InspectionJob.objects.create(
            session=session,
            device=self.camera,
            request_key=uuid.uuid4(),
            scheduled_at=scheduled_at,
            frame_ref=f"frames/2026/12/{day:02d}/{hour:02d}{minute:02d}00.jpg",
            captured_at=scheduled_at,
            status=status,
            started_at=None if status == JobStatus.PENDING else scheduled_at,
            error_message="AI 서버 응답 없음" if status == JobStatus.FAILED else "",
        )
        InspectionJob.objects.filter(pk=job.pk).update(
            created_at=scheduled_at + timedelta(seconds=3)
        )
        return job

    def make_unknown(self, session, minute, hour=10, day=10, reviewed=False):
        job = self.make_job(session, minute, JobStatus.SUCCESS, hour=hour, day=day)
        event = InferenceEvent.objects.create(
            job=job,
            ai_model=self.model,
            frame_ref=job.frame_ref,
            predicted_label="clean",
            decision=Decision.UNKNOWN,
            rule_version="R1.0",
            detect_count=0,
            captured_at=job.captured_at,
        )
        if reviewed:
            ManualReview.objects.create(
                inference_event=event,
                reviewer=self.worker,
                review_decision=ReviewDecision.OK,
            )

    # ---------- 신호등 키 ----------

    def test_key_required(self):
        for key in (None, "wrong-key"):
            if key is None:
                self.client.credentials()
            else:
                self.client.credentials(HTTP_X_SIGNAL_KEY=key)
            with self.subTest(key=key):
                self.assertEqual(self.call().status_code, 403)

    def test_camera_key_is_not_a_signal_key(self):
        # 카메라 키로는 신호등 API를 못 씀 (반대도 마찬가지: 카메라 API는 X-Camera-Key만 봄)
        self.client.credentials(HTTP_X_CAMERA_KEY="test-camera-key")
        self.assertEqual(self.call().status_code, 403)
        self.client.credentials(HTTP_X_SIGNAL_KEY="test-camera-key")
        self.assertEqual(self.call().status_code, 403)

    def test_login_token_is_not_a_signal_key(self):
        # 사람 로그인(JWT)은 신호등 API에 쓰이지 않음: 관리자라도 키가 없으면 403
        self.client.credentials()
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.call().status_code, 403)

    @override_settings(SIGNAL_KEY="")
    def test_empty_setting_refuses_all(self):
        # .env에 키가 없으면 빈 머리글도 통과하지 않음
        self.client.credentials(HTTP_X_SIGNAL_KEY="")
        self.assertEqual(self.call().status_code, 403)

    def test_read_only(self):
        # 키가 맞아도 읽기만: 쓰는 요청은 405
        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                self.assertEqual(self.call(method).status_code, 405)

    # ---------- 지금 값 ----------

    def test_nothing_yet(self):
        # 아침 첫 확인 전: 감시 값 · 세션 · 사진 · 요청이 없으면 null, 남은 일 0
        response = self.call()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {
                "now": "2026-12-10T10:16:05+09:00",
                "monitor": {"last_seen_at": None},
                "session": None,
                "frame_at": None,
                "job": None,
                "open_alerts": 0,
                "pending_reviews": 0,
            },
        )

    def test_no_active_monitor(self):
        Device.objects.filter(pk=self.monitor.pk).update(is_active=False)
        self.assertIsNone(self.call().data["monitor"])

    def test_running_values(self):
        # 가동 중: 감시 수신 시각, 가동 세션, 오늘 최신 사진(지금 뒤 · 어제 사진은 뺌), 최근 요청(상태 · 시각만)
        Device.objects.filter(pk=self.monitor.pk).update(
            last_seen_at=self.at(10, 16, 0)
        )
        session = InspectionSession.objects.create(
            started_by=self.worker, started_at=self.at(8, 0, 37), interval_sec=60
        )
        for minute in (14, 15):
            self.photo(10, minute, 1)
        self.photo(10, 17, 1)
        self.photo(23, 59, 1, day=9)
        self.make_job(session, 14, JobStatus.SUCCESS)
        latest = self.make_job(session, 15, JobStatus.RUNNING)
        data = self.call().data
        self.assertEqual(data["monitor"], {"last_seen_at": "2026-12-10T10:16:00+09:00"})
        self.assertEqual(
            data["session"],
            {
                "status": SessionStatus.RUNNING,
                "started_at": "2026-12-10T08:00:37+09:00",
                "ended_at": None,
                "interval_sec": 60,
            },
        )
        self.assertEqual(data["frame_at"], "2026-12-10T10:15:01+09:00")
        self.assertEqual(
            data["job"],
            {
                "id": latest.id,
                "status": JobStatus.RUNNING,
                "captured_at": "2026-12-10T10:15:00+09:00",
                "created_at": "2026-12-10T10:15:03+09:00",
                "started_at": "2026-12-10T10:15:00+09:00",
                "finished_at": None,
            },
        )

    def test_failed_job_hides_error_message(self):
        # Pi 화면에는 상태만: 오류 문구 · 사진 경로는 내보내지 않음
        session = InspectionSession.objects.create(
            started_by=self.worker, started_at=self.at(8, 0, 37)
        )
        self.make_job(session, 15, JobStatus.FAILED)
        job = self.call().data["job"]
        self.assertEqual(job["status"], JobStatus.FAILED)
        self.assertNotIn("error_message", job)
        self.assertNotIn("frame_ref", job)

    def test_pinned_job(self):
        # ?job=번호: 다음 요청이 생겨도 Pi가 붙잡은 요청 한 건을 계속 줌, 없는 번호는 null, 숫자가 아니면 400
        session = InspectionSession.objects.create(
            started_by=self.worker, started_at=self.at(8, 0, 37)
        )
        pinned = self.make_job(session, 14, JobStatus.SUCCESS)
        self.make_job(session, 15, JobStatus.PENDING)
        with mock.patch("django.utils.timezone.now", return_value=self.now):
            data = self.client.get(self.url, {"job": pinned.id}).data
            missing = self.client.get(self.url, {"job": pinned.id + 100}).data
            wrong = [self.client.get(self.url, {"job": v}) for v in ("abc", "0")]
        self.assertEqual(data["job"]["id"], pinned.id)
        self.assertEqual(data["job"]["status"], JobStatus.SUCCESS)
        self.assertIsNone(missing["job"])
        for response in wrong:
            self.assertEqual(response.status_code, 400)
            self.assertIn("job", response.data)

    def test_stopped_values(self):
        # 저녁 꺼짐 확인: 마지막 세션이 끝남, 열린 경보 수 · 오늘 재검수 대기 수
        old = InspectionSession.objects.create(
            started_by=self.worker,
            started_at=self.at(8, 0, 37, day=9),
            status=SessionStatus.STOPPED,
            ended_by=self.worker,
            ended_at=self.at(17, 20, day=9),
        )
        today = InspectionSession.objects.create(
            started_by=self.worker,
            started_at=self.at(8, 0, 37),
            status=SessionStatus.STOPPED,
            ended_by=self.worker,
            ended_at=self.at(10, 16, 0),
        )
        self.make_unknown(today, 10)
        self.make_unknown(today, 11, reviewed=True)
        self.make_unknown(old, 10, day=9)
        Alert.objects.create(
            device=self.monitor,
            alert_type=AlertType.MONITOR_OFFLINE,
            message="감시 카메라 끊김",
        )
        Alert.objects.create(
            device=self.monitor,
            alert_type=AlertType.MONITOR_OFFLINE,
            message="감시 카메라 끊김",
            status=AlertStatus.RESOLVED,
            resolved_at=self.at(9, 0),
        )
        data = self.call().data
        self.assertEqual(data["session"]["status"], SessionStatus.STOPPED)
        self.assertEqual(data["session"]["ended_at"], "2026-12-10T10:16:00+09:00")
        self.assertEqual(data["open_alerts"], 1)
        self.assertEqual(data["pending_reviews"], 1)

    def test_reads_only(self):
        # 1초마다 물어도 아무것도 바뀌지 않음 (요청 · 경보 · 장치 수신 시각 그대로)
        InspectionSession.objects.create(
            started_by=self.worker, started_at=self.at(8, 0, 37)
        )
        self.photo(10, 16, 1)
        for _ in range(3):
            self.assertEqual(self.call().status_code, 200)
        self.assertFalse(InspectionJob.objects.exists())
        self.assertFalse(Alert.objects.exists())
        self.assertIsNone(Device.objects.get(pk=self.camera.pk).last_seen_at)
